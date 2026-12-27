import json
from pathlib import Path

import pytest
from plant import Truth, record, steps

from mosso import __version__, config, data, pipeline, report
from mosso import store as store_module
from mosso.autotune import AutoTune
from mosso.robot import Robot, RobotError
from mosso.store import Store, compare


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


def test_refine_keeps_the_seed(result, monkeypatch):
    store, r = result
    r = store.load(r["id"])
    r["optimizer"]["seed"] = 5
    monkeypatch.setattr(store, "load", lambda i: r)
    monkeypatch.setattr(pipeline, "tune", lambda *a, **k: k)
    assert pipeline.refine(store, r["id"])["seed"] == 5


def test_report_without_a_rating(result):
    r = result[1]
    assert "rating -  slow" in report.text({**r, "feedback": [{"candidate": "fast", "rating": None, "tags": ["slow"]}]})


def test_report_shows_the_nominal_voltage(result):
    r = result[1]
    assert "Power x (13 / volts)" in report.text({**r, "config": config.merge(r["config"], {"voltage": {"nominal": 13.0, "exponent": 1.0}})})


def test_brake_data_is_rejected(tmp_path):
    p = tmp_path / "b.csv"
    p.write_text(record(Truth(), c=config.merge(config.DEFAULT, {"hardware": {"brake": True}})))
    with pytest.raises(ValueError, match="brake"):
        pipeline.tune(Store(tmp_path / "runs"), [p])


@pytest.mark.parametrize("change,text", [({"motor": {"gearRatio": 2.0}}, "different motor"), (None, "simulated robot")])
def test_files_from_different_robots_are_rejected(tmp_path, change, text):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text(record(Truth()))
    b.write_text(record(Truth(), c=config.merge(config.DEFAULT, change or {})).replace('"simulated": true', '"simulated": true' if change else '"simulated": false'))
    with pytest.raises(ValueError, match=text):
        pipeline.tune(Store(tmp_path / "runs"), [a, b])


def test_damaged_result_does_not_hide_the_others(result):
    store, r = result
    d = store.root / "20260101-000000-x"
    d.mkdir()
    (d / "result.json").write_text('{"id": "20')
    odd = store.root / "20260102-000000-y"
    odd.mkdir()
    (odd / "result.json").write_text(json.dumps({**r, "id": odd.name, "chosen": 99}))
    assert [x["id"] for x in store.list()] == [r["id"]]
    with pytest.raises(ValueError, match="is damaged"):
        store.load(d.name)
    store.delete("result", d.name)
    store.delete("result", odd.name)
    assert not d.exists() and not odd.exists()


def test_failed_save_leaves_no_part_file(tmp_path, monkeypatch):
    def full(a, b):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(store_module.os, "replace", full)
    with pytest.raises(OSError):
        Store(tmp_path).add_raw("a.csv", "x")
    assert not list((tmp_path / "raw").iterdir())


def test_same_file_counts_one_time(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text(record(Truth()))
    r = pipeline.tune(Store(tmp_path / "runs"), [f, f], speeds=[3000], effort="quick", presets=("balanced",))
    assert [d["name"] for d in r["data"]] == ["a.csv"]


def test_delete(tmp_path):
    store = Store(tmp_path)
    store.add_raw("a.csv", "x")
    store.add_raw("b.csv", "x")
    (tmp_path / "r1").mkdir()
    (tmp_path / "r1/result.json").write_text('{"id": "r1", "config": {"name": "n"}, "data": [{"name": "a.csv"}], "model": {"confidence": "low"}}')
    with pytest.raises(ValueError, match="uses this recording"):
        store.delete("recording", "a.csv")
    for kind, name in (("recording", "b.csv"), ("result", "r1"), ("recording", "a.csv")):
        store.delete(kind, name)
    assert not store.raw_files() and not (tmp_path / "r1").exists()
    for name in ("..", "raw", "", "../x"):
        with pytest.raises(ValueError):
            store.delete("result", name)


def test_retry_only_safe_requests(monkeypatch):
    r, n = Robot("http://127.0.0.1:9", tries=3), []
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr(r, "open", lambda *a, **k: n.append(1) or (_ for _ in ()).throw(OSError("down")))
    for call, count in ((r.config, 3), (r.stop, 3), (lambda: r.command(cmd="start"), 1)):
        n.clear()
        with pytest.raises(RobotError):
            call()
        assert len(n) == count


def test_low_rating_makes_a_tag_count_more():
    w = {"settle": 2.0, "recovery": 3.0, "rise": 1.0}
    out = [pipeline.feedback_weights(w, [{"rating": n, "tags": ["slow"]}])["recovery"] for n in (1, 3, 5, None)]
    assert out == [6.0, 4.5, 3.0, 4.5]
    assert pipeline.feedback_weights(w, [{"rating": 1, "tags": []}]) == w


def cases(name):
    # the Java tests use the same files.
    return json.loads((Path(__file__).parents[2] / "testdata" / name).read_text())


def test_bad_configs_are_rejected():
    for bad in cases("bad_configs.json"):
        try:
            config.check(bad)
        except ValueError:
            continue
        pytest.fail(f"accepted {bad}")


def test_good_configs_keep_their_values():
    for good in cases("good_configs.json"):
        c = config.check(good)
        assert config.merge(c, good) == c
        assert len(c["hardware"]["motors"]) == len(c["hardware"]["reversed"]) and c["motor"]["motorRatio"] == c["motor"]["gearRatio"]


@pytest.mark.parametrize("change,text", [({"schema": 2}, "schema 2"), ({"gains": {"kP": float("nan")}}, "gains.kP is not finite"),
                                         ({"lut": {"rpm": [1000, float("nan")], "power": [0.2, 0.4]}}, "lut.rpm is not finite"),
                                         ({"lut": {"rpm": [1000, 2000], "power": [0.2, float("inf")]}}, "lut.power is not finite")])
def test_config_that_json_cannot_have(change, text):
    with pytest.raises(ValueError, match=text):
        config.check(change)


def test_encoder_with_many_ticks_uses_its_position():
    c = config.new("rev-hd-hex-6000", 1.0, encoder_ticks=8192, encoder_on_flywheel=True)
    assert c["filter"]["source"] == "position" and config.tps_per_rpm(c) == pytest.approx(8192 / 60)


@pytest.mark.parametrize("change,text", [({"motor": {"motorRatio": 2.0}}, "motor.motorRatio is 2.0, not 1.0"),
                                         ({"hardware": {"motors": ["a", "b"]}}, "number of motors is 2, not 1")])
def test_compare_names_a_different_robot(result, change, text):
    r = result[1]
    assert compare([r, r])["same_conditions"]
    assert text in " ".join(compare([r, config.merge(r, {"config": change})])["warnings"])


def test_very_low_speed_is_an_error():
    with pytest.raises(ValueError, match="from 250 to 5000 RPM"):
        pipeline.check_speeds(config.DEFAULT, [50])
    pipeline.check_speeds(config.DEFAULT, [250, 5000])


class FakeRobot(Robot):
    def __init__(self, last):
        super().__init__("http://127.0.0.1:9")
        self.sent, self.states = [], last

    def state(self, since=0):
        s = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(s, BaseException):
            raise s
        return {"version": __version__, "online": True, "lastRun": "old.csv", "saving": False, "segment": "", "message": "", "mode": "idle", **s}

    def _call(self, path, body=None):
        self.sent.append(body["cmd"])


@pytest.mark.parametrize("text,url", [("192.168.49.1", "http://192.168.49.1:8080"), ("http://192.168.43.1:8080/flywheel", "http://192.168.43.1:8080"),
                                      ("robot:9000/", "http://robot:9000"), ("http://127.0.0.1", "http://127.0.0.1:8080")])
def test_robot_address_forms(text, url):
    assert Robot(text).url == url


def test_bad_robot_address():
    for text in ("https://192.168.43.1", "http://", "robot:x", "robot:99999", "x y", "http://[::1", ""):
        with pytest.raises(ValueError, match="robot address"):
            Robot(text)


def test_folder_that_cannot_save_is_an_early_error(tmp_path):
    (tmp_path / "runs").write_text("x")
    sent = []

    class Never(Robot):
        def _call(self, *a, **k):
            sent.append(a)

    status = AutoTune(Store(tmp_path / "runs"), Never()).run()
    assert "cannot save in" in status["error"] and [a[1]["cmd"] for a in sent] == ["stop"]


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


def test_top_speed_is_not_a_part_of_the_controller():
    a = config.DEFAULT
    assert pipeline.same_controller(a, config.merge(a, {"motor": {"freeRpm": 5000}}))
    assert not pipeline.same_controller(a, config.merge(a, {"gains": {"kP": 0.1}}))
