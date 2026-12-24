package mosso.flywheel;

// Sends only changes, because each write uses a hub transaction.
public final class HubDriver {
    private final FlywheelIO io;
    private double sentTps = Double.NaN;
    private double sentF = Double.NaN;

    public HubDriver(FlywheelIO io) { this.io = io; }

    public void run(FlywheelConfig c, double targetRpm, double voltageScale) {
        double f = c.hubF * voltageScale;
        if (Double.isNaN(sentF) || Math.abs(f - sentF) > 0.01 * Math.abs(c.hubF)) {
            io.setHubGains(c.hubP, c.hubI, c.hubD, f);
            sentF = f;
        }
        double tps = c.rpmToTps(targetRpm);
        if (tps != sentTps) io.setHubVelocity(tps);
        sentTps = tps;
    }

    public void release() { sentTps = Double.NaN; }

    public void configChanged() { sentF = Double.NaN; }
}
