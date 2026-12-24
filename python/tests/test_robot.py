import os
import socket
import subprocess
import time
from pathlib import Path

import pytest

from flywheel_tuner.autotune import AutoTune
from flywheel_tuner.robot import Robot, RobotError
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
