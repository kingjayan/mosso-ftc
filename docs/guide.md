# User guide

## Safety

- Remove all balls before each test, unless the test asks for balls.
- Keep hands, hair and clothing away from the flywheel.
- Hold the Driver Station. Press STOP if you see a problem.
- Auto Tune starts the motor again after it calculates. It counts down 5 s on the page.
- The motor stops if the computer stops: after 2 s in a spin, after 5 s in a test plan. A plan that you start on the gamepad does not use the computer and does not have this stop.
- All devices on the robot Wi-Fi can use the tuner page while the tuner OpMode is active.

## Robot setup

1. Add the motor to the robot configuration.
2. Start the **Mosso Tuner** OpMode.
3. In **Tune**, open **Robot setup** or **Change setup**. Set the motor, ratio, maximum speed and motor names. Send them, then stop and start the OpMode. The tuner does not start the motor before that.

| Case | What to do |
|---|---|
| Two motors on one shaft | Add both motors. Set **Reverse** for each motor. |
| External encoder | `mosso new --encoder <port name> --encoder-ticks <ticks>`, then `mosso robot push flywheel.json`. |
| Motor that is not in `mosso motors` | Set `freeRpm` and `ticksPerRev` in the JSON config. |

Keep `brake` false. The model uses the free coast of the flywheel.

A new motor or ratio clears the gains. A new motor name does not.

## Auto Tune

Auto Tune tests gains in memory. It changes the match config on the robot only after it is complete. If it stops early, the match config does not change. You can open the last validated result in **Library** and send it.

While Auto Tune is active, you cannot send a setup or gains to the robot.

In the shooting test, feed single balls, 1 s apart or more. Press RIGHT on the gamepad for the next speed.

After the test, select the problems that you saw. Each problem increases its weights in the next optimization. A low rating makes the problems count more. A rating without a problem only goes into the report.

| Gamepad 1 | Function |
|---|---|
| Hold Y | Characterize: open-loop test for the model |
| Hold X | Validate: speed steps with the current gains |
| A | Mark a shot |
| RIGHT | Next speed |
| B | Stop |

If you press B, Auto Tune also stops.

## Page

| Part | Use |
|---|---|
| Tune | Auto Tune and the robot setup |
| Drive | Turn the knob to set a speed, run one test, or change gains by hand |
| Library | Results and recordings. Compare results, or tune from recordings |
| Look and feel | Theme, motion, vibration and click sounds. Each browser keeps its own settings |
| Bottom bar | Speed, battery and **Stop**, on all pages |

A button that starts the motor works only if you hold it. **Esc** stops the motor.

The wheel in the logo turns when the flywheel turns.

## Results

A tune can use only recordings from one robot setup. It does not accept simulated and real recordings together.

The tool saves data in the folder `runs`, in the folder where you start it. Use `--runs <folder>` for a different place. The first run after installation is about 15 s slower.

A report shows one of these:

- **Not tested:** simulation only.
- **Simulated robot:** a test with the desktop simulator.
- **Tested on robot:** a test on your robot. Only this shows real performance.

The simulation score includes shots and difficult conditions. The robot score includes only speed steps. Do not compare one with the other.

"After limit" is the time after the motor at full power could be at the target. If this time is small, better gains cannot help. Change the motor, ratio or flywheel.

Tune again after a change to the flywheel, belt, bearings, motor or ball compression.

## Use in robot code

```java
Flywheel flywheel = Flywheel.load(hardwareMap);
```

This reads the config on the Control Hub. It stops with an error if there is no config or if the gains are empty. To keep the gains in your code:

```
mosso export <id> --java -o TunedFlywheel.java
```

```java
Flywheel flywheel = new Flywheel(hardwareMap, TunedFlywheel.config());
```

Call `update()` one time in each loop. Do not write to the flywheel motors in other code. Use bulk reads and keep the loop below 20 ms.

| Function | Use |
|---|---|
| `setTargetRpm(rpm)` | Flywheel speed. 0 removes power. |
| `update()` | Reads the encoder and sets the motor. |
| `atSpeed(tolerance)` | True if the speed error is in the tolerance and there is no encoder fault. |
| `getRpm()` | Measured speed |
| `hasEncoderFault()` | True if the speed is not a number, or if there is no motion for 1 s |
| `stop()` | Removes power immediately. |

| Framework | Where to call `update()` |
|---|---|
| OpMode | [ShooterTeleOp.java](../examples/ShooterTeleOp.java) |
| Subsystem | [Shooter.java](../examples/Shooter.java) |
| Pedro Pathing | After `follower.update()` |
| Road Runner | In an action that is parallel to the path |
| NextFTC, SolversLib, FTCLib | In `periodic()` |

CI compiles only the two example files. There is no test with the other frameworks.

`FlywheelController` has no FTC classes. Use it if you have your own motor code:

```java
controller.setTargetVelocity(3000);
motor.setPower(controller.update(rpm, volts));
```

## Controller

```
error    = reference - velocity
ff       = kS + kV * reference + kA * reference_acceleration
power    = (12 / volts)^exponent * (ff + kP * error + integral + kD * (reference_acceleration - acceleration))
integral = integral + kI * error * dt
```

| Value | Unit | Note |
|---|---|---|
| kS | power | Power is -1 to 1. |
| kV | power / RPM | RPM of the flywheel, not of the motor |
| kA | power / (RPM/s) | Off if `maxAccel` is 0 |
| kP | power / RPM | |
| kI | power / (RPM s) | Stops at the power limit |
| kD | power / (RPM/s) | |
| iZone | RPM | The integral clears outside this error. 0 = no limit |
| iMax | power | |
| maxAccel | RPM/s | 0 = no speed profile |
| windowS, velocityTauS, derivativeTauS | s | A larger value gives less noise and more delay. |
| gearRatio | turns / turn | Flywheel turns for each encoder turn |

With `minPower` 0, the flywheel slows down only by friction.

| Feedforward mode | Equation |
|---|---|
| `regression` | `kS + kV * reference` |
| `lut` | table |
| `regression_lut` | `kS + kV * reference + table correction` |

**Hub PIDF.** The hub calculates in ticks/s, and 32767 is full power. Its F is not kV: `F = 32767 * power / ticks_per_second`. In hub mode the custom gains control only the encoder fault behavior. With two or more motors, each motor must have its encoder cable, because the hub controls each motor alone. If one speed is missing, the fault behavior starts. The hub uses only the motor encoder and cannot limit power, so the config check rejects `encoder`, `encoderReversed` and `maxPower` below 1. REV does not publish the hub cycle time. The optimizer tries 20 ms and 50 ms.

**Faults.** With an encoder fault, the controller uses only feedforward. Above 120 % of `maxRpm`, power is 0. The tuner stops the motor for each of these faults, for a low battery and for a wrong direction.

## Commands

| Command | Function |
|---|---|
| `mosso serve` | Web page |
| `mosso auto` | Auto Tune in the terminal |
| `mosso check run.csv` | Finds problems in a log |
| `mosso tune run.csv --speeds 2500,3200` | Finds gains |
| `mosso tune run.csv --params pd` | Changes only kP and kD |
| `mosso tune run.csv --weights recovery=5` | Changes the objective |
| `mosso validate <id> run.csv` | Adds a robot test to a result |
| `mosso refine <id> run.csv --tags slow --rating 2` | Tunes again with new data and feedback |
| `mosso compare <id> <id>` | Compares results |
| `mosso robot push <id>` | Sends gains to the robot |
| `mosso robot pull` | Copies all logs from the robot |

`mosso <command> --help` shows all options.

## Log files

The robot saves logs and `flywheel.json` in `/sdcard/FIRST/flywheel`. A log is CSV with a JSON header:

```
#{"schema":1,"name":"...","plan":"characterize","simulated":false,"config":{...},"segments":[...]}
t,seg,target,ref,hub_tps,ticks,vel,power,volts,amps,mark
...
#end,<rows>,ok
```

| Column | Content |
|---|---|
| t | s. Necessary |
| seg | Index in `segments`. Necessary |
| target, ref, vel | RPM |
| hub_tps | Hub velocity, ticks/s |
| ticks | Encoder position. Necessary |
| power | Motor power. Necessary. Empty in hub PIDF mode |
| volts | Battery. Necessary |
| amps | Motor current |
| mark | Number of shots that the driver marked |

A segment has `label`, `kind` (`power`, `velocity` or `coast`), `from`, `to` and `s`. The tool uses the labels `hold`, `down`, `burst`, `coast`, `step`, `ramp` and `shoot`.

Hub PIDF logs can validate gains, but they cannot fit the model.

## Problems

| Message or symptom | Solution |
|---|---|
| the encoder does not move | Examine the encoder cable and the motor name. |
| wrong direction | Change `reversed` or `encoderReversed`. |
| low battery | Charge the battery. The limit is `minVolts`. |
| ... is not known | A name in the config is wrong. Capital letters are important. |
| the robot setup changed | Stop the OpMode and start it again. |
| the encoder value is not valid | Examine the encoder cable of each motor. |
| cannot connect | Connect to the robot Wi-Fi and start the tuner OpMode. |
| the model misses the holdout data | Examine the belt, the hub and the bearings. |
| The tool does not find the shots | It finds speed losses of 6 to 20 % in simulation. Very small losses are not visible. |
