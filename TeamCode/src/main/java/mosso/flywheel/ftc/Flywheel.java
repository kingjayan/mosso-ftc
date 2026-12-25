package mosso.flywheel.ftc;

import android.os.Environment;

import com.qualcomm.robotcore.hardware.HardwareMap;

import java.io.File;
import java.io.IOException;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelController;
import mosso.flywheel.FlywheelIO;
import mosso.flywheel.HubDriver;
import mosso.flywheel.TunerApi;
import mosso.flywheel.VelocityEstimator;

// Use this in a subsystem. Call update() one time in each loop.
public class Flywheel {
    private final FlywheelIO io;
    private final HubDriver hub;
    private final FlywheelConfig config;
    private final FlywheelController controller;
    private final VelocityEstimator position;
    private double rpm;
    private double seenAt = Double.NEGATIVE_INFINITY;
    private double seenTicks = Double.NaN;
    private boolean frozen;

    public Flywheel(HardwareMap map, FlywheelConfig config) {
        this(new SdkFlywheelIO(map, config.check().requireTuned(), 0.1, false), config);
    }

    public Flywheel(FlywheelIO io, FlywheelConfig config) {
        this.io = io;
        hub = new HubDriver(io);
        this.config = config.check().requireTuned();
        controller = new FlywheelController(config);
        position = new VelocityEstimator(config.windowS);
    }

    // Loads the config that the tuner saved on the Control Hub.
    public static Flywheel load(HardwareMap map) {
        if (!new File(directory(), "flywheel.json").isFile())
            throw new IllegalStateException("there is no flywheel config on this robot. Run the tuner, or use the exported Java config");
        try {
            return new Flywheel(map, TunerApi.loadConfig(directory()));
        } catch (IOException e) {
            throw new IllegalStateException("cannot read the flywheel config", e);
        }
    }

    public static File directory() { return new File(Environment.getExternalStorageDirectory(), "FIRST/flywheel"); }

    public void setTargetRpm(double target) { controller.setTargetVelocity(target); }

    public void stop() {
        controller.setTargetVelocity(0);
        hub.release();
        io.setPower(0);
    }

    public void update() {
        double before = System.nanoTime() * 1e-9;
        boolean fromHub = config.source == FlywheelConfig.Source.HUB;
        double read = fromHub ? io.velocityTps() : io.positionTicks();
        double now = 0.5 * (before + System.nanoTime() * 1e-9);
        rpm = config.tpsToRpm(fromHub ? read : position.update(now, read));
        checkFrozen(now);
        double volts = io.volts();
        double power = controller.update(now, frozen ? Double.NaN : rpm, volts);
        if (controller.getTargetVelocity() == 0) {
            hub.release();
            io.setPower(0);
        } else if (config.controller == FlywheelConfig.Controller.HUB && !controller.hasEncoderFault() && !controller.isOverspeed()) {
            hub.run(config, controller.getTargetVelocity(), controller.voltageScale(volts));
        } else {
            hub.release();
            io.setPower(power);
        }
    }

    // Without clearBulkCache(), the hub gives the same old values.
    private void checkFrozen(double now) {
        if (now - seenAt < 0.2) return;
        double ticks = io.positionTicks();
        frozen = ticks == seenTicks && Math.abs(rpm) > 0.05 * config.maxRpm;
        seenTicks = ticks;
        seenAt = now;
    }

    public double getRpm() { return rpm; }

    public double getTargetRpm() { return controller.getTargetVelocity(); }

    public boolean atSpeed(double toleranceRpm) { return controller.atSpeed(toleranceRpm); }

    // True after the speed is in the tolerance for this time. Call it one time in each loop.
    public boolean atSpeed(double toleranceRpm, double seconds) { return controller.atSpeed(toleranceRpm, seconds); }

    public boolean hasEncoderFault() { return controller.hasEncoderFault(); }

    public FlywheelController getController() { return controller; }
}
