import json

import numpy as np
import pytest
from plant import Truth, record, steps

from mosso import config, data, evaluate, ident


@pytest.fixture(scope="module")
def text():
    return record(Truth())


def edit(text, fn):
    lines = text.splitlines()
    rows = [r.split(",") for r in lines[2:-1]]
    rows = fn(rows) or rows
    return "\n".join(lines[:2] + [",".join(r) for r in rows] + lines[-1:]) + "\n"


def kinds(run):
    return {i.kind for i in run.issues}


def test_clean_log(text):
    r = data.read(text)
    assert r.usable and r.good.all() and not r.issues and r.simulated


def test_glitch_is_rejected_and_reported(text):
    def f(rows):
        rows[900][5] = str(float(rows[900][5]) + 5000)

    r = data.read(edit(text, f))
    assert r.usable and "encoder" in kinds(r) and not r.good[900]


def test_gap_and_bad_voltage(text):
    def f(rows):
        del rows[500:560]
        for r in rows[1000:1010]:
            r[8] = "0"

    r = data.read(edit(text, f))
    assert {"gap", "voltage", "missing rows"} <= kinds(r)


def test_dead_encoder(text):
    r = data.read(edit(text, lambda rows: [x[:4] + ["0", "0"] + x[6:] for x in rows]))
    assert not r.usable and "encoder" in kinds(r)


def test_reversed_encoder(text):
    r = data.read(edit(text, lambda rows: [x[:5] + [str(-float(x[5]))] + x[6:] for x in rows]))
    assert not r.usable and "direction" in kinds(r)


def test_time_goes_back(text):
    r = data.read(edit(text, lambda rows: rows[:400] + rows[100:]))
    assert not r.good.all() and "time" in kinds(r)


def test_incomplete_and_broken(text):
    lines = text.splitlines()
    r = data.read("\n".join(lines[:2000]) + "\n1.0,2")
    assert {"incomplete", "broken row"} <= kinds(r)
    for bad in ("a,b\n1,2\n", "#{bad\n", "#{\"schema\":9}\nt\n1\n", "\n".join(lines[:20]) + "\n", "#{\"schema\":1}\n" + "\n".join(lines[1:]) + "\n"):
        with pytest.raises(ValueError):
            data.read(bad)


@pytest.mark.parametrize("end", ["#end,x,ok", "#end,5", "#end,"])
def test_damaged_last_line(text, end):
    assert data.read("\n".join([*text.splitlines()[:-1], end])).status == "incomplete"


@pytest.mark.parametrize("value", ["", "-1"])
def test_no_segment_numbers(text, value):
    with pytest.raises(ValueError, match="no segment numbers"):
        data.read(edit(text, lambda rows: [[x[0], value, *x[2:]] for x in rows]))


@pytest.mark.parametrize("column,value", [("ticks", "inf"), ("ticks", ""), ("volts", ""), ("t", "")])
def test_one_bad_value_does_not_stop_the_model(text, column, value):
    def change(rows):
        rows[500][data.COLUMNS.index(column)] = value
        return rows

    r = data.read(edit(text, change))
    assert not r.good[500] and r.usable
    assert ident.identify([r]).confidence == "high"


def test_blank_lines_at_the_end(text):
    assert data.read(text + "\n\n").status == "ok"


@pytest.mark.parametrize("segments", [[], [{}], [1], "x", [{"label": "hold", "kind": "power", "from": "0", "to": 1}]])
def test_broken_segments(text, segments):
    first, rest = text.split("\n", 1)
    head = json.loads(first.lstrip("# "))
    with pytest.raises(ValueError, match="segment"):
        data.read("#" + json.dumps({**head, "segments": segments}) + "\n" + rest)


def test_segment_that_is_not_in_the_header(text):
    first, rest = text.split("\n", 1)
    head = json.loads(first.lstrip("# "))
    with pytest.raises(ValueError, match="not in the header"):
        data.read("#" + json.dumps({**head, "segments": head["segments"][:2]}) + "\n" + rest)


def test_hub_overflow_is_found(text):
    r = data.read(edit(text, lambda rows: [x[:4] + [str(float(x[4]) * 0.5)] + x[5:] for x in rows]))
    assert any("position source" in i.text for i in r.issues)


def tuned():
    c = config.new("gobilda-5203-6000", 1.0, 5000)
    return config.merge(c, {"gains": {"kP": 0.0025}, "feedforward": {"kS": 0.03, "kV": 1.95e-4}, "voltage": {"exponent": 1.0}})


def test_shots_are_counted():
    seg = [dict(label="shoot", kind="velocity", **{"from": 3000.0, "to": 3000.0}, s=20.0)]
    shots = [(4.0 + 1.5 * i, 0.10) for i in range(8)]
    r = data.read(record(Truth(), seg, tuned(), plan="shoot", shots=shots))
    s = evaluate.shooting(r)[0]
    assert s["shots"] == 8
    assert s["drop"] == pytest.approx(0.10, abs=0.025)
    assert 0.05 < s["recovery"] < 0.6


def test_moments_of_a_shot_run():
    seg = [dict(label="shoot", kind="velocity", **{"from": 2500.0, "to": 2500.0}, s=8.0)]
    m = evaluate.moments(data.read(record(Truth(), seg, tuned(), plan="shoot", shots=[(4.0, 0.10), (6.0, 0.10)])))
    assert [n for _, n in m] == ["at speed", "shot", "recovered", "shot", "recovered"]
    assert m[1][0] == pytest.approx(4.0, abs=0.1) and m[3][0] == pytest.approx(6.0, abs=0.1)


def test_shots_without_the_mark_column():
    seg = [dict(label="shoot", kind="velocity", **{"from": 2500.0, "to": 2500.0}, s=8.0)]
    text = record(Truth(), seg, tuned(), plan="shoot", shots=[(4.0, 0.10)])
    head, names, rest = text.split("\n", 2)
    s = evaluate.shooting(data.read("\n".join([head, names.replace("mark", "other"), rest])))[0]
    assert s["shots"] == 1 and s["marked"] == 0


def test_power_test_has_no_moments():
    assert evaluate.moments(data.read(record(Truth()))) == []


def test_no_shots_no_detections():
    for rpm in (2000.0, 3000.0, 4000.0):
        seg = [dict(label="shoot", kind="velocity", **{"from": rpm, "to": rpm}, s=20.0)]
        assert evaluate.shooting(data.read(record(Truth(), seg, tuned(), plan="shoot")))[0]["shots"] == 0


def test_measured_steps_have_real_values():
    r = data.read(record(Truth(), steps(2500, 3500, 1500), tuned(), plan="validate"))
    m = evaluate.measured(r)
    assert m["simulated"] and [x["rpm"] for x in m["steps"]][:2] == [2500, 3500]
    assert all(0 < x["oscillation"] < 0.02 for x in m["steps"][:2])
    biased = config.merge(tuned(), {"gains": {"kP": 0.0005}, "feedforward": {"kS": 0.0}})
    b = evaluate.measured(data.read(record(Truth(), steps(2500), biased, plan="validate")))
    assert b["steps"][0]["steady_error"] > 0.007


def test_rise_time_comes_from_the_encoder():
    r = data.read(record(Truth(), steps(3000, 3060, 2000, s=4.0), tuned(), plan="validate"))
    m = evaluate.measured(r, ident.identify([data.read(record(Truth()))]))
    assert all(x["overshoot"] < 0.01 for x in m["steps"][:2])
    near = next(x for x in m["steps"] if x["rpm"] == 3060)
    assert near["rise_total"] == 0 and near["rise"] == 0
    speed = r.velocity(0.06)
    first = r.rows(0)
    at = first[0] + int((r.t[first] - r.t[first[0]] < m["steps"][0]["rise_total"]).sum())
    assert speed[at] == pytest.approx(0.97 * 3000, rel=0.02)


def test_config_checks():
    for bad in ({"schema": 2}, {"limits": {"maxPower": 1.5}}, {"gains": {"kP": -1.0}}, {"gains": {"kP": float("nan")}},
                {"lut": {"rpm": [2, 1], "power": [0, 1]}}, {"feedforward": {"mode": "lut"}}, {"motor": {"ticksPerRev": 8192.0}}):
        with pytest.raises(ValueError):
            config.check(bad)
    c = config.new("rev-hd-hex-6000", 1.0, encoder_ticks=8192, encoder_on_flywheel=True)
    assert c["filter"]["source"] == "position"
    assert np.isclose(config.tps_per_rpm(c), 8192 / 60)
