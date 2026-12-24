# Compares optimizers, controllers and gain scheduling. All results are simulated. Usage: python bench/optimizers.py [part]
import sys
import time
from pathlib import Path

import cma
import numpy as np
from scipy.optimize import differential_evolution, minimize

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))
from plant import Truth, record

from flywheel_tuner import config, data, ident, optimize

SPEEDS = [2000, 2800, 3600, 4400]


def setup(truth=None):
    m = ident.identify([data.read(record(truth or Truth()))])
    return m, optimize.with_feedforward(config.new("gobilda-5203-6000", 1.0, 5000), m)


def algorithms(budget=2000, seeds=5):
    m, c = setup()
    names = optimize.parse_params(optimize.DEFAULT_CUSTOM)
    lanes = optimize.build_lanes(m, c, SPEEDS, optimize.cases())
    start = optimize.starting_point(m, c)
    box = optimize._space(names, m, c, start)
    lo, span = box[:, 0], np.ptp(box, axis=1)
    w = optimize.make_weights()
    d = len(names)

    def f(z):
        z = np.clip(np.atleast_2d(z), 0, 1)
        return optimize.evaluate([optimize._apply(names, lo + q * span, c) for q in z], lanes, w)[0]

    f(np.full(d, 0.5))
    unit = [(0, 1)] * d

    def de(s):
        return differential_evolution(lambda x: f(x.T), unit, popsize=10, maxiter=budget // (10 * d) - 1, tol=0, vectorized=True,
                                      updating="deferred", polish=False, rng=s).fun

    def de_nm(s):
        r = differential_evolution(lambda x: f(x.T), unit, popsize=10, maxiter=int(0.8 * budget) // (10 * d) - 1, tol=0, vectorized=True,
                                   updating="deferred", polish=False, rng=s)
        return min(r.fun, minimize(lambda z: float(f(z)[0]), r.x, method="Nelder-Mead", options={"maxfev": budget // 5}).fun)

    def cmaes(s):
        e = cma.CMAEvolutionStrategy(np.full(d, 0.5), 0.3, {"bounds": [0, 1], "seed": s + 1, "verbose": -9, "maxfevals": budget})
        while not e.stop():
            x = e.ask()
            e.tell(x, f(np.array(x)).tolist())
        return e.result.fbest

    def nm(s):
        r, best, used = np.random.default_rng(s), 9e9, 0
        while used < budget:
            q = minimize(lambda z: float(f(z)[0]), r.uniform(0, 1, d), method="Nelder-Mead", options={"maxfev": min(400, budget - used)})
            best, used = min(best, q.fun), used + q.nfev
        return best

    def rand(s):
        return f(np.random.default_rng(s).uniform(0, 1, (budget, d))).min()

    print(f"{budget} evaluations, {seeds} seeds. Lower is better.")
    for label, fn in (("differential evolution", de), ("DE + Nelder-Mead", de_nm), ("CMA-ES", cmaes), ("Nelder-Mead restarts", nm), ("random search", rand)):
        t = time.time()
        v = [fn(s) for s in range(seeds)]
        print(f"{label:<24} median {np.median(v):.4f}   worst {max(v):.4f}   {(time.time() - t) / seeds:.1f} s", flush=True)


def scheduling():
    m, c = setup()
    one = optimize.optimize(m, c, SPEEDS)["config"]
    print("score at each speed: one set of gains / gains for this speed only")
    for s in SPEEDS:
        own = optimize.optimize(m, c, [s])["config"]
        a, b = optimize.robustness(m, [one, own], [s])
        print(f"{s} RPM   {a['score']:.3f} / {b['score']:.3f}   recovery {a['median']['recovery']:.3f} / {b['median']['recovery']:.3f} s", flush=True)


def controllers():
    # The hand-tuned reference: kP is increased until ripple starts, then divided by two. Feedforward is kV = 1 / free speed.
    m, c = setup()
    best = optimize.optimize(m, c, SPEEDS)["config"]
    hub_only = optimize.optimize(m, config.merge(c, {"filter": {"source": "hub"}}), SPEEDS, params="pd,i,velocity_tau,derivative_tau")["config"]
    hub = optimize.optimize(m, {**c, "controller": "hub"}, SPEEDS)["config"]
    hand = config.merge(c, {"feedforward": {"kS": 0.0, "kV": 1 / 6000}, "voltage": {"exponent": 0.0}})
    kp = 0.0002
    while kp < 0.05:
        t = config.merge(hand, {"gains": {"kP": kp}})
        if optimize.robustness(m, [t], [3600], count=5)[0]["median"]["oscillation"] > 0.004:
            break
        kp *= 1.15
    hand["gains"]["kP"] = kp / 2
    sdk = config.merge(c, {"controller": "hub"})
    f = 32767 / (6000 * 28 / 60)
    sdk["hub"] = {"p": 0.1 * f, "i": 0.01 * f, "d": 0.0, "f": f}
    rows = {"tuned custom": best, "tuned custom, hub velocity": hub_only, "tuned hub PIDF": hub, "simple hand tune": hand, "common hub formula": sdk}
    print("controller                    score   failed  recovery  settle  overshoot  steady error")
    for n, z in zip(rows, optimize.robustness(m, list(rows.values()), SPEEDS)):
        q = z["median"]
        print(f"{n:<28} {z['score']:6.3f}  {z['fail_share']:6.0%}  {q['recovery']:6.3f} s  {q['settle']:5.2f} s  {q['overshoot']:8.2%}  {q['steady_error']:8.2%}")


if __name__ == "__main__":
    parts = {"algorithms": algorithms, "scheduling": scheduling, "controllers": controllers}
    for p in sys.argv[1:] or parts:
        print(f"== {p}")
        parts[p]()
