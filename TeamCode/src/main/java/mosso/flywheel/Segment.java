package mosso.flywheel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public final class Segment {
    // the log has space for 300 s with a 5 ms loop.
    private static final double MAX_SECONDS = 300;

    public enum Kind { POWER, VELOCITY, COAST }

    public final String label;
    public final Kind kind;
    public final double from;
    public final double to;
    public final double seconds;
    public double above;
    public double below;
    public boolean settle;

    public Segment(String label, Kind kind, double from, double to, double seconds) {
        this.label = label;
        this.kind = kind;
        this.from = from;
        this.to = to;
        this.seconds = seconds;
    }

    Segment above(double rpm) { above = rpm; return this; }

    Segment below(double rpm) { below = rpm; return this; }

    Segment settle() { settle = true; return this; }

    double value(double elapsed) { return from + (to - from) * Math.min(1, elapsed / seconds); }

    void check(FlywheelConfig c) {
        double top = Math.max(Math.abs(from), Math.abs(to));
        if (Double.isNaN(from + to + seconds + above + below)) throw new IllegalArgumentException(label + ": value is not a number");
        if (!(seconds > 0 && seconds <= 120)) throw new IllegalArgumentException(label + ": time must be in (0, 120] s");
        if (kind == Kind.POWER && (top > c.maxPower || Math.min(from, to) < 0))
            throw new IllegalArgumentException(label + ": power is out of limits");
        if (kind == Kind.VELOCITY && (top > c.maxRpm || Math.min(from, to) < 0))
            throw new IllegalArgumentException(label + ": speed is out of limits");
    }

    JSONObject toJson() throws JSONException {
        return new JSONObject().put("label", label).put("kind", kind.name().toLowerCase(Locale.ROOT)).put("from", from)
                .put("to", to).put("s", seconds).put("above", above).put("below", below).put("settle", settle);
    }

    static Segment fromJson(JSONObject o) throws JSONException {
        double to = o.optDouble("to", 0);
        Segment s = new Segment(o.getString("label"), Kind.valueOf(o.getString("kind").toUpperCase(Locale.ROOT)),
                o.optDouble("from", to), to, o.getDouble("s"));
        s.above = o.optDouble("above", 0);
        s.below = o.optDouble("below", 0);
        s.settle = o.optBoolean("settle", false);
        return s;
    }

    // open-loop holds, a braking step, and two bursts with coast. the last burst and coast check the model.
    public static List<Segment> characterize(FlywheelConfig c) {
        List<Segment> out = new ArrayList<>();
        double over = 1.05 * c.maxRpm;
        for (double f : new double[]{0.25, 0.4, 0.55, 0.7, 0.85, 1.0}) {
            double p = level(c, f);
            out.add(new Segment("hold", Kind.POWER, p, p, 7).settle().above(over));
        }
        double low = level(c, 0.4);
        out.add(new Segment("down", Kind.POWER, low, low, 6).settle());
        for (int i = 0; i < 2; i++) {
            out.add(new Segment("burst", Kind.POWER, c.maxPower, c.maxPower, 5).above(0.95 * c.maxRpm));
            out.add(new Segment("coast", Kind.COAST, 0, 0, 8).below(0.05 * c.maxRpm));
        }
        return out;
    }

    private static double level(FlywheelConfig c, double f) {
        return Math.min(c.maxPower, 1.08 * f * c.maxRpm / c.freeRpm);
    }

    public static List<Segment> validate(double... rpm) {
        List<Segment> out = new ArrayList<>();
        int n = rpm.length;
        for (double r : rpm) out.add(new Segment("step", Kind.VELOCITY, r, r, 3));
        if (n > 1) {
            // without braking, the flywheel needs many seconds to slow down.
            out.add(new Segment("step", Kind.VELOCITY, rpm[0], rpm[0], 9));
            out.add(new Segment("ramp", Kind.VELOCITY, rpm[0], rpm[n - 1], 4));
            out.add(new Segment("coast", Kind.COAST, 0, 0, 3));
            out.add(new Segment("step", Kind.VELOCITY, rpm[n / 2], rpm[n / 2], 3));
        }
        return out;
    }

    // closed-loop holds for the LUT.
    public static List<Segment> holds(double... rpm) {
        List<Segment> out = new ArrayList<>();
        for (double r : rpm) out.add(new Segment("hold", Kind.VELOCITY, r, r, 6).settle());
        return out;
    }

    public static List<Segment> shoot(double seconds, double... rpm) {
        List<Segment> out = new ArrayList<>();
        for (double r : rpm) out.add(new Segment("shoot", Kind.VELOCITY, r, r, seconds));
        return out;
    }

    static List<Segment> parse(JSONObject cmd, FlywheelConfig c) throws JSONException {
        List<Segment> out = new ArrayList<>();
        JSONArray custom = cmd.optJSONArray("segments");
        if (custom != null) {
            for (int i = 0; i < custom.length(); i++) out.add(fromJson(custom.getJSONObject(i)));
        } else {
            JSONArray a = cmd.optJSONArray("rpm");
            double[] rpm = {0.45 * c.maxRpm, 0.65 * c.maxRpm, 0.85 * c.maxRpm};
            if (a != null && a.length() > 0) {
                rpm = new double[a.length()];
                for (int i = 0; i < rpm.length; i++) rpm[i] = a.getDouble(i);
            }
            String plan = cmd.getString("plan");
            switch (plan) {
                case "characterize": out = characterize(c); break;
                case "validate": out = validate(rpm); break;
                case "holds": out = holds(rpm); break;
                case "shoot": out = shoot(cmd.optDouble("seconds", 40), rpm); break;
                default: throw new IllegalArgumentException("plan " + plan + " is not known");
            }
        }
        if (out.isEmpty()) throw new IllegalArgumentException("plan is empty");
        double total = 0;
        for (Segment s : out) {
            s.check(c);
            total += s.seconds;
        }
        if (total > MAX_SECONDS)
            throw new IllegalArgumentException("the plan is " + Math.round(total) + " s long. The limit is " + Math.round(MAX_SECONDS) + " s. Use fewer speeds or less time");
        return out;
    }
}
