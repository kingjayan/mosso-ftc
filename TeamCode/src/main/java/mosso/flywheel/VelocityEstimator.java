package mosso.flywheel;

// Velocity from encoder position over a time window. Units: ticks/s.
public final class VelocityEstimator {
    private static final int N = 128;
    private final double[] t = new double[N];
    private final double[] p = new double[N];
    private int head;
    private int count;
    private double window;

    public VelocityEstimator(double windowS) { setWindow(windowS); }

    public void setWindow(double windowS) { window = Math.max(0.001, windowS); }

    public void reset() { count = 0; }

    public double update(double timeS, double ticks) {
        if (count > 0 && timeS <= t[head]) return current();
        head = (head + 1) % N;
        t[head] = timeS;
        p[head] = ticks;
        if (count < N) count++;
        return current();
    }

    private double current() {
        if (count < 2) return 0;
        int j = head;
        for (int k = 1; k < count; k++) {
            j = (head - k + N) % N;
            if (t[head] - t[j] >= window - 1e-9) break;
        }
        return (p[head] - p[j]) / (t[head] - t[j]);
    }
}
