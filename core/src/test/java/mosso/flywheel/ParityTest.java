package mosso.flywheel;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.fail;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.nio.file.Files;
import java.nio.file.Paths;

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
            fail(bad.getString(i));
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
