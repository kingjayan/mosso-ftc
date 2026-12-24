import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from flywheel_tuner import config
from flywheel_tuner.autotune import AutoTune
from flywheel_tuner.robot import Robot, RobotError
from flywheel_tuner.server import App
from flywheel_tuner.store import Store

LIB = Path(__file__).parents[2] / "sim/build/install/sim/lib"


@pytest.fixture
def robot(tmp_path):
    if not LIB.is_dir():
        pytest.skip("run ./gradlew :sim:installDist first")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cp = os.pathsep.join(map(str, LIB.glob("*.jar")))
    p = subprocess.Popen(["java", "-cp", cp, "mosso.flywheel.sim.SimRobot", str(tmp_path / "robot"), str(port), "15"], stdout=subprocess.DEVNULL)
    r = Robot(f"http://127.0.0.1:{port}")
    for _ in range(100):
        try:
            r.state()
            break
        except RobotError:
            time.sleep(0.1)
    yield r
    p.kill()
    p.wait()


@pytest.mark.parametrize("controller", ["custom", "hub"])
def test_auto_tune_on_the_simulated_robot(robot, tmp_path, controller):
    auto = AutoTune(Store(tmp_path / "runs"), robot, controller, [2500, 3300, 4200], "quick", ("balanced",), False)
    auto.run()
    assert auto.status["error"] is None
    r = auto.store.load(auto.status["result"])
    assert r["measured"]["simulated"] and r["config"]["meta"]["evidence"] == "simulated robot"
    assert "No physical validation" in auto.store.file(r["id"], "report.txt").read_text()
    assert max(s["steady_error"] for s in r["measured"]["steps"]) < 0.01
    assert robot.config()["controller"] == controller
    assert robot.state()["mode"] == "idle"


def tuned():
    return config.merge(config.DEFAULT, {"name": "match", "gains": {"kP": 0.002}, "feedforward": {"kV": 1.9e-4}})


def test_stop_on_the_robot_stops_auto_tune_and_keeps_the_match_config(robot, tmp_path):
    robot.push(tuned())
    auto = AutoTune(Store(tmp_path / "runs"), robot, "hub", [2500, 3300], "quick")
    t = threading.Thread(target=auto.run)
    t.start()
    while robot.state()["mode"] != "run":
        time.sleep(0.02)
    robot.stop()
    t.join(20)
    assert "did not complete" in auto.status["error"]
    assert robot.config() == tuned()


def test_plan_stops_without_beats(robot):
    robot.command(cmd="start", plan="characterize")
    time.sleep(1.0)
    s = robot.state()
    assert s["mode"] == "idle" and "not connected" in s["message"]


def test_setup_keeps_or_clears_gains(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    robot.push(tuned())
    b = {"motor": "gobilda-5203-6000", "ratio": 1, "maxRpm": 4500, "hardware": {"motors": ["a", "b"], "reversed": [False, True]}}
    assert app.setup(b) == {"cleared": False}
    c = robot.config()
    assert c["gains"]["kP"] == 0.002 and c["hardware"]["motors"] == ["a", "b"] and c["limits"]["maxRpm"] == 4500
    assert app.setup({**b, "ratio": 1.5}) == {"cleared": True}
    assert robot.config()["gains"]["kP"] == 0 and app.get("/api/robot/setup", {})["ratio"] == 1.5
