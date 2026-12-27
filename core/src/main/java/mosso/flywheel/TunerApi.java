package mosso.flywheel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;

// routes for the web page. it has no server, so the SDK server or a test server can use it.
public final class TunerApi {
    public static final String VERSION = "0.2.4";
    public static final String[] PATHS = {"/flywheel", "/flywheel/uplot.js", "/flywheel/uplot.css", "/flywheel/ui.js", "/flywheel/ui.css",
            "/flywheel/figtree.woff2", "/flywheel/state",
            "/flywheel/config", "/flywheel/command", "/flywheel/runs", "/flywheel/run"};

    public static final class Reply {
        public final int code;
        public final String mime;
        public final byte[] body;

        Reply(int code, String mime, byte[] body) {
            this.code = code;
            this.mime = mime;
            this.body = body;
        }
    }

    private static volatile TunerSession session;
    private static volatile String offline = "start the mosso tuner OpMode";

    private static final String LAST = "flywheel.last.json";

    private final File dir;

    public TunerApi(File dir) { this.dir = dir; }

    public static void attach(TunerSession s) {
        session = s;
        offline = "start the mosso tuner OpMode";
    }

    // the page shows this text, so the user can correct the setup.
    public static void setupError(String text) { offline = "setup error: " + text; }

    // ownPage = the request has the X-Flywheel header. A browser does not let other sites send it.
    public Reply handle(String method, String path, String query, String body, boolean ownPage) {
        try {
            boolean post = "POST".equals(method);
            if (post && !ownPage) return error(403, "the X-Flywheel header is missing");
            switch (path) {
                case "/flywheel": return resource("index.html", "text/html; charset=utf-8");
                case "/flywheel/uplot.js": return resource("uplot.js", "application/javascript");
                case "/flywheel/uplot.css": return resource("uplot.css", "text/css");
                case "/flywheel/ui.js": return resource("ui.js", "application/javascript");
                case "/flywheel/ui.css": return resource("ui.css", "text/css");
                case "/flywheel/figtree.woff2": return resource("figtree.woff2", "font/woff2");
                case "/flywheel/state": return state(query);
                case "/flywheel/config":
                    synchronized (TunerApi.class) {
                        return post ? saveConfig(query, body) : json(200, loadConfig(dir).toJson());
                    }
                case "/flywheel/command": return post ? command(body) : error(405, "use POST");
                case "/flywheel/runs": return runs();
                case "/flywheel/run": return run(query);
                default: return error(404, "not found");
            }
        } catch (JSONException | IllegalArgumentException e) {
            return error(400, e.getMessage());
        } catch (IOException e) {
            return error(500, e.getMessage());
        }
    }

    private Reply state(String query) throws JSONException {
        TunerSession s = session;
        if (s == null) return json(200, new JSONObject().put("online", false).put("message", offline).put("version", VERSION));
        return json(200, s.state(Long.parseLong(param(query, "since", "0"))).put("version", VERSION));
    }

    private Reply saveConfig(String query, String body) throws IOException, JSONException {
        boolean undo = "1".equals(param(query, "undo", "0"));
        File last = new File(dir, LAST);
        if (undo && !last.isFile()) return error(404, "there is no earlier config");
        FlywheelConfig c = FlywheelConfig.fromJson(undo ? new String(bytes(last), "UTF-8") : body);
        TunerSession s = session;
        if (s != null && s.getMode() == TunerSession.Mode.RUN) return error(409, "a run is active");
        // save=0 tests a config. The match config on disk does not change.
        boolean save = !"0".equals(param(query, "save", "1"));
        if (!save && s == null) return error(409, "start the mosso tuner OpMode");
        if (save) saveConfig(dir, c);
        if (s != null) s.postConfig(c, save);
        return json(200, new JSONObject().put("ok", true));
    }

    private Reply command(String body) throws JSONException {
        TunerSession s = session;
        if (s == null) return error(409, "start the mosso tuner OpMode");
        JSONObject o = new JSONObject(body);
        if ("start".equals(o.getString("cmd"))) {
            if (s.getMode() == TunerSession.Mode.RUN || s.isSaving()) return error(409, "the last run is not complete");
            Segment.parse(o, s.getConfig());
        }
        if (("start".equals(o.getString("cmd")) || "spin".equals(o.getString("cmd"))) && s.needsRestart()) return error(409, TunerSession.RESTART);
        s.post(o);
        return json(200, new JSONObject().put("ok", true));
    }

    private Reply runs() throws JSONException {
        String[] names = dir.list((d, n) -> n.endsWith(".csv"));
        if (names == null) names = new String[0];
        Arrays.sort(names);
        JSONArray a = new JSONArray();
        for (String n : names) a.put(n);
        return json(200, new JSONObject().put("runs", a));
    }

    private Reply run(String query) throws IOException {
        String name = param(query, "name", "");
        if (!name.matches("[A-Za-z0-9_-]+\\.csv")) return error(400, "name is not valid");
        File f = new File(dir, name);
        if (!f.isFile()) return error(404, "not found");
        return new Reply(200, "text/csv", bytes(f));
    }

    public static FlywheelConfig loadConfig(File dir) throws IOException {
        File f = new File(dir, "flywheel.json");
        if (!f.isFile()) return new FlywheelConfig();
        return FlywheelConfig.fromJson(new String(bytes(f), "UTF-8"));
    }

    public static void saveConfig(File dir, FlywheelConfig c) throws IOException, JSONException {
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("cannot make " + dir);
        File f = new File(dir, "flywheel.json");
        byte[] next = utf8(c.toJson().toString(2));
        if (f.isFile()) {
            byte[] old = bytes(f);
            // keeps the last different config for undo.
            if (!Arrays.equals(old, next)) write(dir, LAST, old);
        }
        write(dir, "flywheel.json", next);
    }

    private static void write(File dir, String name, byte[] data) throws IOException {
        File part = new File(dir, name + ".part");
        try (FileOutputStream out = new FileOutputStream(part)) {
            out.write(data);
            // teams cut the power soon after a save.
            out.getFD().sync();
        } catch (IOException e) {
            part.delete();
            throw e;
        }
        File f = new File(dir, name);
        // Windows does not rename over an old file.
        if (!part.renameTo(f) && !(f.delete() && part.renameTo(f))) throw new IOException("cannot save the config");
    }

    private static Reply resource(String name, String mime) throws IOException {
        try (InputStream in = TunerApi.class.getResourceAsStream("/mosso/flywheel/" + name)) {
            if (in == null) return error(404, name + " is not in the app. Copy core/src/main/resources");
            return new Reply(200, mime, bytes(in));
        }
    }

    private static Reply json(int code, JSONObject o) {
        return new Reply(code, "application/json", utf8(o.toString()));
    }

    private static Reply error(int code, String text) {
        try {
            return json(code, new JSONObject().put("error", String.valueOf(text)));
        } catch (JSONException e) {
            return new Reply(500, "text/plain", utf8("error"));
        }
    }

    private static String param(String query, String key, String fallback) {
        if (query == null) return fallback;
        for (String part : query.split("&")) {
            if (part.startsWith(key + "=")) return part.substring(key.length() + 1);
        }
        return fallback;
    }

    private static byte[] utf8(String s) { return s.getBytes(java.nio.charset.StandardCharsets.UTF_8); }

    private static byte[] bytes(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            return bytes(in);
        }
    }

    private static byte[] bytes(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
        return out.toByteArray();
    }
}
