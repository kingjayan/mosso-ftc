<picture><source media="(prefers-color-scheme: dark)" srcset="docs/mosso-white.svg"><img src="docs/mosso.svg" alt="mosso" width="200"></picture>

mosso finds the PIDF gains for your FTC flywheel from tests on the robot.

![The speed knob and the speed graph on the drive page](docs/img/spin.png)

*This picture is from the simulated robot.*

## quick start

You need a robot with a flywheel motor and its encoder cable, Android Studio, and a computer with [Python](https://www.python.org/downloads/) 3.10 or later.

**1. Put mosso on the robot.** Download the [robot project](../../releases/latest/download/mosso-robot.zip). Unzip it, open it in Android Studio and install TeamCode on the robot. If you have your own project, [add mosso to it](docs/usage.md#add-mosso-to-your-own-project).

**2. Put mosso on the computer.** Open a terminal and run:

```
pip install mosso
```

Do steps 1 and 2 before you connect to the robot Wi-Fi, because they need the internet.

**3. Start the tuner.** On the Driver Station, start the TeleOp **mosso tuner**. Connect the computer to the robot Wi-Fi. Then run:

```
mosso serve
```

A page opens in your browser. If `mosso` is not found, run `python -m mosso serve`.

## tuning

**remove all balls from the robot before beginning the tuning process**

1. Click **change setup**, or **robot setup** if the page shows that button. Select your motor and type its name from the robot configuration. Click **send to robot**, then stop and start the OpMode.
2. Type the speeds that you shoot at. If you do not know them, keep this empty.
3. Hold **hold to start**. The page tells you when to load balls.
4. When you see "your flywheel is tuned", the gains are on the robot.

![The page after a tune, with the measured values](docs/img/done.png)

*This picture is from the simulated robot. Your values will be different.*

The [usage guide](docs/usage.md) details all steps with pictures.

## usage

```java
Flywheel flywheel = Flywheel.load(hardwareMap);
flywheel.setTargetRpm(3000);

// in your loop:
flywheel.update();
if (flywheel.atSpeed(40, 0.1)) feed();
```

`feed()` is whatever your code is to shoot (open transfer gate, etc). See the complete [examples](examples).

## more

- [Usage guide](docs/usage.md): all steps with pictures and common issues
- [Reference](docs/reference.md): functions, controller, commands and log files
- [Contributing](CONTRIBUTING.md)
- [License: MIT](LICENSE), [third-party code](core/src/main/resources/mosso/flywheel/LICENSES.txt)
