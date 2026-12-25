package mosso.flywheel.ftc;

import com.qualcomm.robotcore.hardware.DcMotor;
import com.qualcomm.robotcore.hardware.DcMotorEx;
import com.qualcomm.robotcore.hardware.DcMotorSimple;
import com.qualcomm.robotcore.hardware.HardwareMap;
import com.qualcomm.robotcore.hardware.VoltageSensor;

import org.firstinspires.ftc.robotcore.external.navigation.CurrentUnit;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelIO;

// encoder, velocity and power use bulk data. voltage and current each need a hub transaction.
public final class SdkFlywheelIO implements FlywheelIO {
    private static final double MIN_TPS = 200;
    private static final int MAX_MISSES = 10;
    private final DcMotorEx[] motors;
    private final DcMotorEx encoder;
    private final boolean external;
    private final double encoderSign;
    private final VoltageSensor battery;
    private final double voltagePeriod;
    private final boolean readCurrent;
    private double volts;
    private int misses;
    private double voltsAt = Double.NEGATIVE_INFINITY;
    private DcMotor.RunMode mode;

    public SdkFlywheelIO(HardwareMap map, FlywheelConfig c, double voltagePeriodS, boolean readCurrent) {
        this(name -> map.get(DcMotorEx.class, name), map.voltageSensor.iterator().next(), c, voltagePeriodS, readCurrent);
    }

    interface Motors { DcMotorEx get(String name); }

    SdkFlywheelIO(Motors map, VoltageSensor battery, FlywheelConfig c, double voltagePeriodS, boolean readCurrent) {
        motors = new DcMotorEx[c.motors.length];
        for (int i = 0; i < motors.length; i++) {
            DcMotorEx m = map.get(c.motors[i]);
            m.setDirection(c.reversed[i] ? DcMotorSimple.Direction.REVERSE : DcMotorSimple.Direction.FORWARD);
            m.setZeroPowerBehavior(c.brake ? DcMotor.ZeroPowerBehavior.BRAKE : DcMotor.ZeroPowerBehavior.FLOAT);
            motors[i] = m;
        }
        external = !c.encoder.isEmpty() && !c.encoder.equals(c.motors[0]);
        encoder = external ? map.get(c.encoder) : motors[0];
        encoderSign = c.encoderReversed ? -1 : 1;
        this.battery = battery;
        voltagePeriod = voltagePeriodS;
        this.readCurrent = readCurrent;
        setMode(DcMotor.RunMode.RUN_WITHOUT_ENCODER);
    }

    private void setMode(DcMotor.RunMode next) {
        if (next == mode) return;
        for (DcMotorEx m : motors) m.setMode(next);
        mode = next;
    }

    // drive code can reverse the port of an external encoder. this removes the effect.
    private double sign() {
        return external && encoder.getDirection() == DcMotorSimple.Direction.REVERSE ? -encoderSign : encoderSign;
    }

    @Override public double positionTicks() { return lost() ? Double.NaN : sign() * encoder.getCurrentPosition(); }

    @Override public double velocityTps() { return lost() ? Double.NaN : sign() * encoder.getVelocity(); }

    // in hub mode, a motor without an encoder signal goes to full power. this stays on until the OpMode stops.
    private boolean lost() {
        if (misses >= MAX_MISSES) return true;
        double low = Double.POSITIVE_INFINITY, high = 0;
        if (mode == DcMotor.RunMode.RUN_USING_ENCODER) {
            for (DcMotorEx m : motors) {
                double v = Math.abs(m.getVelocity());
                low = Math.min(low, v);
                high = Math.max(high, v);
            }
        }
        misses = high > MIN_TPS && low < 0.5 * high ? misses + 1 : 0;
        return misses >= MAX_MISSES;
    }

    @Override public double volts() {
        double now = System.nanoTime() * 1e-9;
        if (now - voltsAt >= voltagePeriod) {
            volts = battery.getVoltage();
            voltsAt = now;
        }
        return volts;
    }

    @Override public double amps() {
        if (!readCurrent) return Double.NaN;
        double sum = 0;
        for (DcMotorEx m : motors) sum += m.getCurrent(CurrentUnit.AMPS);
        return sum;
    }

    @Override public void setPower(double power) {
        setMode(DcMotor.RunMode.RUN_WITHOUT_ENCODER);
        for (DcMotorEx m : motors) m.setPower(power);
    }

    @Override public void setHubVelocity(double tps) {
        setMode(DcMotor.RunMode.RUN_USING_ENCODER);
        for (DcMotorEx m : motors) m.setVelocity(tps);
    }

    @Override public void setHubGains(double p, double i, double d, double f) {
        if (p == 0 && f == 0) return;
        for (DcMotorEx m : motors) m.setVelocityPIDFCoefficients(p, i, d, f);
    }
}
