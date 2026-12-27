import numpy as np
import pytest
from plant import Truth, record

from mosso import config, data, feedforward, ident, lut, pipeline

CASES = {
    "gobilda": (Truth(), config.new("gobilda-5203-6000", 1.0, 5000)),
    "heavy": (Truth(inertia=8e-4), config.new("gobilda-5203-6000", 1.0, 5000)),
    "light": (Truth(inertia=1.2e-4, static_nm=0.003), config.new("gobilda-5203-6000", 1.0, 5000)),
    "rev": (Truth(free_rpm=5800, stall_nm=0.105, stall_amps=8.5), config.new("rev-hd-hex-6000", 1.0, 4500)),
    "high friction": (Truth(static_nm=0.015, viscous=2e-5), config.new("gobilda-5203-6000", 1.0, 4200)),
    "low battery": (Truth(volts=11.7), config.new("gobilda-5203-6000", 1.0, 4500)),
    # geared up 1.5:1. the truth is given at the flywheel.
    "geared": (Truth(free_rpm=8250, stall_nm=0.096, inertia=1.5e-4, static_nm=0.004), config.new("gobilda-5203-6000", 1.5, 6500)),
}


@pytest.mark.parametrize("name", CASES)
def test_recovers_known_plants(name):
    truth, c = CASES[name]
    m = ident.identify([data.read(record(truth, c=c))])
    p = m.plant
    assert p.a == pytest.approx(truth.a, rel=0.04)
    assert p.ke == pytest.approx(truth.ke, rel=0.02)
    assert p.friction(3000) == pytest.approx(truth.friction_rpm(3000), rel=0.12)
    assert p.brake == pytest.approx(truth.brake, abs=0.1)
    assert m.holdout_pct < 1.0
    assert m.confidence == "high"


def test_bad_model_reduces_confidence():
    # belt slip limits the torque, so the first-order equation is wrong.
    m = ident.identify([data.read(record(Truth(slip_nm=0.045)))])
    assert m.confidence != "high"
    assert m.warnings


def test_small_unmodelled_effects_are_tolerated():
    m = ident.identify([data.read(record(Truth(deadband=0.02, heating=1e-5, wobble=0.004), jitter=0.0005))])
    assert m.holdout_pct < 2.5


def test_irregular_loops():
    m = ident.identify([data.read(record(Truth(), loop=(0.004, 0.035)))])
    assert m.plant.a == pytest.approx(Truth().a, rel=0.05)


def test_jitter_estimate():
    low = ident.identify([data.read(record(Truth(), jitter=0.0))]).jitter
    high = ident.identify([data.read(record(Truth(), jitter=0.001))]).jitter
    assert low < 0.0004
    assert high == pytest.approx(0.001, rel=0.5)


@pytest.mark.parametrize("inertia", [3e-4, 9e-4])
@pytest.mark.parametrize("seed", range(4))
def test_regression_matches_physics(inertia, seed):
    truth = Truth(drag=0.0, inertia=inertia)
    f = feedforward.regress([data.read(record(truth, seed=seed))])
    fr0, fr1 = truth.friction_rpm(0), truth.friction_rpm(3000)
    kA, kV = 1 / truth.a / 12, (truth.ke + (fr1 - fr0) / 3000 / truth.a) / 12
    for k, true in (("kA", kA), ("kV", kV)):
        low, high = f.ci[k]
        assert low < true < high and high - low < 0.2 * true


def test_steady_points_and_operating_line():
    truth = Truth()
    pts = feedforward.steady([data.read(record(truth))], 12.0, 1.0)
    for p in pts:
        need = (truth.ke * p["rpm"] + truth.friction_rpm(p["rpm"]) / truth.a) / 12
        assert p["power"] == pytest.approx(need, abs=0.01)
    kS, kV = feedforward.operating_line(pts)
    assert max(abs(kS + kV * p["rpm"] - p["power"]) for p in pts) < 0.01


def test_voltage_exponent_needs_a_real_range():
    one = [data.read(record(Truth(volts=v), seed=i)) for i, v in enumerate((12.7, 12.7))]
    assert feedforward.voltage_exponent(one)["exponent"] is None
    many = [data.read(record(Truth(volts=v), seed=i)) for i, v in enumerate((11.8, 12.6, 13.4))]
    v = feedforward.voltage_exponent(many)
    assert v["exponent"] == pytest.approx(1, abs=0.12)
    assert pipeline.characterize(many)["voltage"]["used"] == v["exponent"]
    assert pipeline.characterize(many, voltage="off")["voltage"]["used"] == 0


def points(f, xs, noise=0.0, seed=0):
    r = np.random.default_rng(seed)
    return [{"rpm": float(x), "power": float(f(x) + r.normal(0, noise)), "sem": max(noise, 0.001)} for x in xs]


def test_lut_follows_a_curve():
    def f(x):
        return 0.03 + 1.7e-4 * x + 6e-9 * x * x

    pts = points(f, np.linspace(1000, 4500, 12), 0.002)
    line = feedforward.operating_line([{**p} for p in pts])
    t = lut.build(pts, line, 1000, 4500, 10)
    assert t["worth_it"]
    assert np.abs(np.array(t["power"]) - f(np.array(t["rpm"]))).max() < 0.006


def test_lut_does_not_follow_noise_and_gaps():
    pts = points(lambda x: 0.02 + 1.9e-4 * x, [1000, 1200, 1300, 3900, 4100, 4500], 0.004, 3)
    line = feedforward.operating_line(pts)
    t = lut.build(pts, line, 1000, 4500, 12)
    assert not t["worth_it"]
    assert np.abs(t["correction"]).max() < 0.012
    assert any(2000 < s < 3300 for s in lut.next_speeds(pts, 1000, 4500))
    with pytest.raises(ValueError):
        lut.build(pts[:2], line, 1000, 4500)


def test_lut_power_never_goes_down():
    pts = points(lambda x: 0.2 + 5e-5 * x + 0.05 * np.sin(x / 400), np.linspace(1000, 4500, 24))
    t = lut.build(pts, feedforward.operating_line(pts), 1000, 4500, 16)
    assert np.all(np.diff(t["power"]) >= 0)


def test_isotonic():
    assert lut.isotonic([1, 3, 2, 4], [1, 1, 1, 1]).tolist() == [1, 2.5, 2.5, 4]


@pytest.mark.parametrize("said", [2500, 15000])
def test_wrong_top_speed_in_the_setup_does_not_change_the_model(said):
    run = data.read(record(Truth()))
    run.config["motor"]["freeRpm"] = said
    m = ident.identify([run])
    assert m.confidence == "high" and m.plant.ke == pytest.approx(Truth().ke, rel=0.02)
    assert any("motor top speed" in w for w in m.warnings)
