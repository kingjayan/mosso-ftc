package mosso.flywheel.sim;

import java.util.Random;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelIO;

// one flywheel, its motors, battery and hub. docs/reference.md lists the source of each number.
final class SimPlant implements FlywheelIO {
    private static final double RPM = Math.PI / 30;
    private static final double RATED_VOLTS = 12;
    private static final double INERTIA = 3.2e-4;
    private static final double BEARING = 0.001;
    private static final double DRAG = 2.2e-8;
    private static final double BRAKE = 0.6;
    private static final double BATTERY_OHMS = 0.09;
    private static final double BATTERY_FADE = 1.1e-4;
    private static final double HUB_AMPS = 0.5;
    private static final double HUB_CYCLE = 0.05;
    private static final double CONTACT = 0.03;

    private final Random random = new Random(7);
    private final double[] ring = new double[6];
    private int ringAt;
    private double nextRing;
    private double nextHub;
    double time;
    private double theta;
    private double omega;
    private double openVolts = 13.2;
    private double volts = openVolts;
    private double amps;
    private double power;
    private double sentPower;
    private double hubTarget;
    private boolean hubMode;
    private double hp, hi, hd, hf, hubSum, hubLast;
    private double shotEnd;
    private double shotRate;
    private double seenTicks;
    private double seenTps;

    private int count;
    private double ratio, ticks, ohms, ke, kt, friction;

    SimPlant(FlywheelConfig c) { setup(c); }

    // an unknown motor gets the goBILDA torque.
    void setup(FlywheelConfig c) {
        boolean rev = c.motorModel.startsWith("rev-");
        boolean known = rev || c.motorModel.startsWith("gobilda-");
        double stallNm = rev ? 0.105 : 0.1442, stallAmps = rev ? 8.5 : 9.2, freeAmps = rev ? 0.4 : 0.25;
        double free = (rev ? 6000 : known ? 5400 : c.freeRpm) * RPM;
        count = c.motors.length;
        ratio = known ? c.freeRpm / 6000 : 1;
        ticks = c.ticksPerRev / c.gearRatio;
        ohms = RATED_VOLTS / stallAmps;
        ke = (RATED_VOLTS - freeAmps * ohms) / free;
        kt = stallNm / stallAmps;
        friction = kt * freeAmps;
    }

    // the energy goes to the ball while it touches the wheel.
    void shoot() {
        shotRate = -Math.log(0.88 + 0.02 * random.nextGaussian()) / CONTACT;
        shotEnd = time + CONTACT;
    }

    // one command to the hub and its answer.
    private double trip() { return 0.0028 + 0.0004 * Math.max(-3, Math.min(3, random.nextGaussian())); }

    private void transaction() { advance(trip()); }

    // returns the middle time of the read.
    double bulkRead() {
        double before = time, total = trip();
        advance(total * (0.3 + 0.4 * random.nextDouble()));
        seenTicks = Math.floor(theta);
        seenTps = hubTps();
        advance(before + total - time);
        return 0.5 * (before + time);
    }

    void advance(double seconds) {
        double h = 0.0005;
        for (double end = time + seconds; time < end; ) {
            double dt = Math.min(h, end - time);
            if (time >= nextRing) {
                nextRing += 0.01;
                ringAt = (ringAt + 1) % ring.length;
                ring[ringAt] = Math.floor(theta);
            }
            if (hubMode && time >= nextHub) {
                nextHub = time + HUB_CYCLE;
                double e = hubTarget - hubTps();
                hubSum += e;
                double out = hp * e + hi * hubSum + hd * (e - hubLast) + hf * hubTarget;
                hubLast = e;
                power = Math.max(-1, Math.min(1, out / 32767));
            }
            double emf = ke * omega / ratio;
            // battery and motor equations together, so there is no filter time.
            double load = count * power / ohms;
            double rest = openVolts - BATTERY_OHMS * HUB_AMPS;
            double loaded = (rest + BATTERY_OHMS * load * emf) / (1 + BATTERY_OHMS * load * power);
            double current = power == 0 ? 0 : (power * loaded - emf) / ohms;
            if (current * power < 0) {
                current *= BRAKE;
                loaded = rest;
            }
            volts = loaded;
            amps = count * Math.abs(current);
            double loss = (count * friction / ratio + BEARING) * Math.tanh(omega / 2) + DRAG * omega * Math.abs(omega);
            double shot = time < shotEnd ? shotRate * omega : 0;
            omega += dt * ((count * kt * current / ratio - loss) / INERTIA - shot);
            theta += dt * omega / (2 * Math.PI) * ticks;
            openVolts -= dt * BATTERY_FADE * (HUB_AMPS + count * Math.max(0, current * power));
            time += dt;
        }
    }

    private double hubTps() { return (ring[ringAt] - ring[(ringAt + 1) % ring.length]) / 0.05; }

    @Override public boolean simulated() { return true; }

    @Override public double positionTicks() { return seenTicks; }

    @Override public double velocityTps() { return seenTps; }

    @Override public double volts() {
        transaction();
        return Math.round((volts + 0.02 * random.nextGaussian()) * 1000) / 1000.0;
    }

    @Override public double amps() {
        for (int i = 0; i < count; i++) transaction();
        return amps + 0.05 * random.nextGaussian();
    }

    @Override public void setPower(double p) {
        // the SDK does not send the same power again.
        if (hubMode || p != sentPower) for (int i = 0; i < count; i++) transaction();
        hubMode = false;
        sentPower = power = p;
    }

    @Override public void setHubVelocity(double tps) {
        for (int i = 0; i < count; i++) transaction();
        if (!hubMode) {
            hubSum = 0;
            hubLast = 0;
            nextHub = time;
        }
        hubMode = true;
        hubTarget = tps;
    }

    @Override public void setHubGains(double p, double i, double d, double f) {
        for (int n = 0; n < count; n++) transaction();
        hp = p;
        hi = i;
        hd = d;
        hf = f;
    }
}
