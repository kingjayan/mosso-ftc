import threading
import time

import pytest

from flywheel_tuner import config
from flywheel_tuner.autotune import AutoTune
from flywheel_tuner.server import App
from flywheel_tuner.store import Store


@pytest.mark.parametrize("controller", ["custom", "hub"])
def test_auto_tune_on_the_simulated_robot(robot, tmp_path, controller):
    auto = AutoTune(Store(tmp_path / "runs"), robot, controller, [2500, 3300, 4200], "quick", ("balanced",), False, countdown=0)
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


def test_setup_is_locked_during_auto_tune(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    app.auto = AutoTune(app.store, robot)
    for path in ("config", "result", "setup", "url"):
        with pytest.raises(ValueError, match="Auto Tune controls"):
            app.post("/api/robot/" + path, {}, "{}")


def test_balls_out_before_the_test_after_shots(tmp_path, monkeypatch):
    r = {"id": "a", "speeds": [3000], "candidates": [{"name": "balanced"}], "chosen": 0, "feedback": []}
    auto = AutoTune(Store(tmp_path), None, countdown=0)
    asked = []
    auto._plan = lambda *a, **k: "f.csv"
    auto._validate = lambda *a: pytest.fail("the motor started")
    auto._ask = lambda kind, text: asked.append(kind) or {"action": {"shoot": "continue", "rate": "refine", "clear": "skip"}[kind]}
    monkeypatch.setattr("flywheel_tuner.pipeline.validate", lambda *a: r)
    monkeypatch.setattr("flywheel_tuner.pipeline.refine", lambda *a, **k: r)
    assert auto._shoot(r) is r and asked == ["shoot", "rate", "clear"]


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


def test_setup_keeps_an_own_motor(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    robot.push(config.new("my-motor", 1.0, 3000, 100, free_rpm=4000))
    b = {"motor": "my-motor", "ratio": 1, "maxRpm": 2500, "hardware": {"motors": ["a"], "reversed": [False]}}
    assert app.setup(b) == {"cleared": False}
    assert app.setup({**b, "ratio": 1.5}) == {"cleared": True}
    assert robot.config()["motor"] == {"model": "my-motor", "ticksPerRev": 100, "gearRatio": 1.5, "freeRpm": 6000}
