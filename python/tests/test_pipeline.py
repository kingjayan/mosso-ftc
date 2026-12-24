import pytest
from plant import Truth, record, steps

from flywheel_tuner import config, data, pipeline
from flywheel_tuner.robot import Robot, RobotError
from flywheel_tuner.store import Store


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    d = tmp_path_factory.mktemp("p")
    (d / "a.csv").write_text(record(Truth()))
    store = Store(d / "runs")
    return store, pipeline.tune(store, [d / "a.csv"], speeds=[2500, 3500], effort="quick", presets=("balanced", "fast"))


def test_validation_needs_the_same_limits_and_motor(result, tmp_path):
    store, r = result
    for extra in ({"limits": {"maxPower": 0.8}}, {"motor": {"gearRatio": 1.2}}):
        p = tmp_path / "v.csv"
        p.write_text(record(Truth(), steps(2500, 3500), config.merge(r["config"], extra), plan="validate"))
        with pytest.raises(ValueError, match="no run used the gains"):
            pipeline.validate(store, r["id"], [p])


def test_old_miss_warning_goes_away(result):
    store, r = result
    r = store.load(r["id"])
    r["warnings"].append(pipeline.MISS + " 9.0 %. Refine with this run")
    store.save(r, "", "")
    assert not any(w.startswith(pipeline.MISS) for w in pipeline.choose(store, r["id"], 1)["warnings"])


def test_brake_data_is_rejected(tmp_path):
    p = tmp_path / "b.csv"
    p.write_text(record(Truth(), c=config.merge(config.DEFAULT, {"hardware": {"brake": True}})))
    with pytest.raises(ValueError, match="brake"):
        pipeline.tune(Store(tmp_path / "runs"), [p])


def test_low_rating_makes_a_tag_count_more():
    w = {"settle": 2.0, "recovery": 3.0, "rise": 1.0}
    out = [pipeline.feedback_weights(w, [{"rating": n, "tags": ["slow"]}])["recovery"] for n in (1, 3, 5, None)]
    assert out == [6.0, 4.5, 3.0, 4.5]
    assert pipeline.feedback_weights(w, [{"rating": 1, "tags": []}]) == w


@pytest.mark.parametrize("bad", [{"gains": {"kp": 1}}, {"controler": "hub"}, {"gains": 3},
                                 {"controller": "hub", "limits": {"maxPower": 0.5}}, {"controller": "hub", "hardware": {"encoder": "x"}}])
def test_bad_config_is_rejected(bad):
    with pytest.raises(ValueError):
        config.check(bad)


class FakeRobot(Robot):
    def __init__(self, last):
        super().__init__("http://127.0.0.1:9")
        self.sent, self.states = [], last

    def state(self, since=0):
        s = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(s, BaseException):
            raise s
        return {"online": True, "lastRun": "old.csv", "saving": False, "segment": "", "message": "", "mode": "idle", **s}

    def command(self, **cmd):
        self.sent.append(cmd["cmd"])


def test_failed_log_ends_the_wait():
    with pytest.raises(RobotError, match="cannot save"):
        FakeRobot([{}, {"message": "cannot save the run: disk"}]).run("validate", limit=5)


def test_ctrl_c_stops_the_motor():
    r = FakeRobot([{}, {"mode": "run"}, KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        r.run("validate", limit=5)
    assert r.sent[-1] == "stop"


def test_partial_log_has_its_status():
    lines = record(Truth()).splitlines()[:-1]
    n = len(lines) // 2
    assert data.read("\n".join(lines[:n] + [f"#end,{n - 2},stopped"]) + "\n").status == "stopped"
