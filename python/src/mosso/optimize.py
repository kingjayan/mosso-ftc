import math
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import differential_evolution, minimize

from . import sim
from .config import check, merge, tps_per_rpm

WEIGHTS = {"rise": 1.0, "settle": 2.0, "overshoot": 1.5, "steady_error": 2.0, "oscillation": 1.5, "recovery": 3.0,
           "dip": 0.5, "effort": 1.0, "power": 0.0}
PRESETS = {
    "balanced": {},
    "fast": {"recovery": 6.0, "settle": 3.0, "effort": 0.4, "oscillation": 1.0},
    "smooth": {"effort": 3.0, "oscillation": 3.0, "overshoot": 3.0, "recovery": 1.5},
}
GROUPS = {
    "pd": ["kP", "kD"], "i": ["kI"], "filter": ["source", "window", "velocity_tau", "derivative_tau"],
    "ff": ["kS", "kV"], "profile": ["kA", "max_accel"], "hub": ["hub_p", "hub_i", "hub_d"], "hub_f": ["hub_f"],
}
DEFAULT_CUSTOM = "pd,i,filter"
DEFAULT_HUB = "hub"
EFFORT = {"quick": (8, 25), "normal": (12, 60), "thorough": (18, 150)}
SHOT_DROP = 0.10


def parse_params(text):
    known = {n for g in GROUPS.values() for n in g}
    out = []
    for w in (x.strip() for x in text.split(",")):
        names = GROUPS.get(w) or ([w] if w in known else None)
        if names is None:
            raise ValueError(f"parameter {w} is not known. Use: {', '.join(list(GROUPS) + sorted(known))}")
        out += [n for n in names if n not in out]
    return out


def make_weights(preset="balanced", extra=None):
    if preset not in PRESETS:
        raise ValueError(f"preset {preset} is not known. Use: {', '.join(PRESETS)}")
    w = {**WEIGHTS, **PRESETS[preset], **(extra or {})}
    for k, v in w.items():
        if k not in WEIGHTS:
            raise ValueError(f"weight {k} is not known. Use: {', '.join(WEIGHTS)}")
        if not 0 <= v < math.inf:
            raise ValueError(f"weight {k} must be a finite number, 0 or more")
    if not sum(w.values()) > 0:
        raise ValueError("one weight must be more than 0")
    return w


@dataclass
class Lanes:
    names: list
    plants: np.ndarray
    voc: np.ndarray
    w0: np.ndarray
    goals: np.ndarray
    dts: np.ndarray
    shots: np.ndarray
    shot_t: np.ndarray
    jitter: np.ndarray
    vnoise: np.ndarray
    phase: np.ndarray
    limit_rise: np.ndarray
    limit_recover: np.ndarray
    limit_dip: np.ndarray
    band: np.ndarray

    def args(self):
        return (self.plants, self.voc, self.w0, self.goals, self.dts, self.shots, self.shot_t, self.jitter, self.vnoise,
                self.phase, self.limit_rise, self.limit_recover, self.limit_dip, self.band)


def _case(name, volts=12.6, start=0.0, a=1.0, friction=1.0, delay=0.0, jitter=1.0, cycle=0.05, loop=1.0):
    return dict(name=name, volts=volts, start=start, a=a, friction=friction, delay=delay, jitter=jitter, cycle=cycle, loop=loop)


def cases(spread=1.0):
    s = 0.1 * spread
    return [
        _case("nominal"),
        _case("low battery, heavy", volts=11.8, a=1 - s),
        _case("full battery, light", volts=13.4, a=1 + s, cycle=0.02),
        _case("more friction", volts=12.2, start=0.6, friction=1 + 6 * s),
        _case("less friction, noise", start=0.5, friction=1 - 3 * s, jitter=2.0),
        _case("from higher speed", start=1.25),
        _case("stability reserve", a=1.4, delay=0.008),
        # match code has more work in the loop than the tuner.
        _case("slow match loop", a=1 + s, delay=0.005, jitter=2.0, loop=2.0),
    ]


def random_cases(count, spread, rng):
    s = 0.1 * spread
    return [_case(f"random {i}", rng.uniform(11.6, 13.6), rng.choice([0, 0.5, 0.8, 1.2]), 1 + s * rng.normal(),
                  max(0.3, 1 + 3 * s * rng.normal()), rng.uniform(0, 0.006), rng.uniform(0.5, 2.0),
                  rng.choice([0.02, 0.05]), rng.uniform(0.8, 2.0)) for i in range(count)]


def can_hold(plant, rpm, umax, volts=12.6):
    # 7 % of the power is the reserve for corrections.
    return plant.steady_volts(rpm) <= 0.93 * umax * volts


def fastest(model, c):
    top = c["limits"]["maxRpm"]
    return max((r for r in np.linspace(0, top, 501) if can_hold(model.plant, r, c["limits"]["maxPower"])), default=0.0)


def build_lanes(model, c, speeds, case_list, drop=SHOT_DROP, seed=0):
    rng = np.random.default_rng(seed)
    top, umax = c["limits"]["maxRpm"], c["limits"]["maxPower"]
    rows = []
    for r in speeds:
        for k in case_list:
            if k["start"] > 1 and k["start"] * r > top:
                continue
            base = model.plant
            p = replace(base, a=base.a * k["a"], c0=base.c0 * k["friction"], c1=base.c1 * k["friction"],
                        c2=base.c2 * k["friction"], delay=base.delay + k["delay"], hub_cycle=k["cycle"]).vec()
            volts = k["volts"]
            if not can_hold(model.plant, r, umax, volts):
                continue
            w0 = k["start"] * r
            band = max(0.012, 30 / r)
            rise = sim.best_time(p, volts, umax, w0, (0.97 if w0 < r else 1.03) * r)
            rows.append((f"{r:.0f} RPM, {k['name']}", p, volts, w0, float(r), rise, band, k["jitter"], k["loop"]))
    if not rows:
        raise ValueError(f"the motor cannot hold the target speeds with a reserve. It holds up to {fastest(model, c):.0f} RPM. Use lower speeds")
    spin = max(x[5] for x in rows) + 1.4
    loops = np.array(model.loops)
    losses = drop * rng.uniform(0.8, 1.2, (len(rows), 3))
    limits = np.array([[sim.best_shot(x[1], x[2], umax, x[4], (1 - x[6]) * x[4], v) for v in row] for x, row in zip(rows, losses)])
    gap = limits[:, :, 0].max() + 0.7
    slow = np.array([x[8] for x in rows])
    n = int((spin + 3 * gap) / loops.mean() / slow.min()) + 5
    m = len(rows)
    dts = rng.choice(loops, (m, n)) * slow[:, None]
    t = np.cumsum(dts, axis=1) - dts
    shots, shot_t = np.zeros((m, n)), np.zeros((m, 3))
    for q in range(m):
        for j in range(3):
            i = min(n - 1, int(np.searchsorted(t[q], spin + j * gap + rng.uniform(0, 0.05))))
            shots[q, i] = losses[q, j]
            # the simulator time has rounding errors, so put the event a little before its row.
            shot_t[q, j] = t[q, i] - 1e-4
    return Lanes([x[0] for x in rows], np.array([x[1] for x in rows]), np.array([x[2] for x in rows]),
                 np.array([x[3] for x in rows]), np.array([x[4] for x in rows]), dts, shots, shot_t,
                 rng.normal(0, 1, (m, n)) * model.jitter * np.array([x[7] for x in rows])[:, None],
                 rng.normal(0, 0.03, (m, n)), rng.uniform(0, 1, m), np.array([x[5] for x in rows]), limits[:, :, 0],
                 limits[:, :, 1], np.array([x[6] for x in rows]))


def aggregate(costs):
    # half mean, half worst quarter. one bad speed cannot hide behind good speeds.
    k = max(1, costs.shape[1] // 4)
    return 0.5 * costs.mean(axis=1) + 0.5 * np.sort(costs, axis=1)[:, -k:].mean(axis=1)


def evaluate(configs, lanes, weights):
    ks = np.array([sim.pack(c) for c in configs])
    luts = [sim.lut_arrays(c) for c in configs]
    size = max(len(x) for x, _ in luts)
    lx, ly = np.zeros((len(ks), size)), np.zeros((len(ks), size))
    for i, (x, y) in enumerate(luts):
        pad = size - len(x)
        lx[i] = np.concatenate([x, x[-1] + 1.0 + np.arange(pad)])
        ly[i] = np.concatenate([y, np.full(pad, y[-1])])
    w = np.array([weights[n] for n in sim.METRICS])
    costs, raw = sim.score_batch(ks, lx, ly, *lanes.args(), w, sim.SCALES)
    return aggregate(costs), costs, raw


def starting_point(model, c):
    # proportional gain for a crossover at 1 / (2 x total delay)
    p, vnom = model.plant, c["voltage"]["nominal"]
    lag = p.delay + float(np.mean(model.loops)) / 2 + 0.025
    kp = 1 / (2 * lag * p.a * vnom)
    tps = tps_per_rpm(c)
    return {"kP": kp, "kI": kp / 1.0, "kD": 0.0, "hub_p": 0.4 * kp * 32767 / tps, "hub_i": 0.4 * kp * 32767 / tps * 0.05,
            "hub_d": 0.0}


def _space(names, model, c, start):
    ff = c["feedforward"]
    accel = model.plant.a * c["voltage"]["nominal"]
    kv = max(ff["kV"], 1e-7)
    box = {
        "kP": (np.log10(start["kP"] / 20), np.log10(start["kP"] * 20)), "kI": (-1.0, 2.0), "kD": (0.0, 0.05),
        "source": (0.0, 1.0), "window": (0.01, 0.08), "velocity_tau": (0.0, 0.05), "derivative_tau": (0.0, 0.08),
        "kS": (0.7 * ff["kS"] - 0.01, 1.3 * ff["kS"] + 0.01), "kV": (0.9 * kv, 1.1 * kv), "kA": (0.0, 1.5 / accel),
        "max_accel": (0.1 * accel, 1.2 * accel), "hub_p": (np.log10(start["hub_p"] / 20), np.log10(start["hub_p"] * 20)),
        "hub_i": (-1.0, 2.0), "hub_d": (0.0, 2.0), "hub_f": (0.85 * max(c["hub"]["f"], 0.1), 1.15 * max(c["hub"]["f"], 0.1)),
    }
    return np.array([box[n] for n in names])


def _apply(names, x, c):
    # kI and hub_i use a time constant, so they scale with the proportional gain. 90 s or more means zero.
    v = dict(zip(names, x))
    g, f, e, h = dict(c["gains"]), dict(c["feedforward"]), dict(c["filter"]), dict(c["hub"])
    if "kP" in v:
        g["kP"] = 10 ** v["kP"]
    if "kI" in v:
        ti = 10 ** v["kI"]
        g["kI"] = 0.0 if ti > 90 else g["kP"] / ti
        g["iZone"] = g["iZone"] or 0.06 * c["limits"]["maxRpm"]
    if "kD" in v:
        g["kD"] = 0.0 if v["kD"] < 2e-4 else g["kP"] * v["kD"]
    if "source" in v:
        e["source"] = "position" if v["source"] > 0.5 else "hub"
    for n, key in (("window", "windowS"), ("velocity_tau", "velocityTauS"), ("derivative_tau", "derivativeTauS")):
        if n in v:
            e[key] = 0.0 if v[n] < 5e-4 else v[n]
    for n in ("kS", "kV", "kA"):
        if n in v:
            f[n] = max(0.0, v[n])
    if "max_accel" in v:
        f["maxAccel"] = v["max_accel"]
    if "hub_p" in v:
        h["p"] = 10 ** v["hub_p"]
    if "hub_i" in v:
        ti = 10 ** v["hub_i"]
        h["i"] = 0.0 if ti > 90 else h["p"] * 0.05 / ti
    if "hub_d" in v:
        h["d"] = h["p"] * v["hub_d"]
    if "hub_f" in v:
        h["f"] = v["hub_f"]
    return {**c, "gains": {k: float(x) for k, x in g.items()}, "feedforward": {k: x if isinstance(x, str) else float(x) for k, x in f.items()}, "filter": {k: x if isinstance(x, str) else float(x) for k, x in e.items()},
            "hub": {k: float(x) for k, x in h.items()}}


def _encode(names, model, c, start, box):
    g, e, f, h = c["gains"], c["filter"], c["feedforward"], c["hub"]
    kp, hp = g["kP"] or start["kP"], h["p"] or start["hub_p"]
    x = {"kP": np.log10(kp), "kI": np.log10(kp / g["kI"]) if g["kI"] else 0.0, "kD": g["kD"] / kp,
         "source": 0.0 if e["source"] == "hub" else 1.0, "window": e["windowS"], "velocity_tau": e["velocityTauS"],
         "derivative_tau": e["derivativeTauS"], "kS": f["kS"], "kV": f["kV"], "kA": f["kA"],
         "max_accel": f["maxAccel"] or box[:, 1].max(), "hub_p": np.log10(hp),
         "hub_i": np.log10(hp * 0.05 / h["i"]) if h["i"] else 0.0, "hub_d": h["d"] / hp, "hub_f": h["f"]}
    return np.clip([x[n] for n in names], box[:, 0], box[:, 1])


def optimize(model, c, speeds, params=None, weights=None, effort="normal", drop=SHOT_DROP, seed=0, spread=None,
             progress=None):
    c = check(c)
    names = parse_params(params or (DEFAULT_HUB if c["controller"] == "hub" else DEFAULT_CUSTOM))
    if c["controller"] == "hub" and not any(n.startswith("hub") for n in names):
        raise ValueError("the hub controller uses only the hub and hub_f parameters")
    if c["controller"] == "custom" and any(n.startswith("hub") for n in names):
        raise ValueError("hub parameters need controller = hub")
    # an overflowed or external encoder cannot use the hub velocity.
    if "source" in names and c["limits"]["maxRpm"] * tps_per_rpm(c) > 32767:
        names.remove("source")
    weights = weights or make_weights()
    if spread is None:
        spread = {"high": 1.0, "medium": 1.5, "low": 2.0}[model.confidence]
    lanes = build_lanes(model, c, speeds, cases(spread), drop, seed)
    start = starting_point(model, c)
    box = _space(names, model, c, start)
    pop, iters = EFFORT[effort]
    history = []
    count = [0]

    def cost(x):
        x = np.atleast_2d(x.T)
        count[0] += len(x)
        return evaluate([_apply(names, row, c) for row in x], lanes, weights)[0]

    def step(intermediate_result):
        history.append(float(intermediate_result.fun))
        if progress:
            progress(len(history) / iters, history[-1])

    x0 = _encode(names, model, c, start, box)
    res = differential_evolution(cost, box, x0=x0, popsize=pop, maxiter=iters, tol=1e-4, atol=1e-4, vectorized=True,
                                 updating="deferred", polish=False, rng=np.random.default_rng(seed), callback=step)
    span = box[:, 1] - box[:, 0]
    free = np.array([n != "source" for n in names])

    def local(z):
        x = res.x.copy()
        x[free] = np.clip(z, 0, 1) * span[free] + box[free, 0]
        return float(cost(x[:, None])[0])

    z0 = ((res.x - box[:, 0]) / span)[free]
    nm = minimize(local, z0, method="Nelder-Mead", options={"maxfev": 40 * len(z0), "xatol": 1e-3, "fatol": 1e-4,
                  "initial_simplex": np.vstack([z0] + [z0 + (0.05 if z < 0.5 else -0.05) * e
                                                       for z, e in zip(z0, np.eye(len(z0)))])})
    x = res.x.copy()
    if nm.fun < res.fun:
        x[free] = np.clip(nm.x, 0, 1) * span[free] + box[free, 0]
        history.append(float(nm.fun))
    best = _apply(names, x, c)
    first = _apply(names, x0, c)
    return {"config": check(best), "start": check(first), "cost": min(float(nm.fun), float(res.fun)), "history": history,
            "evaluations": count[0], "params": names, "weights": weights, "seed": seed, "effort": effort,
            "method": "differential evolution, then Nelder-Mead", "at_limit": [
                n for n, v, (lo, hi) in zip(names, x, box) if n in ("kP", "hub_p") and min(v - lo, hi - v) < 0.02 * (hi - lo)]}


def robustness(model, configs, speeds, weights=None, drop=SHOT_DROP, count=40, seed=1000, spread=1.5):
    # new random conditions that the optimizer did not see.
    rng = np.random.default_rng(seed)
    lanes = build_lanes(model, configs[0], speeds, random_cases(count, spread, rng), drop, seed)
    total, costs, raw = evaluate(configs, lanes, weights or make_weights())
    out = []
    for i in range(len(configs)):
        m = raw[i]
        bad = (m[:, sim.M_OSC] > 0.02) | (m[:, sim.M_OVER] > 0.08) | (m[:, sim.M_SSE] > 0.03)
        by_speed = {f"{r:.0f}": float(costs[i][lanes.goals == r].mean()) for r in np.unique(lanes.goals)}
        out.append({"score": float(total[i]), "fail_share": float(bad.mean()), "by_speed": by_speed,
                    "worst": lanes.names[int(np.argmax(costs[i]))],
                    "median": dict(zip(sim.METRICS, np.median(m, axis=0).round(5).tolist())),
                    "p95": dict(zip(sim.METRICS, np.percentile(m, 95, axis=0).round(5).tolist()))})
    return out


def with_feedforward(c, model, line=None, table=None, mode="auto", exponent=1.0):
    # steady data is better than the fitted model for kS and kV, so use it if it exists.
    p, vnom, top = model.plant, c["voltage"]["nominal"], c["limits"]["maxRpm"]
    if line is None:
        x = np.linspace(0.3, 1.0, 15) * top
        b = np.polyfit(x, [p.steady_volts(v) / vnom for v in x], 1)
        line = (max(0.0, float(b[1])), float(b[0]))
    if mode == "auto":
        mode = "regression_lut" if table and table["worth_it"] else "regression"
    out = merge(c, {"feedforward": {"mode": mode, "kS": line[0], "kV": line[1], "kA": 1 / (p.a * vnom)},
                    "voltage": {"exponent": exponent}})
    if mode != "regression":
        if not table:
            raise ValueError("this feedforward mode needs LUT data. Run the characterize or holds plan")
        values = table["power"] if mode == "lut" else table["correction"]
        out["lut"] = {"rpm": table["rpm"], "power": values}
    mid = 0.65 * top
    out["hub"]["f"] = 32767 * (line[0] / mid + line[1]) / tps_per_rpm(c)
    return check(out)


def default_speeds(model, c, count=4):
    top = min(c["limits"]["maxRpm"], fastest(model, c) / 0.9)
    return [round(v) for v in np.linspace(0.4, 0.9, count) * top]
