package mosso.flywheel.ftc;

import android.os.Environment;

import com.qualcomm.robotcore.hardware.HardwareMap;

import java.io.File;
import java.io.IOException;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.FlywheelController;
import mosso.flywheel.FlywheelIO;
import mosso.flywheel.TunerApi;
import mosso.flywheel.VelocityEstimator;

// Use this in a subsystem. Call update() one time in each loop.
public class Flywheel {
    private final FlywheelIO io;
    private final FlywheelConfig config;
    private final FlywheelController controller;
    private final VelocityEstimator position;
    private double sentTps = Double.NaN;
    private double sentF;
    private double rpm;

    public Flywheel(HardwareMap map, FlywheelConfig config) {
        this(new SdkFlywheelIO(map, config.check(), 0.1, false), config);
    }

    public Flywheel(FlywheelIO io, FlywheelConfig config) {
        this.io = io;
        this.config = config.check();
        controller = new FlywheelController(config);
        position = new VelocityEstimator(config.windowS);
        io.setHubGains(config.hubP, config.hubI, config.hubD, config.hubF);
        sentF = config.hubF;
    }

    // Loads the config that the tuner saved on the Control Hub.
    public static Flywheel load(HardwareMap map) {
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
        sentTps = Double.NaN;
        io.setPower(0);
    }

    public void update() {
        double now = System.nanoTime() * 1e-9;
        boolean hub = config.source == FlywheelConfig.Source.HUB;
        rpm = config.tpsToRpm(hub ? io.velocityTps() : position.update(now, io.positionTicks()));
        double volts = io.volts();
        double power = controller.update(now, rpm, volts);
        if (controller.getTargetVelocity() == 0) {
            sentTps = Double.NaN;
            io.setPower(0);
        } else if (config.controller == FlywheelConfig.Controller.HUB) {
            updateHub(volts);
        } else {
            io.setPower(power);
        }
    }

    // Each write uses a hub transaction, so send only changes.
    private void updateHub(double volts) {
        double f = config.hubF * controller.voltageScale(volts);
        if (Math.abs(f - sentF) > 0.01 * config.hubF) {
            io.setHubGains(config.hubP, config.hubI, config.hubD, f);
            sentF = f;
        }
        double tps = config.rpmToTps(controller.getTargetVelocity());
        if (tps != sentTps) io.setHubVelocity(tps);
        sentTps = tps;
    }

    public double getRpm() { return rpm; }

    public double getTargetRpm() { return controller.getTargetVelocity(); }

    public boolean atSpeed(double toleranceRpm) { return controller.atSpeed(toleranceRpm); }

    public FlywheelController getController() { return controller; }
}
