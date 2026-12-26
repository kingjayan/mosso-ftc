import json
import socket
import subprocess
import sys
import threading
import time

import pytest

from mosso import config
from mosso.autotune import AutoTune
from mosso.robot import NoConnection, Robot, RobotError, version_problem
from mosso.server import App
from mosso.store import Store


@pytest.mark.parametrize("controller,count", [("custom", 1), ("hub", 1), ("custom", 2)])
def test_auto_tune_on_the_simulated_robot(robot, tmp_path, controller, count):
    if count == 2:
        hardware = {"motors": ["a", "b"], "reversed": [False, True]}
        App(Store(tmp_path), robot.url).setup({"motor": "gobilda-5203-6000", "ratio": 1, "freeRpm": 5850, "freeVolts": 13, "hardware": hardware})
        time.sleep(1)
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


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_stop_during_the_search_stops_auto_tune(robot, tmp_path, action):
    robot.push(tuned())
    auto = AutoTune(Store(tmp_path / "runs"), robot, "custom", [2500, 3300], "quick", shooting=False, countdown=1)
    t = threading.Thread(target=auto.run)
    t.start()
    while not auto.status["step"].startswith("optimize"):
        time.sleep(0.02)
    if action == "stop":
        robot.stop()
    else:
        # a new hardware setup restarts the simulated OpMode.
        c = config.merge(robot.config(), {"hardware": {"motors": ["other"]}})
        robot.push(c, save=False)
    runs = len(robot.runs())
    t.join(60)
    assert auto.status["error"] == "stopped on the robot"
    assert len(robot.runs()) == runs and robot.config() == tuned()


def test_short_shooting_test_keeps_the_gains(robot, tmp_path):
    auto = AutoTune(Store(tmp_path / "runs"), robot, "custom", [2500, 3300], "quick", countdown=0)
    asked = []

    def ask(kind, text):
        asked.append((kind, text))
        if len(asked) == 1:
            def skip():
                for _ in range(2):
                    while robot.state()["mode"] != "run":
                        time.sleep(0.005)
                    robot.command(cmd="next")
            threading.Thread(target=skip, daemon=True).start()
        auto.answer({"action": "continue" if len(asked) == 1 else "skip"})

    auto._ask = lambda kind, text: (ask(kind, text), auto._reply)[1]
    auto.run()
    assert auto.status["error"] is None
    assert [k for k, _ in asked] == ["shoot", "shoot"] and "too short" in asked[1][1]
    assert robot.config()["gains"]["kP"] > 0


@pytest.mark.parametrize("bad,text", [({"speeds": [9000]}, "from 250 to 5000 RPM"), ({"voltage": "abc"}, "auto, off"), ({"voltage": "4"}, "auto, off"),
                                      ({"presets": ("quick",)}, "preset quick"), ({"weights": {"speed": 2}}, "weights are not valid")])
def test_wrong_options_stop_auto_tune_before_the_motor(robot, tmp_path, bad, text):
    with pytest.raises(ValueError, match=text):
        auto = AutoTune(Store(tmp_path / "runs"), robot, countdown=0, **bad)
        auto._plan = lambda *a, **k: pytest.fail("the motor started")
        auto._run()


def test_setup_is_locked_during_auto_tune(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    app.auto = AutoTune(app.store, robot)
    for path in ("config", "result", "setup", "url"):
        with pytest.raises(ValueError, match="auto tune controls"):
            app.post("/api/robot/" + path, {}, "{}")


def test_balls_out_before_the_test_after_shots(tmp_path, monkeypatch):
    r = {"id": "a", "speeds": [3000], "candidates": [{"name": "balanced"}], "chosen": 0, "feedback": []}
    auto = AutoTune(Store(tmp_path), None, countdown=0)
    asked = []
    auto._plan = lambda *a, **k: "f.csv"
    auto._validate = lambda *a: pytest.fail("the motor started")
    auto._ask = lambda kind, text: asked.append(kind) or {"action": {"shoot": "continue", "rate": "refine", "clear": "skip"}[kind]}
    monkeypatch.setattr("mosso.pipeline.validate", lambda *a: r)
    monkeypatch.setattr("mosso.pipeline.refine", lambda *a, **k: r)
    assert auto._shoot(r) is r and asked == ["shoot", "rate", "clear"]


@pytest.mark.parametrize("computer,there,fix", [
    ("0.2.1", "0.2.0", ""), ("0.2.0", "0.2.9", ""), ("1.4.0", "1.0.2", ""),
    ("0.3.0", "0.2.0", "Install mosso 0.3.0 on the robot"), ("0.2.0", None, "Install mosso 0.2.0 on the robot"),
    ("0.2.0", "0.10.0", "pip install mosso==0.10.0"), ("0.9.0", "1.0.0", "pip install mosso==1.0.0"), ("2.0.0", "1.9.0", "Install mosso 2.0.0 on the robot"),
])
def test_only_a_breaking_version_is_a_problem(monkeypatch, computer, there, fix):
    monkeypatch.setattr("mosso.robot.__version__", computer)
    problem = version_problem({"version": there})
    assert fix in problem and bool(problem) == bool(fix)


def test_old_robot_code_gives_the_version_text(tmp_path, monkeypatch):
    app = App(Store(tmp_path), "http://127.0.0.1:9")
    old = config.merge(config.DEFAULT, {})
    del old["motor"]["motorRatio"]

    def call(path, body=None):
        if body is None:
            return json.dumps({"online": True} if path.startswith("/state") else old)
        pytest.fail("the old robot got a config")

    monkeypatch.setattr(app.robot, "_call", call)
    assert app.get("/api/robot/setup", {})["ratio"] == 1
    with pytest.raises(RobotError, match="Install mosso .* on the robot"):
        app.setup({"motor": "gobilda-5203-6000", "ratio": 1, "hardware": {"motors": ["a"], "reversed": [False]}})
    with pytest.raises(RobotError, match="Install mosso .* on the robot"):
        app.robot.push_result({"config": tuned()})


def test_stop_before_a_question_ends_auto_tune(tmp_path):
    auto = AutoTune(Store(tmp_path), None)
    auto.cancel()
    found = []

    def ask():
        try:
            auto._ask("shoot", "")
        except RuntimeError as e:
            found.append(str(e))

    t = threading.Thread(target=ask, daemon=True)
    t.start()
    t.join(3)
    assert found == ["stopped by the user"]


def test_other_version_cannot_start_but_can_stop(robot, tmp_path, monkeypatch):
    app = App(Store(tmp_path / "runs"), robot.url)
    monkeypatch.setattr("mosso.robot.__version__", "99.0.0")
    with pytest.raises(RobotError, match="do not work together"):
        app.post("/api/robot/command", {}, '{"cmd":"start","plan":"characterize"}')
    with pytest.raises(RobotError, match="do not work together"):
        app.post("/api/auto/start", {}, '{"clear":true}')
    assert app.auto is None and robot.state()["mode"] == "idle"
    app.post("/api/robot/command", {}, '{"cmd":"stop"}')


def test_plan_stops_without_beats(robot):
    robot.command(cmd="start", plan="characterize")
    time.sleep(1.0)
    s = robot.state()
    assert s["mode"] == "idle" and "not connected" in s["message"]


def test_setup_keeps_or_clears_gains(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    robot.push(config.merge(tuned(), {"hardware": {"motors": ["x", "y"], "reversed": [False, False]}}))
    b = {"motor": "gobilda-5203-6000", "ratio": 1, "maxRpm": 4500, "hardware": {"motors": ["a", "b"], "reversed": [False, True]}}
    assert app.setup(b) == {"cleared": False}
    c = robot.config()
    assert c["gains"]["kP"] == 0.002 and c["hardware"]["motors"] == ["a", "b"] and c["limits"]["maxRpm"] == 4500
    assert app.setup({**b, "ratio": 1.5}) == {"cleared": True}
    assert robot.config()["gains"]["kP"] == 0 and app.get("/api/robot/setup", {})["ratio"] == 1.5


def test_old_result_does_not_change_the_robot_setup(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    (tmp_path / "old").mkdir()
    (tmp_path / "old/result.json").write_text(json.dumps({"id": "old", "config": tuned()}))
    hardware = {"motors": ["shooter"], "reversed": [True]}
    robot.push(config.merge(config.DEFAULT, {"hardware": hardware, "limits": {"maxRpm": 3500, "maxPower": 0.7}, "motor": {"freeRpm": 5400}}))
    app.post("/api/robot/result", {}, '{"id":"old"}')
    c = robot.config()
    assert c["limits"]["maxRpm"] == 3500 and c["limits"]["maxPower"] == 0.7 and c["motor"]["freeRpm"] == 5400
    assert c["gains"]["kP"] == 0.002 and c["hardware"]["motors"] == ["shooter"] and c["hardware"]["reversed"] == [True]
    robot.push(config.new("gobilda-5203-6000", 1.5))
    with pytest.raises(ValueError, match="different motor, ratio"):
        app.post("/api/robot/result", {}, '{"id":"old"}')


@pytest.mark.parametrize("result", [{"simulated": True}, {"measured": {"simulated": True}}])
def test_simulated_result_stays_off_a_real_robot(robot, monkeypatch, result):
    result["config"] = tuned()
    robot.push_result(result)
    assert robot.config()["name"] == "match"
    state = robot._now
    monkeypatch.setattr(robot, "_now", lambda: {k: v for k, v in state().items() if k != "simulated"})
    monkeypatch.setattr(robot, "push", lambda *a: pytest.fail("the robot got the gains"))
    with pytest.raises(RobotError, match="simulated robot"):
        robot.push_result(result)


def test_setup_can_replace_a_damaged_robot_config(robot, tmp_path):
    app = App(Store(tmp_path / "runs"), robot.url)
    (tmp_path / "robot").mkdir(exist_ok=True)
    (tmp_path / "robot/flywheel.json").write_text('{"schema":1,"live":{}}')
    with pytest.raises(RobotError, match="live is not known"):
        robot.config()
    assert app.get("/api/robot/setup", {})["motors"] == ["flywheel"]
    app.setup({"motor": "gobilda-5203-6000", "ratio": 1, "hardware": {"motors": ["a"], "reversed": [False]}})
    assert robot.config()["hardware"]["motors"] == ["a"]
    with pytest.raises(NoConnection):
        Robot("http://127.0.0.1:9").setup()


def test_long_shooting_test_is_rejected_at_the_start(tmp_path):
    with pytest.raises(ValueError, match="300 s"):
        AutoTune(Store(tmp_path), None, speeds=[2000, 2500, 3000], shoot_seconds=110)


@pytest.mark.parametrize("seconds", [150, 0, -5, float("nan")])
def test_wrong_shooting_time_is_rejected_at_the_start(tmp_path, seconds):
    with pytest.raises(ValueError, match="120 s"):
        AutoTune(Store(tmp_path), None, speeds=[2000], shoot_seconds=seconds)


def test_ctrl_c_puts_the_match_config_back(robot, tmp_path):
    robot.push(tuned())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-c", f"""
import threading, time, _thread
from mosso import server
from mosso.store import Store
make = server.make_server
def start(*a):
    s = make(*a)
    def go():
        s.app.start_auto({{"clear": True, "effort": "quick"}})
        while s.app.robot.state()["mode"] != "run": time.sleep(0.1)
        _thread.interrupt_main()
    threading.Thread(target=go, daemon=True).start()
    return s
server.make_server = start
server.serve(Store({str(tmp_path / 'runs')!r}), {port}, {robot.url!r}, False)
"""])
    assert p.wait(40) == 0
    time.sleep(0.3)
    s = robot.state()
    assert s["mode"] == "idle" and s["message"].endswith("match")


def test_setup_keeps_an_own_motor(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    robot.push(config.new("my-motor", 1.0, 3000, 100, free_rpm=4000))
    b = {"motor": "my-motor", "ratio": 1, "maxRpm": 2500, "hardware": {"motors": ["a"], "reversed": [False]}}
    assert app.setup(b) == {"cleared": False}
    assert app.setup({**b, "ratio": 1.5}) == {"cleared": True}
    assert robot.config()["motor"] == {"model": "my-motor", "ticksPerRev": 100, "gearRatio": 1.5, "motorRatio": 1.5, "freeRpm": 6000}
    assert app.setup({**b, "ratio": 1.5, "freeRpm": 4200, "freeVolts": 12.6}) == {"cleared": False}
    assert robot.config()["motor"]["freeRpm"] == pytest.approx(6000)


def test_top_speed_uses_its_voltage(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    robot.push(tuned())
    b = {"motor": "gobilda-5203-6000", "ratio": 1, "maxRpm": 5000, "freeRpm": 5850, "freeVolts": 13, "hardware": {"motors": ["a"], "reversed": [False]}}
    assert app.setup(b) == {"cleared": False}
    c = robot.config()
    assert c["motor"]["freeRpm"] == pytest.approx(5400) and c["limits"]["maxRpm"] == 5000 and c["gains"]["kP"] == 0.002
    assert app.setup({**b, "ratio": 1.5}) == {"cleared": True}
    s = app.get("/api/robot/setup", {})
    assert s["ratio"] == 1.5 and s["freeRpm"] == pytest.approx(5400) and robot.config()["motor"]["freeRpm"] == pytest.approx(8100)
    for bad in ({"freeRpm": -1}, {"freeVolts": 120}):
        with pytest.raises(ValueError, match="top speed"):
            app.setup({**b, **bad})


def test_second_motor_clears_the_gains(robot, tmp_path):
    app = App(Store(tmp_path), robot.url)
    one = config.merge(tuned(), {"limits": {"maxRpm": 4400}})
    robot.push(one)
    b = {"motor": "gobilda-5203-6000", "ratio": 1, "hardware": {"motors": ["a", "b"], "reversed": [False, True]}}
    assert app.setup(b) == {"cleared": True}
    c = robot.config()
    assert c["gains"]["kP"] == 0 and c["feedforward"]["kV"] == 0 and c["limits"]["maxRpm"] == 4400 and c["hardware"]["reversed"] == [False, True]
    with pytest.raises(ValueError, match="number of motors"):
        robot.push_result({"config": one})
    assert app.setup({**b, "hardware": {"motors": ["a", "c"], "reversed": [True, False]}}) == {"cleared": False}
