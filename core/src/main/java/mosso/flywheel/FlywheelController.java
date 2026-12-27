package mosso.flywheel;

// power = scale * (ff + kP*e + integral + kD*(refAccel - accel)), then clamped.
// the controller works in the direction of the target, so gains apply to both directions.
public final class FlywheelController {
    private static final double MAX_RPM = 1e6;
    private static final double MAX_DT = 0.25;
    private static final double FAULT_TIME = 1.0;
    private static final double CLEAR_TIME = 0.2;
    private static final double DROP_TIME = 0.3;
    private static final double LOST_TIME = 0.05;

    private FlywheelConfig c;
    private LinearLut lut;

    private double target;
    private double sign = 1;
    private boolean fresh = true;
    private double lastT;
    private double ref;
    private double vel;
    private double accel;
    private double integral;
    private double output;
    private double ff;
    private double stallTime;
    private double turnTime;
    private double sinceFast = DROP_TIME;
    private double lostTime;
    private double steadyFrom = Double.NaN;
    private double askedAt;
    private boolean encoderFault;
    private boolean badSpeed;
    private boolean overspeed;

    public FlywheelController(FlywheelConfig config) { setConfig(config); }

    // keeps the controller state, so you can change gains while the flywheel turns.
    public void setConfig(FlywheelConfig config) {
        config.check();
        c = config;
        lut = new LinearLut(config.lutRpm, config.lutPower);
    }

    public FlywheelConfig getConfig() { return c; }

    public void setTargetVelocity(double rpm) {
        if (Double.isNaN(rpm) || Double.isInfinite(rpm)) rpm = 0;
        double next = Math.max(-c.maxRpm, Math.min(c.maxRpm, rpm));
        if (next == 0 || next * target < 0) reset();
        target = next;
        if (next != 0) sign = Math.signum(next);
    }

    public void reset() {
        fresh = true;
        integral = 0;
        output = 0;
        ff = 0;
        stallTime = 0;
        turnTime = 0;
        sinceFast = DROP_TIME;
        lostTime = 0;
        steadyFrom = Double.NaN;
        encoderFault = false;
        badSpeed = false;
        overspeed = false;
    }

    public double update(double measuredRpm, double volts) {
        return update(System.nanoTime() * 1e-9, measuredRpm, volts);
    }

    public double update(double timeS, double measuredRpm, double volts) {
        double goal = Math.abs(target);
        double raw = sign * measuredRpm;
        // also false for NaN.
        boolean valid = Math.abs(raw) < MAX_RPM;
        badSpeed = !valid;
        double dt = fresh ? 0 : timeS - lastT;
        if (dt < 0 || dt > MAX_DT) {
            fresh = true;
            dt = 0;
        }
        lastT = timeS;

        if (fresh) {
            vel = valid ? raw : 0;
            accel = 0;
            ref = Math.max(0, vel);
            fresh = false;
        } else if (dt > 0 && valid) {
            double prev = vel;
            vel += gain(dt, c.velocityTauS) * (raw - vel);
            accel += gain(dt, c.derivativeTauS) * ((vel - prev) / dt - accel);
        }

        if (goal == 0) {
            output = 0;
            return 0;
        }

        double refAccel = 0;
        if (c.maxAccel > 0) {
            double step = c.maxAccel * dt;
            double next = ref + Math.max(-step, Math.min(step, goal - ref));
            if (dt > 0) refAccel = (next - ref) / dt;
            ref = next;
        } else {
            ref = goal;
        }

        ff = feedforward(ref) + c.kA * refAccel;
        double scale = voltageScale(volts);

        checkEncoder(dt, valid, raw);
        if (!valid || encoderFault) {
            output = clamp(ff * scale);
            return sign * output;
        }
        overspeed = vel > 1.2 * c.maxRpm;
        if (overspeed) {
            integral = 0;
            output = 0;
            return 0;
        }

        double e = ref - vel;
        if (c.kI == 0 || (c.iZone > 0 && Math.abs(e) > c.iZone)) integral = 0;
        double want = scale * (ff + c.kP * e + integral + c.kD * (refAccel - accel));
        output = clamp(want);

        boolean windup = (want > c.maxPower && e > 0) || (want < c.minPower && e < 0);
        if (c.kI > 0 && !windup && (c.iZone == 0 || Math.abs(e) <= c.iZone))
            integral = Math.max(-c.iMax, Math.min(c.iMax, integral + c.kI * e * dt));

        return sign * output;
    }

    public double feedforward(double rpm) {
        switch (c.feedforward) {
            case LUT:
                return lut.get(rpm, true);
            case REGRESSION_LUT:
                return c.kS + c.kV * rpm + lut.get(rpm, false);
            default:
                return c.kS + c.kV * rpm;
        }
    }

    public double voltageScale(double volts) {
        if (c.voltageExponent == 0 || !(volts > 6 && volts < 16)) return 1;
        return Math.pow(c.nominalVolts / volts, c.voltageExponent);
    }

    private void checkEncoder(double dt, boolean valid, double raw) {
        // the hub does not report its power.
        boolean hubPush = c.controller == FlywheelConfig.Controller.HUB && Math.abs(target) > 0.1 * c.maxRpm;
        boolean stalled = valid && (output > 0.3 || hubPush) && Math.abs(vel) < 0.01 * c.maxRpm;
        stallTime = stalled ? stallTime + dt : 0;
        // a flywheel cannot coast to zero this fast. the cable is out, or the wheel has a jam.
        sinceFast = valid && Math.abs(raw) > 0.2 * c.maxRpm ? 0 : sinceFast + dt;
        boolean lost = valid && Math.abs(raw) < 0.01 * c.maxRpm && Math.abs(target) > 0.1 * c.maxRpm && sinceFast < DROP_TIME;
        lostTime = lost ? lostTime + dt : 0;
        if (stallTime > FAULT_TIME || lostTime > LOST_TIME) encoderFault = true;
        // after a jam the wheel turns again.
        turnTime = encoderFault && valid && Math.abs(vel) > 0.05 * c.maxRpm ? turnTime + dt : 0;
        if (turnTime > CLEAR_TIME) {
            encoderFault = false;
            integral = 0;
        }
    }

    private double clamp(double u) { return Math.max(c.minPower, Math.min(c.maxPower, u)); }

    private static double gain(double dt, double tau) { return tau <= 0 ? 1 : 1 - Math.exp(-dt / tau); }

    public double getOutput() { return sign * output; }

    public double getTargetVelocity() { return target; }

    public double getReference() { return sign * ref; }

    public double getVelocity() { return sign * vel; }

    public double getAcceleration() { return sign * accel; }

    public double getError() { return target - getVelocity(); }

    public boolean hasEncoderFault() { return encoderFault || badSpeed; }

    public boolean isOverspeed() { return overspeed; }

    public boolean atSpeed(double toleranceRpm) {
        return target != 0 && !hasEncoderFault() && Math.abs(getError()) <= toleranceRpm;
    }

    // call this one time in each loop.
    public boolean atSpeed(double toleranceRpm, double seconds) {
        // without a call, a drop in the speed is not visible.
        if (lastT - askedAt > MAX_DT) steadyFrom = Double.NaN;
        askedAt = lastT;
        if (!atSpeed(toleranceRpm)) steadyFrom = Double.NaN;
        else if (Double.isNaN(steadyFrom)) steadyFrom = lastT;
        return lastT - steadyFrom >= seconds;
    }
}
