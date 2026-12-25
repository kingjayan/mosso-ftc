package mosso.flywheel.ftc;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import org.junit.Test;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelIO;

public class FlywheelTest {
    private final FakeIO io = new FakeIO();

    static class FakeIO implements FlywheelIO {
        double tps, ticks, power, hub = Double.NaN;
        boolean frozen;

        @Override public double positionTicks() { return frozen ? ticks : ticks++; }
        @Override public double velocityTps() { return tps; }
        @Override public double volts() { return 12; }
        @Override public double amps() { return Double.NaN; }
        @Override public void setPower(double p) {
            power = p;
            hub = Double.NaN;
        }
        @Override public void setHubVelocity(double v) { hub = v; }
        @Override public void setHubGains(double p, double i, double d, double f) {}
    }

    private static FlywheelConfig config(FlywheelConfig.Controller type) {
        FlywheelConfig c = new FlywheelConfig();
        c.controller = type;
        c.kV = 1.0 / 6000;
        c.kP = 0.001;
        c.hubP = 20;
        c.hubF = 12;
        return c;
    }

    private void run(Flywheel f, double seconds) throws Exception {
        for (long end = System.nanoTime() + (long) (seconds * 1e9); System.nanoTime() < end; Thread.sleep(5)) f.update();
    }

    @Test
    public void customControllerSetsPower() throws Exception {
        Flywheel f = new Flywheel(io, config(FlywheelConfig.Controller.CUSTOM));
        io.tps = 3000 * 28 / 60.0;
        f.setTargetRpm(3000);
        run(f, 0.05);
        assertEquals(0.5, io.power, 1e-6);
        assertEquals(3000, f.getRpm(), 1e-6);
        assertTrue(f.atSpeed(10));
        f.stop();
        assertEquals(0, io.power, 0);
        assertFalse(f.atSpeed(10));
    }

    @Test
    public void hubControllerSetsVelocityAndStops() throws Exception {
        Flywheel f = new Flywheel(io, config(FlywheelConfig.Controller.HUB));
        io.tps = 1400;
        f.setTargetRpm(3000);
        run(f, 0.05);
        assertEquals(1400, io.hub, 1e-9);
        f.setTargetRpm(0);
        f.update();
        assertEquals(0, io.power, 0);
        assertTrue(Double.isNaN(io.hub));
    }

    @Test
    public void hubControllerDoesNotRunAwayWithoutAnEncoder() throws Exception {
        Flywheel f = new Flywheel(io, config(FlywheelConfig.Controller.HUB));
        f.setTargetRpm(1200);
        run(f, 1.3);
        assertTrue(f.hasEncoderFault());
        assertTrue(Double.isNaN(io.hub));
        assertEquals(0.2, io.power, 1e-6);
    }

    @Test
    public void hubControllerStopsOnOverspeed() throws Exception {
        Flywheel f = new Flywheel(io, config(FlywheelConfig.Controller.HUB));
        f.setTargetRpm(3000);
        io.tps = 6100 * 28 / 60.0;
        run(f, 0.05);
        assertTrue(Double.isNaN(io.hub));
        assertEquals(0, io.power, 0);
    }

    @Test
    public void oldBulkDataIsAFault() throws Exception {
        Flywheel f = new Flywheel(io, config(FlywheelConfig.Controller.CUSTOM));
        io.tps = 1400;
        f.setTargetRpm(3000);
        run(f, 0.5);
        assertFalse(f.hasEncoderFault());
        io.frozen = true;
        run(f, 0.5);
        assertTrue(f.hasEncoderFault());
        io.frozen = false;
        run(f, 0.5);
        assertFalse(f.hasEncoderFault());
    }

    @Test
    public void emptyGainsAreRejected() {
        for (FlywheelConfig.Controller type : FlywheelConfig.Controller.values()) {
            FlywheelConfig c = new FlywheelConfig();
            c.controller = type;
            try {
                new Flywheel(io, c);
            } catch (IllegalStateException e) {
                continue;
            }
            fail(type.name());
        }
    }
}
