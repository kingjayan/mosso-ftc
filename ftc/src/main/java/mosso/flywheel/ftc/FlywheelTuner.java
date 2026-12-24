package mosso.flywheel.ftc;

import com.qualcomm.hardware.lynx.LynxModule;
import com.qualcomm.robotcore.eventloop.opmode.LinearOpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;

import mosso.flywheel.FlywheelConfig;
import mosso.flywheel.TunerApi;
import mosso.flywheel.TunerSession;

@TeleOp(name = "Flywheel Tuner", group = "tuning")
public class FlywheelTuner extends LinearOpMode {
    @Override
    public void runOpMode() throws InterruptedException {
        FlywheelConfig config;
        SdkFlywheelIO io;
        try {
            config = TunerApi.loadConfig(Flywheel.directory());
            io = new SdkFlywheelIO(hardwareMap, config, 0, true);
        } catch (Exception e) {
            telemetry.addData("Setup error", e.getMessage());
            telemetry.addLine("Correct the hardware names at http://192.168.43.1:8080/flywheel");
            telemetry.update();
            waitForStart();
            return;
        }
        List<LynxModule> hubs = hardwareMap.getAll(LynxModule.class);
        for (LynxModule hub : hubs) hub.setBulkCachingMode(LynxModule.BulkCachingMode.MANUAL);
        telemetry.setMsTransmissionInterval(250);
        telemetry.addLine("WARNING: the flywheel turns at up to " + Math.round(config.maxRpm) + " RPM.");
        telemetry.addLine("Remove balls. Keep hands and hair away. Then press START.");
        telemetry.addLine("Web page: http://192.168.43.1:8080/flywheel");
        telemetry.update();
        waitForStart();
        if (isStopRequested()) return;

        TunerSession session = new TunerSession(io, config, Flywheel.directory());
        TunerApi.attach(session);
        boolean y = false, a = false, x = false, right = false;
        try {
            while (opModeIsActive()) {
                for (LynxModule hub : hubs) hub.clearBulkCache();
                session.tick(System.nanoTime() * 1e-9);

                if (gamepad1.b) session.post(command("stop"));
                if (gamepad1.y && !y) session.post(command("start").put("beat", false).put("plan", "characterize"));
                if (gamepad1.x && !x) session.post(command("start").put("beat", false).put("plan", "validate"));
                if (gamepad1.a && !a) session.post(command("mark"));
                if (gamepad1.dpad_right && !right) session.post(command("next"));
                y = gamepad1.y;
                x = gamepad1.x;
                a = gamepad1.a;
                right = gamepad1.dpad_right;

                telemetry.addData("State", session.getMode() + "  " + session.getMessage());
                telemetry.addData("Loop ms", "%.1f", session.getLoopMs());
                telemetry.addData("Last run", session.getLastRun());
                telemetry.addLine("Y characterize   X validate   B STOP");
                telemetry.addLine("A mark a shot   RIGHT next speed");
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
