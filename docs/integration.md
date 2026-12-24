# Integration

Call `update()` one time in each loop. Do not write to the flywheel motors in other code.

- **OpMode:** see [ShooterTeleOp.java](../examples/ShooterTeleOp.java).
- **Subsystem:** see [Shooter.java](../examples/Shooter.java).
- **Pedro Pathing:** call `shooter.update()` next to `follower.update()`.
- **Road Runner:** use an action in parallel with the path. It calls `shooter.update()` and returns `true` while the shooter is on.
- **NextFTC, SolversLib, FTCLib:** call `shooter.update()` in `periodic()`.

The library does not use these frameworks. CI compiles only the two example files, against the FTC SDK.

## Gains in code

```
flywheel export <id> --java -o TunedFlywheel.java
```

```java
new Flywheel(hardwareMap, TunedFlywheel.config());
```

`Flywheel.load(hardwareMap)` reads the config on the Control Hub. A new Control Hub does not have that file.

## Only the controller

`FlywheelController` has no FTC classes. Give it your own velocity and voltage:

```java
FlywheelController controller = new FlywheelController(config);
controller.setTargetVelocity(3000);
motor.setPower(controller.update(rpm, volts));
```

## Hardware

- Two motors on one shaft: put both names in `motors`. Set `reversed` for each motor.
- External encoder: put its port name in `encoder`. Set `ticksPerRev` and `gearRatio` for that encoder. The hub PIDF cannot use it.
- Other motors: `flywheel motors` shows the catalog. For a motor that is not there, change `freeRpm` and `ticksPerRev` in the JSON config.
- Use bulk reads and keep the loop below 20 ms.
