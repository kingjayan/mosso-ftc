# user guide

## safety

- Remove all balls before each test, unless the test asks for balls.
- Keep hands, hair and clothing away from the flywheel.
- Hold the Driver Station. Press STOP if you see a problem.
- Auto tune starts the motor again after it calculates. It counts down 5 s on the page.
- The motor stops if the computer stops: after 2 s in a spin, after 5 s in a test plan. A plan that you start on the gamepad does not use the computer and does not have this stop.
- All devices on the robot Wi-Fi can use the tuner page while the tuner OpMode is active.

## robot setup

1. Add the motor to the robot configuration.
2. Start the **mosso tuner** OpMode.
3. In **tune**, open **robot setup** or **change setup**. Set the motor, ratio, maximum speed and motor names. Send them, then stop and start the OpMode. The tuner does not start the motor before that.

| case | what to do |
|---|---|
| Two motors on one shaft | Add both motors. Set **reverse** for each motor. |
| External encoder | `mosso new --encoder <port name> --encoder-ticks <ticks>`, then `mosso robot push flywheel.json`. |
| Motor that is not in `mosso motors` | `mosso new --motor <your name> --free-rpm <RPM> --encoder-ticks <ticks>`, then `mosso robot push flywheel.json`. |
| Phone as Robot Controller | Its address is `192.168.49.1`. A Control Hub has `192.168.43.1`. Use `mosso serve --robot 192.168.49.1:8080`, or set the environment variable `MOSSO_ROBOT` to the address. |
| Two separate flywheels | The robot keeps one config. Tune one flywheel and export it with `mosso export <id> --java -o LeftFlywheel.java`. Then change the setup, tune the other one and export it with a different file name. |

Keep `brake` false. The model uses the free coast of the flywheel.

A new motor or ratio clears the gains. A new motor name does not.

## auto tune

Auto tune tests gains in memory. It changes the match config on the robot only after it is complete. If it stops early, the match config does not change. You can open the last validated result in **library** and send it.

The robot keeps one older match config. To bring it back, press **use the previous config** in **drive**, or run `mosso robot undo`. Do it again to return.

While auto tune is active, you cannot send a setup or gains to the robot.

In the shooting test, feed single balls, 1 s apart or more. Press RIGHT on the gamepad for the next speed.

After the test, select the problems that you saw. Each problem increases its weights in the next optimization. A low rating makes the problems count more. A rating without a problem only goes into the report.

| gamepad 1 | function |
|---|---|
| Hold Y | Characterize: open-loop test for the model |
| Hold X | Validate: speed steps with the current gains |
| A | Mark a shot |
| RIGHT | Next speed |
| B | Stop |

If you press B, auto tune also stops.

## page

| part | use |
|---|---|
| tune | Auto tune and the robot setup |
| drive | Turn the knob to set a speed, run one test, or change gains by hand |
| library | Results and recordings. Compare results, or tune from recordings |
| look and feel | Theme, motion, vibration and click sounds. Each browser keeps its own settings |
| bottom bar | Speed, battery and **stop**, on all pages |

A button that starts the motor works only if you hold it. **Esc** stops the motor. The arrow keys turn the knob in steps of 50 RPM, or 5 RPM with Shift.

The wheel in the logo turns when the flywheel turns.

## results

A tune can use only recordings from one robot setup. It does not accept simulated and real recordings together.

The tool saves data in the folder `runs`, in the folder where you start it. Use `--runs <folder>` for a different place. The first run after installation is about 15 s slower.

A report shows one of these:

- **not tested:** simulation only.
- **simulated robot:** a test with the desktop simulator.
- **tested on robot:** a test on your robot. Only this shows real performance.

The simulation score includes shots and difficult conditions. The robot score includes only speed steps. Do not compare one with the other.

"After limit" is the time after the motor at full power could be at the target. If this time is small, better gains cannot help. Change the motor, ratio or flywheel.

Tune again after a change to the flywheel, belt, bearings, motor or ball compression.

The button **send to robot** and the command `mosso robot push <id>` send the gains only. The motor names and directions on the robot stay. If the motor or ratio is different, the tool does not send the result. A JSON file replaces the complete config.

## use in robot code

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

Call `update()` one time in each loop. Do not write to the flywheel motors in other code. Use bulk reads and keep the loop below 20 ms. In `MANUAL` mode, call `clearBulkCache()` in each loop.

| function | use |
|---|---|
| `setTargetRpm(rpm)` | Flywheel speed. 0 removes power. |
| `update()` | Reads the encoder and sets the motor. |
| `atSpeed(tolerance, seconds)` | True after the speed is in the tolerance for this time. Use it before you feed a ball. Call it one time in each loop. |
| `atSpeed(tolerance)` | The same, without the time. It is also true when the speed only goes through the target. |
| `getRpm()` | Measured speed |
| `hasEncoderFault()` | True if there is no motion for 1 s, if the speed goes to zero faster than a coast, or if the encoder gives no value or only old values. It clears when the flywheel turns again. |
| `stop()` | Removes power immediately. |

| framework | where to call `update()` |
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

## controller

```
error    = reference - velocity
ff       = kS + kV * reference + kA * reference_acceleration
power    = (12 / volts)^exponent * (ff + kP * error + integral + kD * (reference_acceleration - acceleration))
integral = integral + kI * error * dt
```

| value | unit | note |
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

| feedforward mode | equation |
|---|---|
| `regression` | `kS + kV * reference` |
| `lut` | table |
| `regression_lut` | `kS + kV * reference + table correction` |

**hub PIDF:** The hub calculates in ticks/s, and 32767 is full power. Its F is not kV: `F = 32767 * power / ticks_per_second`. In hub mode the custom gains control only the encoder fault behavior. With two or more motors, each motor must have its encoder cable, because the hub controls each motor alone. If one speed is missing, the fault behavior starts. The hub uses only the motor encoder and cannot limit power, so the config check rejects `encoder`, `encoderReversed` and `maxPower` below 1. REV does not publish the hub cycle time. The optimizer tries 20 ms and 50 ms.

**faults:** With an encoder fault, the controller uses only feedforward. It uses the encoder again after 0.2 s of motion. Above 120 % of `maxRpm`, power is 0. The tuner stops the motor for each of these faults, for a low battery and for a wrong direction.

## commands

| command | function |
|---|---|
| `mosso serve` | Web page |
| `mosso auto` | Auto tune in the terminal |
| `mosso check run.csv` | Finds problems in a log |
| `mosso tune run.csv --speeds 2500,3200` | Finds gains |
| `mosso tune run.csv --params pd` | Changes only kP and kD |
| `mosso tune run.csv --weights recovery=5` | Changes the objective |
| `mosso validate <id> run.csv` | Adds a robot test to a result |
| `mosso refine <id> run.csv --tags slow --rating 2` | Tunes again with new data and feedback |
| `mosso compare <id> <id>` | Compares results |
| `mosso robot push <id>` | Sends gains to the robot |
| `mosso robot undo` | Goes back to the previous config on the robot |
| `mosso robot pull` | Copies new logs from the robot |
| `mosso list --json` | Shows the results as JSON. `compare` also has `--json` |
| `mosso delete <id>` | Deletes a result or a recording from the computer |

`mosso <command> --help` shows all options.

## log files

The robot saves logs and `flywheel.json` in `/sdcard/FIRST/flywheel`. A log is CSV with a JSON header:

```
#{"schema":1,"name":"...","plan":"characterize","simulated":false,"config":{...},"segments":[...]}
t,seg,target,ref,hub_tps,ticks,vel,power,volts,amps,mark
...
#end,<rows>,ok
```

| column | content |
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

A plan can be 300 s long. A segment has `label`, `kind` (`power`, `velocity` or `coast`), `from`, `to` and `s`. The tool uses the labels `hold`, `down`, `burst`, `coast`, `step`, `ramp` and `shoot`.

Hub PIDF logs can validate gains, but they cannot fit the model.

## simulated robot

`./gradlew :sim:run` starts the robot code with a simulated flywheel. The motor, the number of motors, the ratio and the encoder come from the robot setup. After a change of the setup, the simulated OpMode restarts.

| value | source |
|---|---|
| goBILDA: 0.144 Nm, 9.2 A, 0.25 A, 5400 RPM without load | goBILDA data. 5400 RPM is their test |
| REV HD Hex: 0.105 Nm, 8.5 A, 0.4 A, 6000 RPM | REV data |
| Hub velocity: 50 ms window, steps of 20 ticks/s | SDK behavior |
| Hub call: 2.8 ms | Estimate. An OpenFTC user measured more than 300 bulk reads/s |
| Same power two times: no hub call | SDK 12.0.0 code |
| Hub PIDF cycle: 50 ms | Estimate |
| Inertia 3.2e-4 kg m², bearing 0.001 Nm, air drag 2.2e-8 | Estimate for one 96 mm flywheel |
| Battery: 13.2 V, 0.09 ohm, 1.2 V lower after 3 Ah | Estimate for a 12 V NiMH battery |
| Braking when the speed is above the power: 60 % | Estimate. REV does not publish it |
| Shot: 12 % loss in 30 ms | Estimate |

The simulator does not have motor heat, belt slip or other motors on the battery. No value comes from a robot with this tool. Use the simulator to try the tool, not to get gains.

## problems

| message or symptom | solution |
|---|---|
| the encoder does not move | Examine the encoder cable and the motor name. |
| wrong direction | Change `reversed` or `encoderReversed`. |
| low battery | Charge the battery. The limit is `minVolts`. |
| ... is not known | A name in the config is wrong. Capital letters are important. |
| the robot setup changed | Stop the OpMode and start it again. |
| the encoder value is not valid | Examine the encoder cable of each motor. |
| `mosso` is not found | Use `python -m mosso`, or `py -m mosso` on Windows. |
| different versions | Copy the robot code and install the Python package from the same version. |
| cannot connect | Connect to the robot Wi-Fi and start the tuner OpMode. |
| the model misses the holdout data | Examine the belt, the hub and the bearings. |
| The tool does not find the shots | It finds speed losses of 6 to 20 % in simulation. Very small losses are not visible. |
