import os
import socket
import subprocess
import time
from pathlib import Path

import pytest

from mosso.robot import Robot, RobotError

LIB = Path(__file__).parents[2] / "sim/build/install/sim/lib"


@pytest.fixture
def robot(tmp_path):
    if not LIB.is_dir():
        (pytest.fail if os.environ.get("CI") else pytest.skip)("run ./gradlew :sim:installDist first")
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
