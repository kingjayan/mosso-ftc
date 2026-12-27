package mosso.flywheel;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import org.junit.Test;

public class FlywheelControllerTest {
    private static FlywheelConfig config() {
        FlywheelConfig c = new FlywheelConfig();
        c.kP = 0.002;
        c.kS = 0.02;
        c.kV = 1.9e-4;
        return c;
    }

    @Test
    public void reachesTargetOnAFirstOrderPlant() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        double w = 0;
        for (int i = 0; i < 400; i++) w += 0.01 * (4300 * f.update(i * 0.01, w, 12) - 0.8 * w - 60);
        assertTrue(f.atSpeed(30));
    }

    @Test
    public void zeroTargetGivesZeroPower() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        f.update(0, 1000, 12);
        f.setTargetVelocity(0);
        assertEquals(0, f.update(0.01, 1000, 12), 0);
    }

    @Test
    public void outputStaysInLimits() {
        FlywheelConfig c = config();
        c.maxPower = 0.7;
        FlywheelController f = new FlywheelController(c);
        f.setTargetVelocity(4000);
        assertEquals(0.7, f.update(0, 0, 12), 0);
        assertEquals(0, f.update(0.01, 5500, 12), 0);
        f.setTargetVelocity(-4000);
        assertEquals(-0.7, f.update(0.02, 0, 12), 0);
    }

    @Test
    public void targetIsLimitedAndNaNIsZero() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(1e9);
        assertEquals(5000, f.getTargetVelocity(), 0);
        f.setTargetVelocity(Double.NaN);
        assertEquals(0, f.getTargetVelocity(), 0);
    }

    @Test
    public void deadEncoderFallsBackToFeedforward() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(2500);
        double u = 0;
        for (int i = 0; i < 200; i++) u = f.update(i * 0.01, 0, 12);
        assertTrue(f.hasEncoderFault());
        assertFalse(f.atSpeed(1e9));
        assertEquals(0.02 + 1.9e-4 * 2500, u, 1e-9);
        assertEquals(u, f.update(2.01, Double.NaN, 12), 1e-9);
    }

    @Test
    public void lostEncoderAtSpeedDoesNotGiveFullPower() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        double u = 0;
        for (int i = 0; i < 100; i++) f.update(i * 0.01, 3000, 12);
        for (int i = 100; i < 107; i++) u = f.update(i * 0.01, 0, 12);
        assertTrue(f.hasEncoderFault());
        assertEquals(0.02 + 1.9e-4 * 3000, u, 1e-9);
    }

    @Test
    public void oneZeroReadIsNotAFault() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        for (int i = 0; i < 300; i++) {
            f.update(i * 0.01, i % 20 == 5 ? 0 : 3000, 12);
            assertFalse(f.hasEncoderFault());
        }
    }

    @Test
    public void faultGoesAwayWhenTheWheelTurnsAgain() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(2500);
        for (int i = 0; i < 150; i++) f.update(i * 0.01, 0, 12);
        assertTrue(f.hasEncoderFault());
        for (int i = 150; i < 180; i++) f.update(i * 0.01, 2500, 12);
        assertFalse(f.hasEncoderFault());
        assertTrue(f.atSpeed(10));
    }

    @Test
    public void atSpeedWithTimeIgnoresACrossing() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        boolean ready = false;
        for (int i = 0; i < 40; i++) {
            f.update(i * 0.01, 2000 + 50 * i, 12);
            ready |= f.atSpeed(60, 0.1);
        }
        assertFalse(ready);
        for (int i = 40; i < 55; i++) {
            f.update(i * 0.01, 3000, 12);
            ready = f.atSpeed(60, 0.1);
        }
        assertTrue(ready);
    }

    @Test
    public void atSpeedWithTimeStartsAgainAfterAPause() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        for (int i = 0; i < 20; i++) {
            f.update(i * 0.01, 3000, 12);
            f.atSpeed(60, 0.1);
        }
        for (int i = 20; i < 99; i++) f.update(i * 0.01, 2500, 12);
        f.update(0.99, 3000, 12);
        assertFalse(f.atSpeed(60, 0.1));
        for (int i = 100; i < 112; i++) {
            f.update(i * 0.01, 3000, 12);
            f.atSpeed(60, 0.1);
        }
        assertTrue(f.atSpeed(60, 0.1));
    }

    @Test
    public void overspeedCutsPower() {
        FlywheelConfig c = config();
        c.kP = 0;
        FlywheelController f = new FlywheelController(c);
        f.setTargetVelocity(5000);
        assertEquals(0, f.update(0, 6500, 12), 0);
    }

    @Test
    public void integralDoesNotWindUpDuringSaturation() {
        FlywheelConfig c = config();
        c.kI = 1;
        FlywheelController f = new FlywheelController(c);
        f.setTargetVelocity(4000);
        for (int i = 0; i < 300; i++) f.update(i * 0.01, 1000, 12);
        double u = f.update(3.0, 4000, 12);
        assertEquals(0.02 + 1.9e-4 * 4000, u, 1e-6);
    }

    @Test
    public void voltageCompensationScalesAndIgnoresBadReadings() {
        FlywheelConfig c = config();
        c.voltageExponent = 1;
        FlywheelController f = new FlywheelController(c);
        assertEquals(12.0 / 10, f.voltageScale(10), 1e-12);
        assertEquals(1, f.voltageScale(0), 0);
        assertEquals(1, f.voltageScale(Double.NaN), 0);
    }

    @Test
    public void impossibleSpeedDoesNotStayInTheController() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        f.update(0, 3000, 12);
        f.update(1e-9, 1e300, 12);
        f.update(2e-9, 1e300, 12);
        f.update(3e-9, 3000, 12);
        double u = f.update(0.01, 3000, 12);
        assertTrue("power is " + u, u > 0 && u <= 1);
    }

    @Test
    public void nanSpeedIsAFaultUntilAGoodValue() {
        FlywheelController f = new FlywheelController(config());
        f.setTargetVelocity(3000);
        f.update(0, 3000, 12);
        assertTrue(f.atSpeed(50));
        f.update(0.01, Double.NaN, 12);
        assertTrue(f.hasEncoderFault());
        assertFalse(f.atSpeed(50));
        f.update(0.02, 3000, 12);
        assertFalse(f.hasEncoderFault());
        assertTrue(f.atSpeed(50));
    }

    @Test
    public void badConfigsAreRejected() {
        String[] bad = {"{\"schema\":2}", "{\"schema\":1,\"limits\":{\"maxPower\":2}}", "{\"schema\":1,\"gains\":{\"kP\":-1}}", "{",
                "{\"schema\":1,\"lut\":{\"rpm\":[2,1],\"power\":[0,1]}}", "{\"schema\":1,\"feedforward\":{\"mode\":\"lut\"}}",
                "{\"schema\":1,\"motor\":{\"ticksPerRev\":8192}}", "{\"schema\":1,\"controller\":\"magic\"}",
                "{\"schema\":1,\"gains\":{\"kp\":1}}", "{\"schema\":1,\"controler\":\"hub\"}",
                "{\"schema\":1,\"controller\":\"hub\",\"limits\":{\"maxPower\":0.5}}",
                "{\"schema\":1,\"controller\":\"hub\",\"hardware\":{\"encoder\":\"other\"}}",
                "{\"schema\":1,\"controller\":\"hub\",\"hardware\":{\"encoderReversed\":true}}"};
        for (String s : bad) {
            try {
                FlywheelConfig.fromJson(s);
            } catch (IllegalArgumentException e) {
                continue;
            }
            fail(s);
        }
    }

    @Test
    public void configSurvivesJson() throws Exception {
        FlywheelConfig c = config();
        c.motors = new String[]{"left", "right"};
        c.reversed = new boolean[]{false, true};
        c.lutRpm = new double[]{1, 2};
        c.lutPower = new double[]{0.1, 0.2};
        assertEquals(c.toJson().toString(), c.copy().toJson().toString());
    }
}
