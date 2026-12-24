package org.firstinspires.ftc.teamcode;

import com.qualcomm.hardware.lynx.LynxModule;
import com.qualcomm.robotcore.eventloop.opmode.OpMode;
import com.qualcomm.robotcore.eventloop.opmode.TeleOp;

import java.util.List;

@TeleOp(name = "Shooter Example", group = "examples")
public class ShooterTeleOp extends OpMode {
    private Shooter shooter;
    private List<LynxModule> hubs;

    @Override
    public void init() {
        shooter = new Shooter(hardwareMap);
        hubs = hardwareMap.getAll(LynxModule.class);
        for (LynxModule hub : hubs) hub.setBulkCachingMode(LynxModule.BulkCachingMode.MANUAL);
    }

    @Override
    public void loop() {
        for (LynxModule hub : hubs) hub.clearBulkCache();
        if (gamepad1.a) shooter.spin(3000);
        if (gamepad1.b) shooter.stop();
        shooter.update();
        telemetry.addData("RPM", "%.0f", shooter.rpm());
        telemetry.addData("Ready", shooter.ready());
    }

    @Override
    public void stop() { shooter.stop(); }
}
