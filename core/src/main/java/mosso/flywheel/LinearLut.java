package mosso.flywheel;

public final class LinearLut {
    private final double[] x;
    private final double[] y;

    public LinearLut(double[] x, double[] y) {
        if (x.length != y.length) throw new IllegalArgumentException("lut: rpm and power lengths differ");
        for (int i = 0; i < x.length; i++) {
            if (!finite(x[i]) || !finite(y[i])) throw new IllegalArgumentException("lut: value is not finite");
            if (i > 0 && x[i] <= x[i - 1]) throw new IllegalArgumentException("lut: rpm must increase");
        }
        this.x = x.clone();
        this.y = y.clone();
    }

    public int size() { return x.length; }

    public double[] rpm() { return x.clone(); }

    public double[] power() { return y.clone(); }

    // extend = continue the end slopes. Otherwise hold the end values.
    public double get(double q, boolean extend) {
        int n = x.length;
        if (n == 0) return 0;
        if (n == 1) return y[0];
        if (!extend) {
            if (q <= x[0]) return y[0];
            if (q >= x[n - 1]) return y[n - 1];
        }
        int i = 0;
        while (i < n - 2 && q > x[i + 1]) i++;
        double f = (q - x[i]) / (x[i + 1] - x[i]);
        return y[i] + f * (y[i + 1] - y[i]);
    }

    // Moves the two nodes around q by a share of delta.
    void nudge(double q, double delta) {
        int n = x.length;
        if (n < 2 || q < x[0] || q > x[n - 1]) return;
        int i = 0;
        while (i < n - 2 && q > x[i + 1]) i++;
        double f = (q - x[i]) / (x[i + 1] - x[i]);
        y[i] += (1 - f) * delta;
        y[i + 1] += f * delta;
    }

    private static boolean finite(double v) { return !Double.isNaN(v) && !Double.isInfinite(v); }
}
