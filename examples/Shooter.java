package org.firstinspires.ftc.teamcode;

import com.qualcomm.robotcore.hardware.HardwareMap;

import mosso.flywheel.ftc.Flywheel;

public class Shooter {
    private final Flywheel flywheel;

    public Shooter(HardwareMap map) {
        // for gains in code: new Flywheel(map, TunedFlywheel.config())
        flywheel = Flywheel.load(map);
    }

    public void spin(double rpm) { flywheel.setTargetRpm(rpm); }

    public void stop() { flywheel.stop(); }

    // call this one time in each loop.
    public boolean ready() { return flywheel.atSpeed(40, 0.1); }

    public double rpm() { return flywheel.getRpm(); }

    // call this one time in each loop.
    public void update() { flywheel.update(); }
}
