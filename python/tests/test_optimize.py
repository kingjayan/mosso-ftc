import json
from pathlib import Path

import make_parity
import numpy as np
import pytest
from plant import Truth, record, steps

from mosso import config, data, evaluate, ident, optimize, pipeline, sim
from mosso.store import Store, compare

BASE = config.new("gobilda-5203-6000", 1.0, 5000)


@pytest.fixture(scope="module")
def log():
    return record(Truth())


@pytest.fixture(scope="module")
def model(log):
    return ident.identify([data.read(log)])


@pytest.fixture(scope="module")
def tuned(model):
    c = optimize.with_feedforward(BASE, model)
    return optimize.optimize(model, c, [2000, 3000, 4000], effort="quick")


def test_parity_file_is_current():
    d = json.loads((Path(__file__).parents[2] / "testdata" / "parity.json").read_text())
    t, ticks, hub, volts, goals = (np.array(d[k]) for k in ("t", "ticks", "hub", "volts", "goals"))
    for case in d["cases"]:
        assert make_parity.run(config.check(case["config"]), t, ticks, np.array(case.get("hub", hub)), volts, goals) == pytest.approx(case["expected"], abs=1e-7)


def test_simulation_matches_reference_plant(model, tuned):
    # the reference plant is separate code with a smaller time step.
    run = data.read(record(Truth(), steps(2500, 3500), tuned["config"], plan="validate"))
    assert evaluate.prediction(run, model)["rms_pct"] < 1.5


def test_optimizer_improves_the_start(tuned, model):
    start, best = optimize.robustness(model, [tuned["start"], tuned["config"]], [2000, 3000, 4000])
    assert best["score"] < 0.5 * start["score"]
    assert best["fail_share"] == 0
    assert not tuned["at_limit"]
    h = tuned["history"]
    assert all(b <= a + 1e-9 for a, b in zip(h, h[1:]))


def test_optimizer_is_reproducible_and_seed_stable(model, tuned):
    c = optimize.with_feedforward(BASE, model)
    again = optimize.optimize(model, c, [2000, 3000, 4000], effort="quick")
    assert again["config"] == tuned["config"]
    other = optimize.optimize(model, c, [2000, 3000, 4000], effort="quick", seed=7)
    a, b = optimize.robustness(model, [tuned["config"], other["config"]], [2000, 3000, 4000])
    assert b["score"] == pytest.approx(a["score"], rel=0.25)


@pytest.mark.parametrize("truth", [
    Truth(deadband=0.02, heating=1e-5, wobble=0.004), Truth(inertia=8e-4), Truth(volts=11.8, static_nm=0.01), Truth(inertia=1.2e-4),
], ids=["not ideal", "heavy", "weak battery", "light"])
def test_tuned_controller_works_on_the_reference_plant(truth, tmp_path):
    raw = tmp_path / "a.csv"
    raw.write_text(record(truth, c=config.new("gobilda-5203-6000", 1.0, 4400)))
    r = pipeline.tune(Store(tmp_path / "runs"), [raw], speeds=[2000, 3000, 3800], effort="quick")
    run = data.read(record(truth, steps(2000, 3000, 3800, s=5.0), r["config"], plan="validate", seed=9, jitter=0.0004))
    m = evaluate.measured(run, ident.Model.load(r["model"]))
    assert len(m["steps"]) == 3
    for s in m["steps"]:
        assert s["overshoot"] < 0.03
        assert s["steady_error"] < 0.012
        assert s["oscillation"] < 0.015


def test_only_selected_parameters_change(model):
    c = config.merge(optimize.with_feedforward(BASE, model), {"gains": {"kP": 0.002, "kI": 0.001, "kD": 1e-5, "iZone": 200.0}})
    r = optimize.optimize(model, c, [3000], params="kP", effort="quick")["config"]
    assert r["gains"]["kP"] != c["gains"]["kP"]
    r["gains"]["kP"] = c["gains"]["kP"]
    assert r == c
    f = optimize.optimize(model, c, [3000], params="filter", effort="quick")["config"]
    assert f["gains"] == c["gains"] and f["filter"] != c["filter"]
    with pytest.raises(ValueError):
        optimize.parse_params("kQ")
    with pytest.raises(ValueError):
        optimize.optimize(model, c, [3000], params="hub")


def test_hub_controller(model):
    c = optimize.with_feedforward({**BASE, "controller": "hub"}, model)
    o = optimize.optimize(model, c, [2000, 3000, 4000], effort="quick")
    a, b = optimize.robustness(model, [o["start"], o["config"]], [2000, 3000, 4000])
    assert b["score"] < a["score"] and b["fail_share"] < 0.05
    assert o["config"]["gains"] == c["gains"]


def test_unreachable_speed_is_an_error(model):
    c = optimize.with_feedforward({**BASE, "limits": {**BASE["limits"], "maxPower": 0.4}}, model)
    with pytest.raises(ValueError, match="reserve"):
        optimize.optimize(model, c, [4500], effort="quick")


def test_speeds_the_motor_cannot_hold(model, tmp_path, log):
    c = config.new("gobilda-5203-6000", 1.0, 9000)
    top = optimize.fastest(model, c)
    assert 4000 < top < 5500 and max(optimize.default_speeds(model, c)) <= top
    (tmp_path / "a.csv").write_text(log)
    r = pipeline.tune(Store(tmp_path / "runs"), [tmp_path / "a.csv"], base=c, speeds=[3000, 5900], effort="quick", presets=("balanced",))
    assert "cannot hold 5900 RPM" in " ".join(r["warnings"])


@pytest.mark.parametrize("value", ["inf", "nan", "-1"])
def test_wrong_weights(value):
    with pytest.raises(ValueError):
        optimize.make_weights("balanced", {"recovery": float(value)})


def test_one_bad_speed_cannot_hide():
    good, uneven = np.full((1, 12), 0.5), np.array([[0.1] * 10 + [2.0] * 2])
    assert optimize.aggregate(uneven)[0] > optimize.aggregate(good)[0]


def test_unstable_gain_gets_a_bad_score(model, tuned):
    wild = config.merge(tuned["config"], {"gains": {"kP": 0.05}, "filter": {"velocityTauS": 0.0}})
    a, b = optimize.robustness(model, [tuned["config"], wild], [3000])
    assert b["score"] > 4 * a["score"]


def test_command_delay_longer_than_a_loop():
    p = sim.Plant(400, 12 / 5500, 100, 0.01, 1e-6, delay=0.015).vec()
    c = config.merge(BASE, {"feedforward": {"kV": 2e-4}})
    n, z = 100, np.zeros(100)
    r = sim.simulate(sim.pack(c), *sim.lut_arrays(c), p, 12.0, 0.0, np.full(n, 0.01), np.full(n, 3000.0), z, z, z, 0.0)
    assert r[1, 3] == 0 and r[3, 3] > 0 and r[-1, 1] > 1000


def test_full_cycle(tmp_path, log):
    store = Store(tmp_path / "runs")
    raw = tmp_path / "first.csv"
    raw.write_text(log)
    r = pipeline.tune(store, [raw], speeds=[2500, 3500], effort="quick", presets=("balanced", "smooth"))
    assert r["measured"] is None and "SIMULATION ONLY" in store.file(r["id"], "report.txt").read_text()
    v = tmp_path / "v.csv"
    v.write_text(record(Truth(), steps(2500, 3500), r["config"], plan="validate"))
    r = pipeline.validate(store, r["id"], [v])
    report = store.file(r["id"], "report.txt").read_text()
    assert "SIMULATED ROBOT" in report and "PHYSICAL" not in report.replace("No physical", "")
    shoot = tmp_path / "s.csv"
    seg = [dict(label="shoot", kind="velocity", **{"from": 3000.0, "to": 3000.0}, s=14.0)]
    shoot.write_text(record(Truth(), seg, r["config"], plan="shoot", shots=[(4 + 1.5 * i, 0.15) for i in range(6)]))
    r = pipeline.validate(store, r["id"], [shoot])
    assert any("shot drop" in w for w in r["warnings"])
    chosen = r["candidates"][r["chosen"]]["name"]
    new = pipeline.refine(store, r["id"], feedback=[{"candidate": chosen, "tags": ["noisy"], "reject": True}])
    assert new["shot_drop"]["source"].startswith("measured") and new["shot_drop"]["value"] == pytest.approx(0.15, abs=0.03)
    assert new["candidates"][new["chosen"]]["name"] != chosen
    assert new["weights"]["effort"] > r["weights"]["effort"]
    assert new["config"]["feedforward"]["kV"] == pytest.approx(r["config"]["feedforward"]["kV"], rel=0.02)
    c = compare([store.load(r["id"]), store.load(new["id"])])
    assert not c["same_conditions"]
    with pytest.raises(ValueError):
        store.load("../x")
    other = tmp_path / "o.csv"
    other.write_text(record(Truth(), steps(2500), config.merge(r["config"], {"gains": {"kP": 0.001}}), plan="validate"))
    with pytest.raises(ValueError, match="gains"):
        pipeline.validate(store, r["id"], [other])


def test_feedback_has_a_limit():
    w = optimize.make_weights()
    f = pipeline.feedback_weights(w, [{"tags": ["slow"]}] * 20)
    assert f["recovery"] == 3 * w["recovery"]


def test_one_noise_peak_does_not_change_the_recovery():
    t = np.arange(0, 6, 0.01)
    w = np.where(t < 1, 3000 * t, 3000.0)
    w[(t >= 3) & (t < 3.2)] = 2700
    z = np.zeros(1)

    def score():
        return sim.measure(t, w, np.zeros(len(t)), 3000.0, 0.012, np.array([2.999]), 0.0, z, z, True)

    clean = score()
    assert clean[sim.M_RECOVER] == pytest.approx(0.2, abs=0.02) and clean[sim.M_SETTLE] == pytest.approx(0.99, abs=0.02)
    w[[180, 500]] = 3040
    assert score()[sim.M_RECOVER] == clean[sim.M_RECOVER] and score()[sim.M_SETTLE] == clean[sim.M_SETTLE]
