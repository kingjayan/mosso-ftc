package mosso.flywheel;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.fail;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Arrays;

public class ParityTest {
    @Test
    public void badConfigsAreRejected() throws Exception {
        JSONArray bad = new JSONArray(new String(Files.readAllBytes(Paths.get(System.getProperty("testdata"), "bad_configs.json")), "UTF-8"));
        for (int i = 0; i < bad.length(); i++) {
            try {
                FlywheelConfig.fromJson(bad.getJSONObject(i).put("schema", 1).toString());
            } catch (IllegalArgumentException e) {
                continue;
            }
            fail(bad.get(i).toString());
        }
    }

    @Test
    public void goodConfigsAreAccepted() throws Exception {
        JSONArray good = new JSONArray(new String(Files.readAllBytes(Paths.get(System.getProperty("testdata"), "good_configs.json")), "UTF-8"));
        for (int i = 0; i < good.length(); i++) {
            FlywheelConfig c = FlywheelConfig.fromJson(good.getJSONObject(i).put("schema", 1).toString());
            assertEquals(c.motors.length, c.reversed.length);
        }
    }

    @Test
    public void damagedConfigsAreRejected() {
        for (String s : new String[]{"{", "{}", "{\"schema\":2}"}) {
            try {
                FlywheelConfig.fromJson(s);
            } catch (IllegalArgumentException e) {
                continue;
            }
            fail(s);
        }
    }

    @Test
    public void eachFieldSurvivesJson() throws Exception {
        FlywheelConfig c = new FlywheelConfig(), old = new FlywheelConfig();
        c.name = c.motorModel = c.encoder = "other";
        c.motors = new String[]{"left", "right"};
        c.reversed = new boolean[]{false, true};
        c.encoderReversed = c.brake = true;
        c.feedforward = FlywheelConfig.Feedforward.LUT;
        c.source = FlywheelConfig.Source.POSITION;
        c.lutRpm = new double[]{1, 2};
        c.lutPower = new double[]{0.1, 0.2};
        c.meta.put("note", "x");
        for (Field f : FlywheelConfig.class.getFields()) if (f.getType() == double.class) f.setDouble(c, 0.9 * f.getDouble(c) + 0.01);
        c.minPower = -0.1;
        FlywheelConfig copy = c.copy();
        for (Field f : FlywheelConfig.class.getFields()) {
            if (Modifier.isStatic(f.getModifiers()) || f.getName().equals("controller")) continue;
            assertNotEquals(f.getName(), text(f.get(old)), text(f.get(c)));
            assertEquals(f.getName(), text(f.get(c)), text(f.get(copy)));
        }
        c = new FlywheelConfig();
        c.controller = FlywheelConfig.Controller.HUB;
        assertEquals(c.controller, c.copy().controller);
    }

    private static String text(Object o) { return Arrays.deepToString(new Object[]{o}); }

    @Test
    public void wrongNameShowsTheRightOnes() {
        try {
            FlywheelConfig.fromJson("{\"schema\":1,\"feedforward\":{\"mode\":\"table\"}}");
            fail();
        } catch (IllegalArgumentException e) {
            assertEquals("flywheel config: feedforward.mode must be one of [regression, lut, regression_lut]", e.getMessage());
        }
    }

    @Test
    public void javaAndPythonControllersAgree() throws Exception {
        JSONObject d = new JSONObject(new String(Files.readAllBytes(Paths.get(System.getProperty("testdata"), "parity.json")), "UTF-8"));
        JSONArray t = d.getJSONArray("t"), ticks = d.getJSONArray("ticks"), hub = d.getJSONArray("hub"),
                volts = d.getJSONArray("volts"), goals = d.getJSONArray("goals"), cases = d.getJSONArray("cases");
        for (int k = 0; k < cases.length(); k++) {
            JSONObject o = cases.getJSONObject(k);
            FlywheelConfig c = FlywheelConfig.fromJson(o.getJSONObject("config"));
            JSONArray speed = o.has("hub") ? o.getJSONArray("hub") : hub;
            for (int sign = -1; sign <= 1; sign += 2) {
                FlywheelController f = new FlywheelController(c);
                VelocityEstimator e = new VelocityEstimator(c.windowS);
                for (int i = 0; i < t.length(); i++) {
                    double p = e.update(t.getDouble(i), ticks.getDouble(i));
                    double tps = c.source == FlywheelConfig.Source.HUB ? speed.getDouble(i) : p;
                    f.setTargetVelocity(sign * goals.getDouble(i));
                    double u = f.update(t.getDouble(i), sign * c.tpsToRpm(tps), volts.getDouble(i));
                    assertEquals(o.getString("name") + " row " + i, sign * o.getJSONArray("expected").getDouble(i), u, 1e-7);
                }
            }
        }
    }
}
