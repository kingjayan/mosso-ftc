package mosso.flywheel.ftc;

import com.qualcomm.hardware.lynx.LynxModule;
import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;
import com.qualcomm.robotcore.util.Device;
import com.qualcomm.robotcore.util.ElapsedTime;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.TunerApi;
import mosso.flywheel.TunerSession;

@TeleOp(name = "mosso tuner", group = "tuning")
public class FlywheelTuner extends LinearOpMode {
    @Override
    public void runOpMode() throws InterruptedException {
        // Wi-Fi Direct phones have a different address.
        String page = "http://192.168." + (Device.isRevControlHub() ? 43 : 49) + ".1:8080";
        FlywheelConfig config;
        SdkFlywheelIO io;
        try {
            config = TunerApi.loadConfig(Flywheel.directory());
            io = new SdkFlywheelIO(hardwareMap, config, 0, true);
        } catch (Exception e) {
            TunerApi.setupError(String.valueOf(e.getMessage()));
            telemetry.addData("Setup error", e.getMessage());
            telemetry.addLine("On the computer, run: mosso serve --robot " + page);
            telemetry.addLine("On its web page, open robot setup and correct the motor names.");
            telemetry.addLine("Then stop this OpMode and start it again.");
            telemetry.update();
            waitForStart();
            return;
        }
        List<LynxModule> hubs = hardwareMap.getAll(LynxModule.class);
        for (LynxModule hub : hubs) hub.setBulkCachingMode(LynxModule.BulkCachingMode.MANUAL);
        telemetry.setMsTransmissionInterval(250);
        telemetry.addLine("WARNING: the flywheel turns at up to " + Math.round(config.maxRpm) + " RPM.");
        telemetry.addLine("Remove balls. Keep hands and hair away. Then press START.");
        telemetry.addLine("Web page: " + page + "/flywheel");
        telemetry.update();
        waitForStart();
        if (isStopRequested()) return;

        TunerSession session = new TunerSession(io, config, Flywheel.directory());
        TunerApi.attach(session);
        boolean a = false, right = false, sent = false;
        ElapsedTime held = new ElapsedTime();
        try {
            while (opModeIsActive()) {
                // the hub samples in the middle of the read.
                double before = System.nanoTime() * 1e-9;
                for (LynxModule hub : hubs) hub.getBulkData();
                session.tick(0.5 * (before + System.nanoTime() * 1e-9));

                if (gamepad1.b) session.post(command("stop"));
                // a test needs a hold, so one wrong press cannot start the motor.
                if (gamepad1.y == gamepad1.x) {
                    held.reset();
                    sent = false;
                } else if (!sent && held.seconds() > 0.7) {
                    sent = true;
                    session.post(command("start").put("beat", false).put("plan", gamepad1.y ? "characterize" : "validate"));
                }
                if (gamepad1.a && !a) session.post(command("mark"));
                if (gamepad1.dpad_right && !right) session.post(command("next"));
                a = gamepad1.a;
                right = gamepad1.dpad_right;

                telemetry.addData("State", session.getMode() + "  " + session.getMessage());
                telemetry.addData("Loop ms", "%.1f", session.getLoopMs());
                telemetry.addData("Last run", session.getLastRun());
                telemetry.addLine("Hold Y: characterize   Hold X: validate   B: STOP");
                telemetry.addLine("A: mark a shot   RIGHT: next speed");
                telemetry.update();
            }
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        } finally {
            TunerApi.attach(null);
            session.close();
        }
    }

    private static JSONObject command(String name) throws JSONException { return new JSONObject().put("cmd", name); }
}
