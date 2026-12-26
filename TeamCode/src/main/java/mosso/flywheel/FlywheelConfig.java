package mosso.flywheel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

// speeds are flywheel RPM. power is motor power, -1 to 1, at nominalVolts.
public class FlywheelConfig {
    public static final int SCHEMA = 1;

    public enum Controller { CUSTOM, HUB }
    public enum Feedforward { REGRESSION, LUT, REGRESSION_LUT }
    public enum Source { HUB, POSITION }

    public String name = "untuned";

    public String[] motors = {"flywheel"};
    public boolean[] reversed = {false};
    public String encoder = "";
    public boolean encoderReversed = false;
    public boolean brake = false;

    public String motorModel = "gobilda-5203-6000";
    public double ticksPerRev = 28;
    // flywheel turns for each encoder turn.
    public double gearRatio = 1;
    // flywheel turns for each motor turn.
    public double motorRatio = 1;
    // flywheel speed at 12 V with no load.
    public double freeRpm = 6000;

    public double maxRpm = 5000;
    public double minPower = 0;
    public double maxPower = 1;
    public double minVolts = 9;

    public Controller controller = Controller.CUSTOM;
    public double kP, kI, kD, iZone, iMax = 0.2;

    public Feedforward feedforward = Feedforward.REGRESSION;
    public double kS, kV, kA;
    // RPM/s. zero disables the profile and kA.
    public double maxAccel;
    public double[] lutRpm = {};
    public double[] lutPower = {};

    public Source source = Source.HUB;
    public double windowS = 0.03;
    public double velocityTauS;
    public double derivativeTauS = 0.02;

    public double nominalVolts = 12;
    // output *= (nominalVolts / volts) ^ voltageExponent. Zero disables it.
    public double voltageExponent;

    // SDK units: 1/32767 of full power for each tick/s.
    public double hubP, hubI, hubD, hubF;

    public JSONObject meta = new JSONObject();

    public double rpmToTps(double rpm) { return rpm / 60.0 / gearRatio * ticksPerRev; }

    public double tpsToRpm(double tps) { return tps / ticksPerRev * gearRatio * 60.0; }

    public List<String> problems() {
        List<String> out = new ArrayList<>();
        double[] all = {ticksPerRev, gearRatio, motorRatio, freeRpm, maxRpm, minPower, maxPower, minVolts, kP, kI, kD, iZone, iMax,
                kS, kV, kA, maxAccel, windowS, velocityTauS, derivativeTauS, nominalVolts,
                voltageExponent, hubP, hubI, hubD, hubF};
        for (double v : all) {
            if (Double.isNaN(v) || Double.isInfinite(v)) {
                out.add("a number is not finite");
                break;
            }
        }
        if (motors.length == 0) out.add("motors is empty");
        if (Arrays.asList(motors).contains("") || new HashSet<>(Arrays.asList(motors)).size() < motors.length) out.add("each motor needs its own name");
        if (reversed.length != motors.length) out.add("reversed must have one value for each motor");
        if (!(ticksPerRev > 0)) out.add("ticksPerRev must be more than 0");
        if (!(gearRatio > 0)) out.add("gearRatio must be more than 0");
        if (!(motorRatio > 0)) out.add("motorRatio must be more than 0");
        if (!(freeRpm > 0)) out.add("freeRpm must be more than 0");
        if (!(maxRpm > 0)) out.add("maxRpm must be more than 0");
        if (!(maxPower > 0 && maxPower <= 1)) out.add("maxPower must be in (0, 1]");
        if (!(minPower >= -1 && minPower <= 0)) out.add("minPower must be in [-1, 0]");
        if (!(nominalVolts >= 6 && nominalVolts <= 16)) out.add("nominalVolts must be in [6, 16]");
        if (!(voltageExponent >= 0 && voltageExponent <= 1.5)) out.add("voltageExponent must be in [0, 1.5]");
        if (kP < 0 || kI < 0 || kD < 0 || iZone < 0 || iMax < 0 || hubP < 0 || hubI < 0 || hubD < 0 || hubF < 0) out.add("gains must not be negative");
        if (velocityTauS < 0 || derivativeTauS < 0 || windowS <= 0) out.add("filter times are not valid");
        if (source == Source.HUB && rpmToTps(maxRpm) > 32767)
            out.add("hub velocity overflows at maxRpm. Use the position source");
        if (controller == Controller.HUB && rpmToTps(maxRpm) > 32767)
            out.add("hub controller cannot reach maxRpm with this encoder");
        if (controller == Controller.HUB && (encoderReversed || !(encoder.isEmpty() || encoder.equals(motors.length > 0 ? motors[0] : ""))))
            out.add("hub controller uses only the motor encoder. Clear encoder and encoderReversed");
        if (controller == Controller.HUB && maxPower < 1) out.add("hub controller cannot limit power. Set maxPower to 1");
        try {
            LinearLut lut = new LinearLut(lutRpm, lutPower);
            if (feedforward != Feedforward.REGRESSION && lut.size() < 2) out.add("lut mode needs 2 or more points");
        } catch (IllegalArgumentException e) {
            out.add(e.getMessage());
        }
        return out;
    }

    // a change here makes the measured speed or the open motors wrong.
    boolean sameDrive(FlywheelConfig c) {
        return hardware().equals(c.hardware()) && ticksPerRev == c.ticksPerRev && gearRatio == c.gearRatio && motorRatio == c.motorRatio;
    }

    String hardware() {
        return Arrays.toString(motors) + Arrays.toString(reversed) + encoder + encoderReversed + brake;
    }

    public FlywheelConfig check() {
        List<String> p = problems();
        if (!p.isEmpty()) throw new IllegalArgumentException("flywheel config: " + p);
        return this;
    }

    boolean hasGains() { return controller == Controller.HUB ? hubP != 0 || hubF != 0 : kP != 0 || kV != 0 || lutRpm.length > 0; }

    public FlywheelConfig requireTuned() {
        if (!hasGains()) throw new IllegalStateException("the flywheel config has no gains. Run the tuner first");
        return this;
    }

    public JSONObject toJson() throws JSONException {
        JSONObject o = new JSONObject();
        o.put("schema", SCHEMA);
        o.put("name", name);
        JSONArray rev = new JSONArray();
        for (boolean b : reversed) rev.put(b);
        JSONArray names = new JSONArray();
        for (String m : motors) names.put(m);
        o.put("hardware", new JSONObject().put("motors", names).put("reversed", rev).put("encoder", encoder)
                .put("encoderReversed", encoderReversed).put("brake", brake));
        o.put("motor", new JSONObject().put("model", motorModel).put("ticksPerRev", ticksPerRev)
                .put("gearRatio", gearRatio).put("motorRatio", motorRatio).put("freeRpm", freeRpm));
        o.put("limits", new JSONObject().put("maxRpm", maxRpm).put("minPower", minPower)
                .put("maxPower", maxPower).put("minVolts", minVolts));
        o.put("controller", controller.name().toLowerCase(Locale.ROOT));
        o.put("gains", new JSONObject().put("kP", kP).put("kI", kI).put("kD", kD)
                .put("iZone", iZone).put("iMax", iMax));
        o.put("feedforward", new JSONObject().put("mode", feedforward.name().toLowerCase(Locale.ROOT)).put("kS", kS)
                .put("kV", kV).put("kA", kA).put("maxAccel", maxAccel));
        o.put("lut", new JSONObject().put("rpm", array(lutRpm)).put("power", array(lutPower)));
        o.put("filter", new JSONObject().put("source", source.name().toLowerCase(Locale.ROOT)).put("windowS", windowS)
                .put("velocityTauS", velocityTauS).put("derivativeTauS", derivativeTauS));
        o.put("voltage", new JSONObject().put("nominal", nominalVolts).put("exponent", voltageExponent));
        o.put("hub", new JSONObject().put("p", hubP).put("i", hubI).put("d", hubD).put("f", hubF));
        o.put("meta", meta);
        return o;
    }

    public static FlywheelConfig fromJson(String text) {
        try {
            return fromJson(new JSONObject(text));
        } catch (JSONException e) {
            throw new IllegalArgumentException("flywheel config: " + e.getMessage(), e);
        }
    }

    public static FlywheelConfig fromJson(JSONObject o) throws JSONException {
        int schema = o.getInt("schema");
        if (schema != SCHEMA) throw new IllegalArgumentException("flywheel config: schema " + schema + " is not supported");
        FlywheelConfig c = new FlywheelConfig();
        checkKeys(o, c.toJson(), "");
        c.name = value(o, "name", c.name);
        JSONObject h = section(o, "hardware");
        if (h.has("motors")) {
            JSONArray m = h.getJSONArray("motors");
            c.motors = new String[m.length()];
            for (int i = 0; i < m.length(); i++) c.motors[i] = typed("motors", m.get(i), String.class);
            c.reversed = new boolean[m.length()];
        }
        if (h.has("reversed")) {
            JSONArray r = h.getJSONArray("reversed");
            c.reversed = new boolean[r.length()];
            for (int i = 0; i < r.length(); i++) c.reversed[i] = typed("reversed", r.get(i), Boolean.class);
        }
        c.encoder = value(h, "encoder", c.encoder);
        c.encoderReversed = value(h, "encoderReversed", c.encoderReversed);
        c.brake = value(h, "brake", c.brake);
        JSONObject m = section(o, "motor");
        c.motorModel = value(m, "model", c.motorModel);
        c.ticksPerRev = num(m, "ticksPerRev", c.ticksPerRev);
        c.gearRatio = num(m, "gearRatio", c.gearRatio);
        c.motorRatio = num(m, "motorRatio", c.gearRatio);
        c.freeRpm = num(m, "freeRpm", c.freeRpm);
        JSONObject l = section(o, "limits");
        c.maxRpm = num(l, "maxRpm", c.maxRpm);
        c.minPower = num(l, "minPower", c.minPower);
        c.maxPower = num(l, "maxPower", c.maxPower);
        c.minVolts = num(l, "minVolts", c.minVolts);
        c.controller = pick(Controller.class, "controller", value(o, "controller", "custom"));
        JSONObject g = section(o, "gains");
        c.kP = num(g, "kP", c.kP);
        c.kI = num(g, "kI", c.kI);
        c.kD = num(g, "kD", c.kD);
        c.iZone = num(g, "iZone", c.iZone);
        c.iMax = num(g, "iMax", c.iMax);
        JSONObject f = section(o, "feedforward");
        c.feedforward = pick(Feedforward.class, "feedforward.mode", value(f, "mode", "regression"));
        c.kS = num(f, "kS", c.kS);
        c.kV = num(f, "kV", c.kV);
        c.kA = num(f, "kA", c.kA);
        c.maxAccel = num(f, "maxAccel", c.maxAccel);
        JSONObject t = section(o, "lut");
        c.lutRpm = doubles(t, "rpm");
        c.lutPower = doubles(t, "power");
        JSONObject e = section(o, "filter");
        c.source = pick(Source.class, "filter.source", value(e, "source", "hub"));
        c.windowS = num(e, "windowS", c.windowS);
        c.velocityTauS = num(e, "velocityTauS", c.velocityTauS);
        c.derivativeTauS = num(e, "derivativeTauS", c.derivativeTauS);
        JSONObject v = section(o, "voltage");
        c.nominalVolts = num(v, "nominal", c.nominalVolts);
        c.voltageExponent = num(v, "exponent", c.voltageExponent);
        JSONObject b = section(o, "hub");
        c.hubP = num(b, "p", c.hubP);
        c.hubI = num(b, "i", c.hubI);
        c.hubD = num(b, "d", c.hubD);
        c.hubF = num(b, "f", c.hubF);
        c.meta = section(o, "meta");
        return c.check();
    }

    public FlywheelConfig copy() {
        try {
            return fromJson(new JSONObject(toJson().toString()));
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    private static void checkKeys(JSONObject o, JSONObject known, String path) throws JSONException {
        for (Iterator<?> i = o.keys(); i.hasNext(); ) {
            String k = (String) i.next();
            if (!known.has(k)) throw new IllegalArgumentException("flywheel config: " + path + k + " is not known");
            if (!k.equals("meta") && known.get(k) instanceof JSONObject) checkKeys(o.getJSONObject(k), known.getJSONObject(k), path + k + ".");
        }
    }

    private static JSONObject section(JSONObject o, String key) throws JSONException {
        return o.has(key) ? o.getJSONObject(key) : new JSONObject();
    }

    private static double num(JSONObject o, String key, double fallback) throws JSONException {
        return o.has(key) ? typed(key, o.get(key), Number.class).doubleValue() : fallback;
    }

    @SuppressWarnings("unchecked")
    private static <T> T value(JSONObject o, String key, T fallback) throws JSONException {
        return o.has(key) ? typed(key, o.get(key), (Class<T>) fallback.getClass()) : fallback;
    }

    // org.json changes a wrong type without an error.
    private static <T> T typed(String key, Object v, Class<T> type) {
        if (type.isInstance(v)) return type.cast(v);
        throw new IllegalArgumentException("flywheel config: " + key + " must be " + (type == String.class ? "text" : type == Boolean.class ? "true or false" : "a number"));
    }

    private static <E extends Enum<E>> E pick(Class<E> type, String key, String text) {
        for (E e : type.getEnumConstants()) if (e.name().equalsIgnoreCase(text)) return e;
        throw new IllegalArgumentException("flywheel config: " + key + " must be one of " + Arrays.toString(type.getEnumConstants()).toLowerCase(Locale.ROOT));
    }

    private static JSONArray array(double[] v) throws JSONException {
        JSONArray a = new JSONArray();
        for (double d : v) a.put(d);
        return a;
    }

    private static double[] doubles(JSONObject o, String key) throws JSONException {
        if (!o.has(key)) return new double[0];
        JSONArray a = o.getJSONArray(key);
        double[] v = new double[a.length()];
        for (int i = 0; i < v.length; i++) v[i] = typed(key, a.get(i), Number.class).doubleValue();
        return v;
    }
}
