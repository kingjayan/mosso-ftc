# Writes testdata/parity.json. The Java and Python tests both use this file.
import json
from pathlib import Path

import numpy as np

from mosso import config, sim

OUT = Path(__file__).parents[2] / "testdata" / "parity.json"

LUT = {"rpm": [1000, 2500, 5000], "power": [0.22, 0.50, 0.97]}
FIX = {"rpm": [1000, 2500, 5000], "power": [0.01, -0.01, 0.02]}
CASES = {
    "pid": dict(gains=dict(kP=0.002, kI=0.004, kD=3e-5, iZone=300.0, iMax=0.1), feedforward=dict(kS=0.02, kV=1.9e-4)),
    "lut": dict(gains=dict(kP=0.001), feedforward=dict(mode="lut"), lut=LUT, voltage=dict(exponent=1.0)),
    "lut correction": dict(gains=dict(kP=0.003, kD=1e-4), feedforward=dict(mode="regression_lut", kS=0.02, kV=1.9e-4), lut=FIX,
                           voltage=dict(exponent=0.8), filter=dict(velocityTauS=0.02, derivativeTauS=0.03)),
    "profile": dict(gains=dict(kP=0.002, kI=0.002, iMax=0.05), feedforward=dict(kS=0.02, kV=1.9e-4, kA=2e-4, maxAccel=3000.0)),
    "position": dict(gains=dict(kP=0.002, kD=5e-5), feedforward=dict(kS=0.02, kV=1.9e-4), limits=dict(minPower=-0.2, maxPower=0.9),
                     filter=dict(source="position", windowS=0.035, velocityTauS=0.01)),
}


def run(c, t, ticks, hub, volts, goals):
    k, (lx, ly), s = sim.pack(c), sim.lut_arrays(c), sim.new_state()
    out = []
    for i in range(len(t)):
        tps = sim.window_velocity(t, ticks, i, k[sim.WINDOW]) if k[sim.SOURCE] else hub[i]
        out.append(sim.controller_step(s, k, lx, ly, t[i], tps / k[sim.TPS], volts[i], goals[i]))
    return np.array(out)


def main():
    rng = np.random.default_rng(5)
    n = 400
    dt = rng.uniform(0.004, 0.02, n)
    dt[200] = 0.4
    t = np.cumsum(dt).round(6)
    speed = 3000 * (1 - np.exp(-t / 0.8)) + 60 * np.sin(9 * t)
    ticks = np.floor(np.cumsum(speed * dt) * 28 / 60)
    hub = np.round(speed * 28 / 60 / 20) * 20
    volts = (12.6 - 0.5 * np.exp(-t) + rng.normal(0, 0.05, n)).round(4)
    goals = np.where(t < 1.5, 3000.0, np.where(t < 3, 3400.0, 2600.0))
    cases = []
    for name, sections in CASES.items():
        c = config.check(config.merge(config.DEFAULT, sections))
        cases.append({"name": name, "config": c, "expected": run(c, t, ticks, hub, volts, goals).round(9).tolist()})
    jam = np.where((t > 0.5) & (t < 2.2), 0.0, hub)
    stuck = np.where(t < 1.7, 0.0, hub)
    fast = np.where((t > 1.0) & (t < 1.2), 6300 * 28 / 60, hub)
    for name, speed, kind in (("jam at speed", jam, "custom"), ("jam at speed, hub", jam, "hub"), ("jam at start", stuck, "custom"), ("jam at start, hub", stuck, "hub"), ("overspeed", fast, "custom")):
        # Low gains, so only the hub check can find the jam in hub mode.
        c = config.check(config.merge(config.DEFAULT, {"controller": kind, "gains": {"kP": 5e-5 if kind == "hub" else 0.002}, "feedforward": {"kV": 3e-5 if kind == "hub" else 1.9e-4}}))
        cases.append({"name": name, "config": c, "hub": speed.tolist(), "expected": run(c, t, ticks, speed, volts, goals).round(9).tolist()})
    data = {"t": t.tolist(), "ticks": ticks.tolist(), "hub": hub.tolist(), "volts": volts.tolist(), "goals": goals.tolist(), "cases": cases}
    OUT.write_text(json.dumps(data) + "\n", "utf-8")


if __name__ == "__main__":
    main()
