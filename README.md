<img src="docs/mosso.svg" alt="Mosso" width="260">

*Mosso* is a tempo word in sheet music. It means "with motion".

This tool tunes FTC flywheel controllers from robot data.
The robot code is Java. The optimizer is Python and runs on a computer. The robot does not need the computer in a match.

**Status: there is no test on a physical robot yet.** All numbers in this repository are from simulation. Your own validation run is the only proof for your flywheel.

## What it does

1. The robot runs a motor test and records position, power and battery voltage.
2. The computer fits a motor and flywheel model, kS, kV, kA and a lookup table.
3. The optimizer finds gains and filters for many speeds, voltages and loads.
4. The robot tests the gains. You can also shoot balls.
5. The tool fits again with the new data. It keeps the old gains if the new gains are worse on the robot.

You can use each part without the others.

## Install

Robot, one of these:

- **Complete project.** Use the `robot-controller` branch. GitHub Actions makes it from the current FtcRobotController.
- **Source.** Copy `core/src/main/java/mosso` and `ftc/src/main/java/mosso` to `TeamCode/src/main/java/`. Copy `core/src/main/resources/mosso` to `TeamCode/src/main/resources/`.
- **JAR.** Run `./gradlew build`. Put `flywheel-core-*.jar` and `flywheel-ftc-*.jar` in `TeamCode/libs`, without the `sources` files. Add `implementation fileTree(dir: 'libs', include: ['*.jar'])` to the TeamCode dependencies.

Computer (Python 3.10 or later):

```
pip install ./python
```

Install before you connect to the robot network. After that, the tool does not need the internet.

## Tune

**Remove all balls. Keep hands, hair and clothing away from the flywheel. Hold the Driver Station and be ready to press STOP.**

1. Charge the battery.
2. Connect the computer to the robot Wi-Fi.
3. Start the **Mosso Tuner** OpMode.
4. Run `mosso serve`. A page opens at http://127.0.0.1:8787.
5. Open **Change setup**. Set the motor, ratio and motor names, and send them. Start the OpMode again.
6. Hold **Hold to start** until the test starts.

At the end, the robot saves the result in `/sdcard/FIRST/flywheel/flywheel.json`.
The robot also has its own page at http://192.168.43.1:8080/flywheel. It does not need the computer.

## Use

```java
Flywheel flywheel = Flywheel.load(hardwareMap);
flywheel.setTargetRpm(3000);
// one time in each loop:
flywheel.update();
if (flywheel.atSpeed(40)) feed();
```

See [examples](examples) and the [user guide](docs/guide.md).

## Try it without a robot

```
./gradlew :sim:run --args="/tmp/robot 8099"
mosso serve --robot 127.0.0.1:8099
```

## Command line

`mosso --help` shows all commands. Examples:

```
mosso check run.csv
mosso tune run.csv --speeds 2500,3200,4000 --presets balanced,fast,smooth
mosso tune run.csv --params pd --speeds 3000
mosso validate <id> validate.csv
mosso refine <id> shoot.csv --rating 3 --tags slow
mosso compare <id> <id>
mosso export <id> --java -o TunedFlywheel.java
```

## Documents

- [User guide](docs/guide.md)
- [Contributing](CONTRIBUTING.md)
- [License: MIT](LICENSE), [third-party code](THIRD_PARTY.md)
