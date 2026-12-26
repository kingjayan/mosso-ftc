# usage guide

All pictures are from the simulated robot. Your values are different.

1. [Safety](#safety)
2. [Install](#install)
3. [Connect](#connect)
4. [Set up the motor](#set-up-the-motor)
5. [Tune](#tune)
6. [Read the result](#read-the-result)
7. [Use it in a match](#use-it-in-a-match)
8. [Drive page](#drive-page)
9. [Library page](#library-page)
10. [Robot page](#robot-page)
11. [Try it without a robot](#try-it-without-a-robot)
12. [Problems](#problems)

## safety

- Remove all balls before each test, unless the test asks for balls.
- Keep hands, hair and clothing away from the flywheel.
- Hold the Driver Station. Press STOP if you see a problem.
- Auto tune starts the motor again after it calculates. It counts down 5 s on the page.
- The motor stops if the computer stops: after 2 s in a spin, after 5 s in a test plan. A plan that you start on the gamepad does not use the computer and does not have this stop.
- All devices on the robot Wi-Fi can use the tuner page while the tuner OpMode is active.

## install

You install two things: one on the robot and one on the computer. Do this before you connect to the robot Wi-Fi, because it needs the internet.

### on the robot

Use this if you do not have a robot project yet.

1. Download the [robot project](../../../releases/latest/download/mosso-robot.zip) and unzip it. It is FtcRobotController from FIRST with mosso in it. The SDK is the newest on the day of the release. If FIRST has a newer SDK, download the [weekly project](../../../archive/refs/heads/robot-controller.zip).
2. Open the folder in Android Studio.
3. Connect to the robot and press the green Run button to install TeamCode.
4. On the Driver Station, add your flywheel motor to the robot configuration. Write down its name.

### add mosso to your own project

Download the same [robot project](../../../releases/latest/download/mosso-robot.zip) and unzip it. Copy these two folders into the same places in your project:

- `TeamCode/src/main/java/mosso`
- `TeamCode/src/main/resources/mosso`

If `resources` does not exist, make it.

You can also use JAR files. Download them from the [latest release](../../../releases/latest). Put `mosso-core-*.jar` and `mosso-ftc-*.jar` in `TeamCode/libs`, without the `sources` files. Add `implementation fileTree(dir: 'libs', include: ['*.jar'])` to the TeamCode dependencies.

### on the computer

1. Install [Python](https://www.python.org/downloads/) 3.10 or later.
2. Open a terminal and run `pip install mosso`. On Windows you can use `py -m pip install mosso`.
3. Run `mosso --version`. If you see a number, the installation is complete.

If `mosso` is not found, use `python -m mosso` in its place. On Windows, use `py -m mosso`.

### update

1. On the computer, run `pip install --upgrade mosso`.
2. On the robot, install the new [robot project](../../../releases/latest/download/mosso-robot.zip), or copy the two folders again. Delete the old `mosso` folders first.

If the versions do not work together, the page tells you which part to update, and you cannot start a tune. Each [release](../../../releases) has its version number:

| change | example | robot and computer |
|---|---|---|
| last number | 0.2.0 to 0.2.1 | They work together. |
| middle number, before 1.0 | 0.2.1 to 0.3.0 | Update both. |
| middle number, after 1.0 | 1.2.0 to 1.3.0 | They work together. |
| first number | 1.3.0 to 2.0.0 | Update both. |

## connect

1. Charge the battery.
2. On the Driver Station, select **mosso tuner** in the TeleOp list. Press INIT, then Start.
3. Connect the computer to the robot Wi-Fi.
4. Run `mosso serve`. The page opens at http://127.0.0.1:8787.

If the page shows this picture, do the step that has no check mark:

![The connect page with two steps: join the robot Wi-Fi, start the OpMode](img/connect.png)

## set up the motor

Click **change setup**. If the page cannot find your motor, click **robot setup** on the connect page.

![The robot setup window](img/setup.png)

| field | what to enter |
|---|---|
| motor | Your motor. If it is not in the list, see the table below. |
| flywheel turns for each motor turn | 1 if the flywheel is directly on the motor. 2 if the flywheel turns two times for each motor turn. |
| flywheel speed limit, RPM | The tuner stays below this flywheel speed. It is a safety limit. Keep the value if you are not sure. |
| motor top speed, RPM | The speed of the motor shaft at full power without load. The page enters the value from the data sheet. If you measured it, enter your value. |
| at battery voltage, V | The battery voltage during your measurement. For a data sheet value, use 12. |
| motors on this flywheel | The name of each motor from the robot configuration, and its direction. Each motor needs its own name. Capital letters are important. |

Both speeds are in RPM. If you have ticks per second, calculate `RPM = ticks per second x 60 / encoder ticks for each turn`.

The top speed of a motor is in proportion to the voltage, so the tool converts it to 12 V: 5850 RPM at 13 V is 5400 RPM at 12 V. The tool uses it for the power of the first tests and for the start of the model fit. The final gains come from the measured data.

Click **send to robot**. Then stop the OpMode and start it again.

| case | what to do |
|---|---|
| Two motors on one flywheel | Click **add second motor**. Two motors that face each other usually need opposite directions: one **forward** and one **reverse**. Use the same motor type for both. If you do not know the directions, set up one motor at a time, hold **hold to start**, look at the flywheel, and click **stop**. |
| External encoder | `mosso new --motor <motor> --names <motor names> --ratio <ratio> --encoder <port name> --encoder-ticks <ticks>`, then `mosso robot push flywheel.json`. If the encoder turns with the flywheel and not with the motor, add `--encoder-on-flywheel`. |
| Motor that is not in `mosso motors` | `mosso new --motor <your name> --names <motor names> --ratio <ratio> --free-rpm <RPM> --encoder-ticks <ticks>`, then `mosso robot push flywheel.json`. |
| Phone as Robot Controller | Its address is `192.168.49.1`. A Control Hub has `192.168.43.1`. Use `mosso serve --robot 192.168.49.1`, or set the environment variable `MOSSO_ROBOT` to the address. |
| Two separate flywheels | The robot keeps one config. Tune one flywheel and export it with `mosso export <id> --java -o LeftFlywheel.java`. Then change the setup, tune the other one and export it with a different file name. |

Keep `brake` false. The model uses the free coast of the flywheel.

A new motor or ratio clears the gains. A new motor name does not.

## tune

![The tune page](img/tune.png)

1. In **shooting speeds**, type the speeds that you use in a match and press Enter. Use the speed of the flywheel in RPM. If you do not know them, keep this empty.
2. If you cannot shoot balls now, set **test with balls** to off.
3. Remove all balls. Then hold **hold to start** until the page changes.

The page shows five steps. To stop at any time, press **stop**, Esc, or STOP on the Driver Station.

![The page during a tune: a speed graph and five steps](img/measure.png)

| step | what occurs |
|---|---|
| measure | The flywheel turns at different powers, then coasts. |
| model | The computer calculates how your flywheel moves. The motor is off. |
| search | The computer tries many gains in simulation. The motor is off. It starts again after this step. |
| test | The robot tries the new gains without balls. |
| shots | You feed balls. |

### shoot balls

When the page shows "ready for balls", load balls and hold **hold to start shots**. Feed single balls, 1 s apart or more. Each small drop in the graph is one ball. For the next speed, click **next speed** or press RIGHT on the gamepad.

![The shooting test. Each ball makes a small drop in the speed](img/shots.png)

Then the page asks how it shot. Select the problems that you saw. Click **keep these gains**, or click **tune again with this feedback**.

![The feedback page with a rating and problems](img/feedback.png)

Each problem increases its weights in the next search. A low rating makes the problems count more. A rating without a problem only goes into the report.

### when it is complete

![The page after a tune](img/done.png)

If the page shows a warning, read it before you use the gains.

The gains are now on the robot, in `/sdcard/FIRST/flywheel/flywheel.json`.

If auto tune stops early, the match config does not change. You can open the last validated result in **library** and send it.

## read the result

Click **open the result**.

![A result with its badge, values and buttons](img/result.png)

| value | meaning |
|---|---|
| time to speed | Time until the speed is less than 3 % from the target |
| above target | How far the speed goes above the target |
| speed error | How far the speed is from the target when it is stable |
| recovery after a shot | Time to get back to speed after a ball |

Smaller is better for all four. The badge tells you how much to trust them:

- **not tested:** simulation only.
- **simulated robot:** a test with the desktop simulator.
- **tested on robot:** a test on your robot. Only this shows real performance.

On a speed graph, a small mark shows each time the flywheel is **at speed**. A recording of shots also has a mark for each **shot** and for the time when the speed is **recovered**. Drag across a part of the graph to make it larger. If marks are too close together, some have no name. Double-click to see the full graph again.

Tune again after a change to the flywheel, belt, bearings, motor or ball compression.

## use it in a match

```java
Flywheel flywheel = Flywheel.load(hardwareMap);
```

This reads the gains on the Control Hub. It stops with an error if there are no gains. Then, in your OpMode:

1. Call `flywheel.setTargetRpm(3000)` to set the speed. 0 removes power.
2. Call `flywheel.update()` one time in each loop.
3. Feed a ball when `flywheel.atSpeed(40, 0.1)` is true. The speed is then less than 40 RPM from the target for 0.1 s.

Do not write to the flywheel motors in other code.

Copy [ShooterTeleOp.java](../examples/ShooterTeleOp.java) for a complete OpMode, or [Shooter.java](../examples/Shooter.java) for a subsystem. The [reference](reference.md#use-in-robot-code) has all functions and shows how to keep the gains in your code.

## drive page

Turn the knob to set a speed, then hold **hold to spin**. The arrow keys turn the knob in steps of 50 RPM, or 5 RPM with Shift.

![The drive page with the speed knob and a graph](img/drive.png)

Blue is always the speed of the flywheel. The dashed line is the target. There is no target line when the motor is off or in a test that sets the power.

Below the knob, you can run one test or change the gains by hand. **use the previous config** brings back the older gains. Do it again to return.

## library page

![The library page with recordings](img/library.png)

- Select two or more results to compare them.
- Open **recordings** to copy logs from the robot, add CSV files, or tune from old recordings.

The computer saves all data in the folder `runs`, in the folder where you start `mosso serve`.

## robot page

The robot has a small page at http://192.168.43.1:8080/flywheel. It works on a phone and does not need the computer. You can spin the flywheel, run one test and change gains. It cannot do an auto tune.

<img src="img/robot.png" alt="The page on the robot, on a phone screen" width="300">

You can also start a test with gamepad 1:

| gamepad 1 | function |
|---|---|
| Hold Y | Characterize: open-loop test for the model |
| Hold X | Validate: speed steps with the current gains. It needs gains |
| A | Mark a shot |
| RIGHT | Next speed |
| B | Stop |

If you press B, auto tune also stops.

## try it without a robot

You need Java 17 and a copy of this repository. Open two terminals in the folder.

```
./gradlew :sim:run --args="/tmp/robot 8099"
```

```
mosso serve --robot 127.0.0.1:8099
```

On Windows, use `gradlew.bat` in place of `./gradlew`. Do not use gains from the simulator on a robot. The page does not send them to a real robot.

## problems

| message or symptom | solution |
|---|---|
| the encoder does not move | Examine the encoder cable and the motor name. With two motors, make sure that they push the same way. |
| wrong direction | Change `reversed` or `encoderReversed`. |
| low battery | Charge the battery. The limit is `minVolts`. |
| ... is not known | A name in the config is wrong. Capital letters are important. |
| the robot setup changed | Stop the OpMode and start it again. |
| the encoder value is not valid | Examine the encoder cable of each motor. |
| `mosso` is not found | Use `python -m mosso`, or `py -m mosso` on Windows. |
| They do not work together | The versions are too different. [Update](#update) the part that the message names. |
| the robot has no gains | Do an auto tune first. |
| cannot connect | Connect to the robot Wi-Fi and start the tuner OpMode. |
| the robot has no mosso code | [Install](#on-the-robot) the robot project. |
| the motor cannot hold ... RPM | The speed is too high for the motor. Use a lower speed or a different ratio. |
| cannot save in ... | Start `mosso serve` in a folder that you can write to, or add `--runs <folder>`. |
| the model misses the holdout data | Examine the belt, the hub and the bearings. |
| The tool does not find the shots | It finds speed losses of 6 to 20 % in simulation. Very small losses are not visible. |
