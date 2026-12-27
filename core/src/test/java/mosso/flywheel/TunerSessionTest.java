package mosso.flywheel;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.json.JSONObject;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.nio.charset.StandardCharsets;

public class TunerSessionTest {
    @Rule public TemporaryFolder folder = new TemporaryFolder();
    private final Plant io = new Plant();
    private TunerSession s;
    private double t;

    static class Plant implements FlywheelIO {
        double w, ticks, power, volts = 12.5, sign = 1, hub = Double.NaN;

        void step(double dt) {
            w += dt * (4300 * power - 0.8 * w - (w > 0 ? 60 : 0));
            ticks += sign * w * dt * 28 / 60;
        }

        @Override public double positionTicks() { return Math.floor(ticks); }
        @Override public double velocityTps() { return sign * w * 28 / 60; }
        @Override public double volts() { return volts; }
        @Override public double amps() { return Double.NaN; }
        @Override public void setPower(double p) { power = p; }
        @Override public void setHubVelocity(double tps) { hub = tps; }
        @Override public void setHubGains(double p, double i, double d, double f) {}
    }

    @Before
    public void setUp() {
        FlywheelConfig c = new FlywheelConfig();
        c.kP = 0.002;
        c.kV = 1.9e-4;
        s = new TunerSession(io, c, folder.getRoot());
        TunerApi.attach(s);
    }

    private void run(double seconds) {
        for (double end = t + seconds; t < end; t += 0.01) {
            io.step(0.01);
            s.tick(t);
        }
    }

    private void send(String json) throws Exception { s.post(new JSONObject(json)); }

    private void waitForSave() throws Exception {
        for (int i = 0; i < 200 && s.isSaving(); i++) Thread.sleep(10);
    }

    @Test
    public void characterizeRunsAndSaves() throws Exception {
        send("{cmd:start,plan:characterize,beat:false}");
        run(1);
        assertEquals(TunerSession.Mode.RUN, s.getMode());
        run(90);
        waitForSave();
        assertEquals("run complete", s.getMessage());
        TunerApi.Reply r = new TunerApi(folder.getRoot()).handle("GET", "/flywheel/run", "name=" + s.getLastRun(), "", false);
        String csv = new String(r.body, StandardCharsets.UTF_8);
        assertTrue(csv.startsWith("#{"));
        assertTrue(csv.trim().endsWith(",ok"));
        assertEquals(0, io.power, 0);
    }

    @Test
    public void stopCutsPowerAndKeepsData() throws Exception {
        send("{cmd:start,plan:validate}");
        run(1);
        send("{cmd:stop}");
        run(0.02);
        assertEquals(0, io.power, 0);
        waitForSave();
        assertFalse(s.getLastRun().isEmpty());
    }

    @Test
    public void speedNeedsGains() throws Exception {
        FlywheelConfig c = s.getConfig().copy();
        c.kP = c.kV = 0;
        for (FlywheelConfig.Controller type : FlywheelConfig.Controller.values()) {
            c.controller = type;
            s.postConfig(c, true);
            for (String cmd : new String[]{"{cmd:spin,rpm:2000}", "{cmd:start,plan:validate}"}) {
                send(cmd);
                run(0.1);
                assertEquals(TunerSession.Mode.IDLE, s.getMode());
                assertTrue(s.getMessage(), s.getMessage().contains("no gains"));
            }
        }
        send("{cmd:start,plan:characterize}");
        run(0.1);
        assertEquals(TunerSession.Mode.RUN, s.getMode());
    }

    @Test
    public void spinStopsWithoutTheWebPage() throws Exception {
        send("{cmd:spin,rpm:2000}");
        run(1.5);
        assertTrue(io.power > 0);
        send("{cmd:beat}");
        run(1.5);
        assertTrue(io.power > 0);
        run(1);
        assertEquals(0, io.power, 0);
        assertEquals(TunerSession.Mode.IDLE, s.getMode());
    }

    @Test
    public void planStopsWithoutTheComputer() throws Exception {
        send("{cmd:start,plan:characterize}");
        run(4);
        send("{cmd:beat}");
        run(4);
        assertEquals(TunerSession.Mode.RUN, s.getMode());
        run(2);
        assertEquals(TunerSession.Mode.IDLE, s.getMode());
        assertEquals(0, io.power, 0);
        waitForSave();
        assertFalse(s.getLastRun().isEmpty());
    }

    @Test
    public void testConfigDoesNotChangeTheSavedConfig() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        String a = new FlywheelConfig().toJson().put("name", "match").toString(), b = a.replace("match", "test");
        assertEquals(200, api.handle("POST", "/flywheel/config", null, a, true).code);
        assertEquals(200, api.handle("POST", "/flywheel/config", "save=0", b, true).code);
        run(0.02);
        assertEquals("test", s.getConfig().name);
        assertEquals("match", TunerApi.loadConfig(folder.getRoot()).name);
    }

    @Test
    public void undoSwapsTheLastTwoConfigs() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        assertEquals(404, api.handle("POST", "/flywheel/config", "undo=1", "", true).code);
        String a = new FlywheelConfig().toJson().put("name", "match").toString();
        for (String name : new String[]{"match", "new", "new"}) api.handle("POST", "/flywheel/config", null, a.replace("match", name), true);
        for (String name : new String[]{"match", "new"}) {
            assertEquals(200, api.handle("POST", "/flywheel/config", "undo=1", "", true).code);
            assertEquals(name, TunerApi.loadConfig(folder.getRoot()).name);
        }
    }

    @Test
    public void manySavesAtOneTimeWork() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        String a = new FlywheelConfig().toJson().toString();
        java.util.concurrent.atomic.AtomicInteger bad = new java.util.concurrent.atomic.AtomicInteger();
        Thread[] all = new Thread[8];
        for (int k = 0; k < all.length; k++) {
            String c = a.replace("untuned", "n" + k);
            all[k] = new Thread(() -> {
                for (int i = 0; i < 40; i++) if (api.handle("POST", "/flywheel/config", null, c, true).code != 200) bad.incrementAndGet();
            });
            all[k].start();
        }
        for (Thread x : all) x.join();
        assertEquals(0, bad.get());
    }

    @Test
    public void lowerLimitAppliesToAHubSpin() throws Exception {
        FlywheelConfig c = new FlywheelConfig();
        c.controller = FlywheelConfig.Controller.HUB;
        c.hubF = 12;
        s.postConfig(c, true);
        send("{cmd:spin,rpm:4500,beat:false}");
        run(0.1);
        assertEquals(2100, io.hub, 1e-9);
        c.maxRpm = 3000;
        s.postConfig(c, true);
        run(0.1);
        assertEquals(1400, io.hub, 1e-9);
    }

    @Test
    public void hubTakesASpinBackFromTheCustomController() throws Exception {
        FlywheelConfig c = s.getConfig().copy();
        c.hubF = 12;
        c.controller = FlywheelConfig.Controller.HUB;
        s.postConfig(c, true);
        send("{cmd:spin,rpm:3000,beat:false}");
        run(0.1);
        c.controller = FlywheelConfig.Controller.CUSTOM;
        s.postConfig(c, true);
        run(0.1);
        io.hub = Double.NaN;
        c.controller = FlywheelConfig.Controller.HUB;
        s.postConfig(c, true);
        run(0.1);
        assertEquals(1400, io.hub, 1e-9);
    }

    @Test
    public void newRatioOrMotorStopsASpin() throws Exception {
        for (int i = 0; i < 2; i++) {
            send("{cmd:spin,rpm:2000,beat:false}");
            run(0.5);
            assertTrue(io.power > 0);
            FlywheelConfig c = s.getConfig().copy();
            if (i == 0) c.gearRatio = c.motorRatio = 0.5;
            else c.motors[0] = "other";
            s.postConfig(c, true);
            run(0.1);
            assertEquals(0, io.power, 0);
            assertEquals(TunerSession.Mode.IDLE, s.getMode());
        }
    }

    @Test
    public void lostComputerBringsBackTheSavedConfig() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        String a = s.getConfig().toJson().put("name", "match").toString(), b = a.replace("match", "test");
        api.handle("POST", "/flywheel/config", null, a, true);
        api.handle("POST", "/flywheel/config", "save=0", b, true);
        send("{cmd:start,plan:characterize}");
        run(4);
        assertEquals("test", s.getConfig().name);
        run(2);
        assertEquals("match", s.getConfig().name);
    }

    @Test
    public void stateHasTheVersion() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        for (int i = 0; i < 2; i++) {
            String state = new String(api.handle("GET", "/flywheel/state", null, "", false).body, StandardCharsets.UTF_8);
            assertEquals(TunerApi.VERSION, new JSONObject(state).getString("version"));
            assertEquals(i == 1, !new JSONObject(state).has("simulated"));
            TunerApi.attach(null);
        }
    }

    @Test
    public void oldLogIsNotOverwritten() throws Exception {
        long now = System.currentTimeMillis() / 1000;
        for (long i = now; i < now + 5; i++) assertTrue(folder.newFile(i + "-validate.csv").exists());
        stopCutsPowerAndKeepsData();
        assertTrue(Long.parseLong(s.getLastRun().split("-")[0]) >= now + 5);
    }

    @Test
    public void changedHardwareNeedsARestart() throws Exception {
        FlywheelConfig c = s.getConfig().copy();
        c.reversed = new boolean[]{true};
        s.postConfig(c, true);
        run(0.02);
        assertEquals(409, new TunerApi(folder.getRoot()).handle("POST", "/flywheel/command", null, "{\"cmd\":\"start\",\"plan\":\"validate\"}", true).code);
        send("{cmd:spin,rpm:2000}");
        run(0.1);
        assertEquals(0, io.power, 0);
        assertTrue(s.getMessage(), s.getMessage().contains("OpMode"));
    }

    @Test
    public void setupErrorIsOnThePage() {
        TunerApi.attach(null);
        TunerApi.setupError("no motor x");
        assertTrue(new String(new TunerApi(folder.getRoot()).handle("GET", "/flywheel/state", null, "", false).body, StandardCharsets.UTF_8).contains("no motor x"));
    }

    @Test
    public void otherSitesCannotSendCommands() {
        TunerApi api = new TunerApi(folder.getRoot());
        assertEquals(403, api.handle("POST", "/flywheel/command", null, "{\"cmd\":\"spin\",\"rpm\":2000}", false).code);
        run(0.1);
        assertEquals(0, io.power, 0);
    }

    @Test
    public void faultsCutPower() throws Exception {
        io.sign = 0;
        send("{cmd:spin,rpm:2000,beat:false}");
        run(2);
        assertFault("encoder");
        io.sign = -1;
        send("{cmd:spin,rpm:2000,beat:false}");
        run(2);
        assertFault("direction");
        io.sign = 1;
        io.volts = 8;
        send("{cmd:spin,rpm:2000,beat:false}");
        run(1);
        assertFault("battery");
        io.volts = 12.5;
        io.w = 6500;
        send("{cmd:spin,rpm:2000,beat:false}");
        run(0.05);
        assertFault("overspeed");
    }

    private void assertFault(String text) {
        assertEquals(TunerSession.Mode.FAULT, s.getMode());
        assertTrue(s.getMessage(), s.getMessage().contains(text));
        assertEquals(0, io.power, 0);
        io.w = 0;
    }

    @Test
    public void unsafeCommandsAreRejected() throws Exception {
        TunerApi api = new TunerApi(folder.getRoot());
        String[] bad = {"{\"cmd\":\"start\",\"segments\":[{\"label\":\"x\",\"kind\":\"power\",\"to\":1.5,\"s\":1}]}",
                "{\"cmd\":\"start\",\"segments\":[{\"label\":\"x\",\"kind\":\"velocity\",\"to\":9000,\"s\":1}]}",
                "{\"cmd\":\"start\",\"segments\":[{\"label\":\"x\",\"kind\":\"power\",\"to\":0.5,\"s\":1e9}]}",
                "{\"cmd\":\"start\",\"plan\":\"shoot\",\"rpm\":[2000,2000,2000,2000],\"seconds\":80}",
                "{\"cmd\":\"start\",\"plan\":\"nothing\"}", "{"};
        for (String b : bad) assertEquals(b, 400, api.handle("POST", "/flywheel/command", null, b, true).code);
        assertEquals(400, api.handle("GET", "/flywheel/run", "name=../../etc/passwd", "", false).code);
        send("{cmd:spin,rpm:99999}");
        run(0.1);
        assertEquals(0, io.power, 0);
    }

    @Test
    public void failedLogLeavesNoPartFile() throws Exception {
        java.io.File dir = folder.newFolder("logs");
        assertTrue(new java.io.File(dir, "a.csv/x").mkdirs());
        RunLog log = new RunLog();
        log.begin("a.csv", "holds", new FlywheelConfig(), new java.util.ArrayList<>(), true);
        try {
            log.write(dir, "a.csv", "ok");
            org.junit.Assert.fail();
        } catch (java.io.IOException e) {
            assertFalse(new java.io.File(dir, "a.csv.part").exists());
        }
    }

    @Test
    public void webPageIsInTheJar() {
        for (String name : new String[]{"uplot.js", "uplot.css", "ui.js", "ui.css", "figtree.woff2"})
            assertEquals(name, 200, new TunerApi(folder.getRoot()).handle("GET", "/flywheel/" + name, null, "", false).code);
    }
}
