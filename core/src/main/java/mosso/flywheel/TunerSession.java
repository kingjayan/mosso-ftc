package mosso.flywheel;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

// tick() runs in the robot loop. All other public methods are safe from the web thread.
public final class TunerSession {
    public enum Mode { IDLE, SPIN, RUN, FAULT }

    private static final int LIVE = 1500;
    private static final double LIVE_PERIOD = 0.04;
    private static final double SPIN_TIMEOUT = 2.0;
    private static final double RUN_TIMEOUT = 5.0;
    static final String RESTART = "the robot setup changed. Stop and start the OpMode";
    private static final String NO_GAINS = "the robot has no gains. Run auto tune first";

    private final FlywheelIO io;
    private final HubDriver hub;
    private final File dir;
    private final String hardware;
    private final ConcurrentLinkedQueue<JSONObject> commands = new ConcurrentLinkedQueue<>();
    private final ExecutorService writer = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "flywheel-log");
        t.setDaemon(true);
        t.setPriority(Thread.MIN_PRIORITY);
        return t;
    });
    private final RunLog log = new RunLog();
    private final double[][] live = new double[LIVE][5];
    private long liveCount;
    private final VelocityEstimator position = new VelocityEstimator(0.03);

    private volatile FlywheelConfig config;
    private FlywheelConfig saved;
    private volatile Mode mode = Mode.IDLE;
    private volatile String message = "ready";
    private volatile String runName = "";
    private volatile String lastRun = "";
    private volatile String segmentLabel = "";
    private volatile boolean saving;
    private volatile double loopMs;
    // changes at each stop command and at each start of the OpMode.
    private volatile long stopId = System.currentTimeMillis();

    private FlywheelController controller;
    private List<Segment> plan;
    private int index;
    private double runStart;
    private double segStart;
    private double lastT = Double.NaN;
    private double lastBeat;
    private boolean needsBeat;
    private double lastLive;
    private double command;
    private int marks;
    private double stallTime;
    private double wrongTime;
    private double lowTime;
    private double settleT;
    private double settleSum;
    private int settleN;
    private double settlePrev;
    private double settledAt;

    public TunerSession(FlywheelIO io, FlywheelConfig config, File dir) {
        this.io = io;
        hub = new HubDriver(io);
        this.dir = dir;
        hardware = config.hardware();
        apply(config.copy());
        saved = this.config;
    }

    private void apply(FlywheelConfig c) {
        config = c;
        if (controller == null) controller = new FlywheelController(c);
        else controller.setConfig(c);
        position.setWindow(c.windowS);
        hub.configChanged();
    }

    public void post(JSONObject cmd) { commands.add(cmd); }

    public void postConfig(FlywheelConfig c, boolean save) {
        try {
            commands.add(new JSONObject().put("cmd", "config").put("config", c.toJson()).put("save", save));
        } catch (JSONException e) {
            throw new IllegalArgumentException(e);
        }
    }

    public void tick(double t) {
        double dt = Double.isNaN(lastT) ? 0 : t - lastT;
        lastT = t;
        if (dt > 0) loopMs += 0.05 * (1000 * dt - loopMs);

        double ticks = io.positionTicks();
        double hubTps = io.velocityTps();
        double volts = io.volts();
        double amps = io.amps();
        double posTps = position.update(t, ticks);
        double rpm = config.tpsToRpm(config.source == FlywheelConfig.Source.HUB ? hubTps : posTps);

        for (JSONObject cmd; (cmd = commands.poll()) != null; ) {
            try {
                handle(cmd, t);
            } catch (JSONException | IllegalArgumentException e) {
                message = "rejected: " + e.getMessage();
            }
        }

        double limit = mode == Mode.RUN ? RUN_TIMEOUT : SPIN_TIMEOUT;
        if ((mode == Mode.SPIN || mode == Mode.RUN) && needsBeat && t - lastBeat > limit) {
            stop("stopped: the computer is not connected");
            // the computer cannot remove its test gains now.
            if (config != saved) apply(saved);
        }

        double target = 0;
        double power = 0;
        boolean closed = false;
        Segment s = null;
        if (mode == Mode.RUN) {
            s = advance(t, rpm);
            if (s != null) {
                double v = s.value(t - segStart);
                if (s.kind == Segment.Kind.VELOCITY) {
                    target = v;
                    closed = true;
                } else if (s.kind == Segment.Kind.POWER) {
                    power = v;
                }
            }
        } else if (mode == Mode.SPIN) {
            target = command;
            closed = target > 0;
        }

        if (closed) {
            controller.setTargetVelocity(target);
            target = controller.getTargetVelocity();
            double u = controller.update(t, rpm, volts);
            if (config.controller == FlywheelConfig.Controller.HUB) {
                hub.run(config, target, controller.voltageScale(volts));
                power = Double.NaN;
            } else {
                power = u;
                hub.release();
                io.setPower(power);
            }
        } else {
            controller.setTargetVelocity(0);
            controller.update(t, rpm, volts);
            hub.release();
            io.setPower(power);
        }

        if (mode == Mode.RUN && s != null) {
            boolean ok = log.add(t - runStart, index, target, closed ? controller.getReference() : 0, hubTps, ticks,
                    controller.getVelocity(), power, volts, amps, marks);
            if (!ok) finish("truncated", "stopped: the log is full");
        }
        if (mode == Mode.RUN || mode == Mode.SPIN) {
            String problem = danger(dt, rpm, power, volts, target);
            if (problem != null) {
                io.setPower(0);
                if (mode == Mode.RUN) finish("fault: " + problem, problem);
                mode = Mode.FAULT;
                message = "fault: " + problem;
            }
        }
        if (t - lastLive >= LIVE_PERIOD) {
            lastLive = t;
            synchronized (live) {
                double[] r = live[(int) (liveCount++ % LIVE)];
                r[0] = t;
                r[1] = target;
                r[2] = rpm;
                r[3] = power;
                r[4] = volts;
            }
        }
    }

    private void handle(JSONObject cmd, double t) throws JSONException {
        String name = cmd.getString("cmd");
        switch (name) {
            case "stop":
                stopId++;
                stop("stopped");
                break;
            case "beat":
                lastBeat = t;
                break;
            case "mark":
                marks++;
                break;
            case "next":
                if (mode == Mode.RUN) nextSegment(t);
                break;
            case "config":
                if (mode == Mode.RUN) throw new IllegalArgumentException("a run is active");
                FlywheelConfig next = FlywheelConfig.fromJson(cmd.getJSONObject("config"));
                if (mode == Mode.SPIN && !next.sameDrive(config)) stop("stopped");
                apply(next);
                if (cmd.optBoolean("save", true)) saved = next;
                message = "config applied: " + config.name;
                break;
            case "spin":
                if (mode == Mode.RUN) throw new IllegalArgumentException("a run is active");
                double rpm = cmd.getDouble("rpm");
                if (rpm > 0 && needsRestart()) throw new IllegalArgumentException(RESTART);
                if (!(rpm >= 0 && rpm <= config.maxRpm)) throw new IllegalArgumentException("speed is out of limits");
                if (rpm > 0 && !config.hasGains()) throw new IllegalArgumentException(NO_GAINS);
                command = rpm;
                needsBeat = cmd.optBoolean("beat", true);
                lastBeat = t;
                clearFaults();
                mode = rpm > 0 ? Mode.SPIN : Mode.IDLE;
                message = rpm > 0 ? "spin " + Math.round(rpm) : "ready";
                break;
            case "start":
                if (mode == Mode.RUN || saving) throw new IllegalArgumentException("the last run is not complete");
                if (needsRestart()) throw new IllegalArgumentException(RESTART);
                List<Segment> segments = Segment.parse(cmd, config);
                for (Segment s : segments) if (s.kind == Segment.Kind.VELOCITY && !config.hasGains()) throw new IllegalArgumentException(NO_GAINS);
                plan = segments;
                String kind = cmd.optString("plan", "custom");
                if (!kind.matches("[a-z]{1,20}")) throw new IllegalArgumentException("plan name is not valid");
                // the hub clock can go back, so an old log can have this name.
                long stamp = System.currentTimeMillis() / 1000;
                while (new File(dir, stamp + "-" + kind + ".csv").exists()) stamp++;
                runName = stamp + "-" + kind + ".csv";
                log.begin(runName, kind, config, plan, io.simulated());
                index = 0;
                needsBeat = cmd.optBoolean("beat", true);
                lastBeat = t;
                showSegment();
                marks = 0;
                runStart = t;
                segStart = t;
                resetSettle(t);
                clearFaults();
                controller.reset();
                mode = Mode.RUN;
                message = "run " + kind;
                break;
            default:
                throw new IllegalArgumentException("command " + name + " is not known");
        }
    }

    private Segment advance(double t, double rpm) {
        Segment s = plan.get(index);
        double elapsed = t - segStart;
        boolean done = elapsed >= s.seconds
                || (s.above > 0 && rpm >= s.above)
                || (s.below > 0 && rpm <= s.below)
                || (s.settle && settled(t, rpm));
        if (done) nextSegment(t);
        if (mode != Mode.RUN) return null;
        return plan.get(index);
    }

    private void nextSegment(double t) {
        index++;
        segStart = t;
        resetSettle(t);
        if (index >= plan.size()) finish("ok", "run complete");
        else showSegment();
    }

    private void showSegment() { segmentLabel = plan.get(index).label + " " + (index + 1) + "/" + plan.size(); }

    private void resetSettle(double t) {
        settleT = t;
        settleSum = 0;
        settleN = 0;
        settlePrev = Double.NaN;
        settledAt = Double.NaN;
    }

    // steady = two 0.4 s means agree. then the segment continues for 1 s.
    private boolean settled(double t, double rpm) {
        if (!Double.isNaN(settledAt)) return t - settledAt > 1.0;
        settleSum += rpm;
        settleN++;
        if (t - settleT < 0.4) return false;
        double mean = settleSum / settleN;
        if (Math.abs(mean - settlePrev) < 0.003 * config.maxRpm) settledAt = t;
        settlePrev = mean;
        settleSum = 0;
        settleN = 0;
        settleT = t;
        return false;
    }

    private String danger(double dt, double rpm, double power, double volts, double target) {
        double top = config.maxRpm;
        if (Double.isNaN(rpm) || Double.isInfinite(rpm)) return "the encoder value is not valid. Examine the encoder cable of each motor";
        if (Math.abs(rpm) > 1.15 * top) return "overspeed";
        lowTime = volts > 1 && volts < config.minVolts ? lowTime + dt : 0;
        if (lowTime > 0.25) return "low battery";
        boolean pushing = power > 0.2 || (Double.isNaN(power) && target > 0.1 * top);
        stallTime = pushing && Math.abs(rpm) < 0.01 * top ? stallTime + dt : 0;
        if (stallTime > 1.0 || (target > 0 && controller.hasEncoderFault()))
            return "the encoder does not move" + (config.motors.length > 1 ? ". If the motors push against each other, change the direction of one motor" : "");
        wrongTime = pushing && rpm < -0.03 * top ? wrongTime + dt : 0;
        if (wrongTime > 0.2) return "wrong direction. Change reversed or encoderReversed";
        return null;
    }

    private void clearFaults() {
        stallTime = 0;
        wrongTime = 0;
        lowTime = 0;
    }

    private void stop(String text) {
        io.setPower(0);
        command = 0;
        hub.release();
        if (mode == Mode.RUN) finish("stopped", text);
        mode = Mode.IDLE;
        message = text;
    }

    private void finish(String status, String text) {
        io.setPower(0);
        mode = Mode.IDLE;
        message = text;
        segmentLabel = "";
        saving = true;
        String name = runName;
        writer.execute(() -> {
            try {
                log.write(dir, name, status);
                lastRun = name;
            } catch (Exception e) {
                message = "cannot save the run: " + e.getMessage();
            } finally {
                saving = false;
            }
        });
    }

    // call this when the OpMode stops.
    public void close() {
        io.setPower(0);
        if (mode == Mode.RUN) finish("stopped", "OpMode stopped");
        mode = Mode.IDLE;
        writer.shutdown();
    }

    public FlywheelConfig getConfig() { return config; }

    // the OpMode opens the motors one time only.
    public boolean needsRestart() { return !hardware.equals(config.hardware()); }

    public Mode getMode() { return mode; }

    public String getMessage() { return message; }

    public boolean isSaving() { return saving; }

    public String getLastRun() { return lastRun; }

    public double getLoopMs() { return loopMs; }

    public JSONObject state(long since) throws JSONException {
        JSONArray rows = new JSONArray();
        long next;
        synchronized (live) {
            next = liveCount;
            for (long i = Math.max(Math.max(0, since), next - LIVE); i < next; i++) {
                JSONArray r = new JSONArray();
                for (double v : live[(int) (i % LIVE)])
                    r.put(Double.isNaN(v) ? JSONObject.NULL : (Object) (Math.round(v * 1000) / 1000.0));
                rows.put(r);
            }
        }
        return new JSONObject().put("online", true).put("mode", mode.name().toLowerCase(Locale.ROOT)).put("message", message)
                .put("segment", segmentLabel).put("run", runName).put("lastRun", lastRun).put("simulated", io.simulated()).put("saving", saving).put("stopId", stopId)
                .put("loopMs", Math.round(loopMs * 100) / 100.0).put("next", next).put("rows", rows);
    }
}
