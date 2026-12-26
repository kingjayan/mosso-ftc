import numpy as np

from . import sim
from .optimize import make_weights


def find_shots(t, smooth, w, goal, min_drop):
    # finds a fast drop in the smooth speed, then measures it in the speed with less delay.
    shots = []
    n = len(t)
    i = 0
    while i < n - 1:
        a = int(np.searchsorted(t, t[i] - 0.15))
        before = smooth[a:i + 1].max()
        if before - smooth[i] <= min_drop * goal or before < 0.93 * goal:
            i += 1
            continue
        end = int(np.searchsorted(t, t[i] + 0.12)) + 1
        j = a + int(np.argmin(w[a:end]))
        # the mean before the shot has less noise than the peak.
        top = float(np.mean(w[max(0, int(np.searchsorted(t, t[a] - 0.2))):a + 1]))
        start = int(np.flatnonzero(w[a:j + 1] >= top - 0.25 * (top - w[j]))[-1]) + a if (w[a:j + 1] >= top - 0.25 * (top - w[j])).any() else a
        back = np.flatnonzero(w[j:] >= goal * (1 - max(0.015, 30 / goal)))
        k = j + int(back[0]) if len(back) else n - 1
        shots.append({"t": float(t[start]), "drop": float((top - w[j]) / goal), "low": float(w[j]),
                      "recovery": float(t[k] - t[start]) if len(back) else None})
        # the window must not see this shot again.
        i = max(k + 1, int(np.searchsorted(t, t[k] + 0.17)))
    return shots


def shooting(run):
    out = []
    speed, smooth = run.velocity(0.06), run.velocity(0.1)
    for i, s in enumerate(run.segments):
        r = run.rows(i)
        if s["label"] != "shoot" or len(r) < 100:
            continue
        t, w, goal = run.t[r], speed[r], s["to"]
        near = np.flatnonzero(np.abs(w / goal - 1) < 0.02)
        if not len(near):
            continue
        # noise comes from the upper half, because shots only decrease the speed.
        q = smooth[r][near[0]:]
        high = q[q >= np.median(q)] - np.median(q)
        limit = max(0.025, 7 * 1.4826 * float(np.median(high)) / goal)
        shots = find_shots(t[near[0]:], q, w[near[0]:], goal, limit)
        done = [x for x in shots if x["recovery"] is not None]
        rec = [x["recovery"] for x in done]
        out.append({"rpm": goal, "min_drop": limit, "shots": len(shots), "marked": int(np.nanmax(run.data["mark"][r]) - np.nanmin(run.data["mark"][r])),
                    "drop": float(np.median([x["drop"] for x in shots])) if shots else None,
                    "drop_std": float(np.std([x["drop"] for x in shots])) if len(shots) > 1 else None,
                    "recovery": float(np.median(rec)) if rec else None,
                    "recovery_std": float(np.std(rec)) if len(rec) > 1 else None,
                    "not_recovered": len(shots) - len(done), "list": shots})
    return out


def moments(run):
    # the same limit as "time to speed".
    out = []
    speed = run.velocity(0.06)
    for i, s in enumerate(run.segments):
        r = run.rows(i)
        if s["kind"] != "velocity" or s["from"] != s["to"] or not s["to"] > 0 or not len(r):
            continue
        w = speed[r] / s["to"]
        there = np.flatnonzero(w >= 0.97 if w[0] < 1 else w <= 1.03)
        if abs(w[0] - 1) > 0.03 and len(there):
            out.append((float(run.t[r[there[0]]]), "at speed"))
    for x in (x for s in shooting(run) for x in s["list"]):
        out.append((x["t"], "shot"))
        if x["recovery"] is not None:
            out.append((x["t"] + x["recovery"], "recovered"))
    return sorted(out)


def measured(run, model=None, weights=None):
    # the same metrics as the simulation, but from the encoder.
    weights = weights or make_weights()
    speed, smooth = run.velocity(0.06), run.velocity(0.15)
    u = run.data["power"]
    known = bool(np.isfinite(u).all())
    rows, skipped = [], []
    c = run.config
    for i, s in enumerate(run.segments):
        r = run.rows(i)
        if s["kind"] != "velocity" or s["label"] != "step" or s["from"] != s["to"] or len(r) < 60 or not run.good[r].mean() > 0.95:
            continue
        t, w, goal = run.t[r] - run.t[r[0]], speed[r], s["to"]
        up = w[0] < goal
        limit = 0.0
        near = abs(w[0] / goal - 1) <= 0.03
        if model and not near:
            limit = sim.best_time(model.plant.vec(), float(np.median(run.data["volts"][r])) + 0.2, c["limits"]["maxPower"],
                                  max(0.0, float(w[0])), (0.97 if up else 1.03) * goal)
        if limit + 0.9 > t[-1]:
            skipped.append({"rpm": goal, "start": float(max(0, w[0])), "needs": float(limit), "had": float(t[-1])})
            continue
        power = u[r] if known else np.zeros(len(r))
        m = sim.measure(t, w, power, goal, max(0.015, 30 / goal, 1.6 / 0.06 / run.tps / goal), np.zeros(0), limit, np.zeros(0), np.zeros(0), up)
        d = dict(zip(sim.METRICS, m.tolist()))
        # one tick in 60 ms is 1.8 % at 2000 RPM, so the peak needs a longer window. it must not see the next step.
        reached = np.flatnonzero(np.abs(w / goal - 1) <= 0.03)
        if len(reached):
            end = max(reached[0] + 1, int(np.searchsorted(t, t[-1] - 0.08)))
            err = smooth[r][reached[0]:end] / goal - 1
            d["overshoot"] = max(0.0, float((err if up else -err).max()) - 0.002)
        for k in ("recovery", "dip") + (() if known else ("effort", "power")):
            d[k] = None
        there = np.flatnonzero(w >= 0.97 * goal if up else w <= 1.03 * goal)
        used = [(weights[k], min(10.0, d[k] / sc)) for k, sc in zip(sim.METRICS, sim.SCALES) if d[k] is not None and weights[k]]
        d.update(rpm=goal, start=float(max(0, w[0])), score=float(sum(a * b for a, b in used) / sum(a for a, _ in used)),
                 rise_total=float(t[there[0]]) if len(there) else None, volts=float(np.median(run.data["volts"][r])))
        rows.append(d)
    if not rows:
        return None
    scores = np.array([x["score"] for x in rows])
    return {"run": run.name, "simulated": run.simulated, "steps": rows, "skipped": skipped, "score": float(0.5 * scores.mean() + 0.5 * scores.max()), "has_power": known,
            "volts": float(np.median(run.data["volts"])), "speeds": sorted({x["rpm"] for x in rows})}


def prediction(run, model):
    # closed-loop simulation of a recorded run. a large error means that you must not trust simulated scores.
    c = run.config
    t = run.t
    goals = np.nan_to_num(run.data["target"])
    if any(s["kind"] == "power" for s in run.segments) or any(s["label"] == "shoot" for s in run.segments):
        return None
    n = len(t) - 1
    dts = np.maximum(np.diff(t), 1e-4)
    z = np.zeros(n)
    voc = float(np.percentile(run.data["volts"], 97))
    lx, ly = sim.lut_arrays(c)
    out = sim.simulate(sim.pack(c), lx, ly, model.plant.vec(), voc, max(0.0, float(run.velocity(0.1)[0])), dts, goals[:n], z, z, z, 0.0)
    speed = run.velocity(0.06)[:n]
    ok = run.good[:n]
    err = (out[:, 1] - speed)[ok]
    return {"rms_rpm": float(np.sqrt((err ** 2).mean())), "rms_pct": float(np.sqrt((err ** 2).mean()) / max(goals.max(), 1) * 100),
            "bias_rpm": float(err.mean())}


def timing(run):
    dt = np.diff(run.t)
    dt = dt[dt > 0] * 1000 if (dt > 0).any() else np.zeros(1)
    return {"median_ms": float(np.median(dt)), "p95_ms": float(np.percentile(dt, 95)), "max_ms": float(dt.max()),
            "rows": int(len(run.t))}
