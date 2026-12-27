# reference

To install and tune, see the [usage guide](usage.md).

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
| `setTargetRpm(rpm)` | Flywheel speed. 0 removes power. A speed above `maxRpm` becomes `maxRpm`. |
| `getTargetRpm()` | The speed that the controller uses, after the limit |
| `update()` | Reads the encoder and sets the motor. |
| `atSpeed(tolerance, seconds)` | True after the speed is in the tolerance for this time. Use it before you feed a ball. Call it one time in each loop. If there is no call for 0.25 s, the time starts again. |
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

## auto tune

Auto tune tests gains in memory. It changes the match config on the robot only after it is complete. If the computer stops, the robot goes back to the match config.

The robot keeps one older match config. To bring it back, press **use the previous config** in **drive**, or run `mosso robot undo`.

While auto tune is active, you cannot send a setup or gains to the robot.

## results

A tune can use only recordings from one robot setup. It does not accept simulated and real recordings together.

The tool saves data in the folder `runs`, in the folder where you start it. Add `--runs <folder>` to a command for a different place. The first run after installation is about 15 s slower.

The simulation score includes shots and difficult conditions. The robot score includes only speed steps. Do not compare one with the other.

"After limit" is the time after the motor at full power could be at the target. If this time is small, better gains cannot help. Change the motor, ratio or flywheel.

The button **send to robot** and the command `mosso robot push <id>` send the gains only. The motor names, directions, limits and top speed on the robot stay. If the motor, the ratio or the number of motors is different, the tool does not send the result. It also does not send a result from the simulated robot to a real robot. A JSON file replaces the complete config.

## controller

```
error    = reference - velocity
ff       = kS + kV * reference + kA * reference_acceleration
power    = (nominal / volts)^exponent * (ff + kP * error + integral + kD * (reference_acceleration - acceleration))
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
| nominal | V | Battery voltage for the feedforward values. Default: 12 |
| windowS, velocityTauS, derivativeTauS | s | A larger value gives less noise and more delay. |
| gearRatio | turns / turn | Flywheel turns for each encoder turn |
| motorRatio | turns / turn | Flywheel turns for each motor turn |
| freeRpm | RPM | Flywheel speed at 12 V without load |
| maxRpm | RPM | Speed limit of the flywheel. Voltage does not change it |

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

`mosso --help` shows all commands, and `mosso <command> --help` shows all options.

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

A plan can be 300 s long and a segment 120 s. A segment has `label`, `kind` (`power`, `velocity` or `coast`), `from`, `to` and `s`. The tool uses the labels `hold`, `down`, `burst`, `coast`, `step`, `ramp` and `shoot`.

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

The simulator does not have motor heat, belt slip or other motors on the battery. It does not use the motor directions, so two motors that push against each other also work there. No value comes from a robot with this tool. Use the simulator to try the tool, not to get gains.
