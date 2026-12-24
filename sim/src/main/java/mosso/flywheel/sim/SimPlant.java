package mosso.flywheel.sim;

import java.util.Random;

import mosso.flywheel.FlywheelIO;

// This plant is separate from the Python model on purpose. It has cogging, a heat drift and hub PIDF cycles.
final class SimPlant implements FlywheelIO {
    static final double FREE_RPM = 5600;
    static final double STALL_NM = 0.144;
    static final double STALL_AMPS = 9.2;
    static final double INERTIA = 3.2e-4;
    static final double COULOMB = 0.0045;
    static final double VISCOUS = 3.0e-6;
    static final double DRAG = 2.2e-8;
    static final double TICKS = 28;

    private final Random random = new Random(7);
    private final double[] ring = new double[6];
    private int ringAt;
    private double nextRing;
    private double nextHub;
    double time;
    private double theta;
    private double omega;
    private double openVolts = 13.1;
    private double volts = 13.1;
    private double amps;
    private double power;
    private double hubTarget;
    private boolean hubMode;
    private double hp, hi, hd, hf, hubSum, hubLast;
    private double heat = 1;

    void shoot() { omega *= 0.88 + 0.02 * random.nextGaussian(); }

    void advance(double seconds) {
        double h = 0.0005;
        for (double end = time + seconds; time < end; time += h) {
            if (time >= nextRing) {
                nextRing += 0.01;
                ringAt = (ringAt + 1) % ring.length;
                ring[ringAt] = Math.floor(theta);
            }
            if (hubMode && time >= nextHub) {
                nextHub = time + 0.05;
                double e = hubTarget - velocityTps();
                hubSum += e;
                double out = hp * e + hi * hubSum + hd * (e - hubLast) + hf * hubTarget;
                hubLast = e;
                power = Math.max(-1, Math.min(1, out / 32767));
            }
            double ke = 12 / (FREE_RPM * Math.PI / 30);
            double r = 12 / STALL_AMPS * heat;
            double current = power == 0 ? 0 : (power * volts - ke * omega) / r;
            if (current < 0) current *= 0.6;
            double kt = STALL_NM / STALL_AMPS;
            double friction = COULOMB * Math.tanh(omega / 2) + VISCOUS * omega + DRAG * omega * Math.abs(omega);
            double cogging = 0.002 * Math.sin(theta / TICKS * 2 * Math.PI * 6);
            omega += h * (kt * current - friction + cogging) / INERTIA;
            theta += h * omega / (2 * Math.PI) * TICKS;
            amps = Math.abs(current);
            double load = Math.max(0, current * power) + 0.8;
            volts += h / 0.02 * (openVolts - 0.09 * load - volts);
            openVolts -= h * load * 2e-5;
            heat = Math.min(1.12, heat + h * current * current * 2e-6);
        }
    }

    @Override public boolean simulated() { return true; }

    @Override public double positionTicks() { return Math.floor(theta); }

    @Override public double velocityTps() { return (ring[ringAt] - ring[(ringAt + 1) % ring.length]) / 0.05; }

    @Override public double volts() { return Math.round((volts + 0.02 * random.nextGaussian()) * 1000) / 1000.0; }

    @Override public double amps() { return amps + 0.05 * random.nextGaussian(); }

    @Override public void setPower(double p) {
        hubMode = false;
        power = p;
    }

    @Override public void setHubVelocity(double tps) {
        if (!hubMode) {
            hubSum = 0;
            hubLast = 0;
            nextHub = time;
        }
        hubMode = true;
        hubTarget = tps;
    }

    @Override public void setHubGains(double p, double i, double d, double f) {
        hp = p;
        hi = i;
        hd = d;
        hf = f;
    }
}
