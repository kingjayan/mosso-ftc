from dataclasses import asdict, dataclass, field

import numpy as np
from scipy.optimize import least_squares

from . import config as cfg
from .sim import Plant, replay

NAMES = ("a", "ke", "c0", "c1", "c2", "brake")


@dataclass
class Model:
    plant: Plant
    se: dict
    fit_rms: float
    holdout_rms: float
    noise_rms: float
    holdout_pct: float
    jitter: float
    loops: list
    sag: float
    confidence: str
    physical: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def dict(self):
        return asdict(self)

    @staticmethod
    def load(d):
        return Model(**{**d, "plant": Plant(**d["plant"])})


def _guess(run):
    c = run.config
    m = cfg.motors().get(c["motor"]["model"])
    speed, t = run.velocity(0.1), run.t
    acc = np.gradient(speed, t)
    # the setup can have a wrong top speed, so steady rows give the first value.
    steady = run.good & (run.data["power"] > 0.2) & (speed > 0.3 * speed.max()) & (np.abs(acc) < 0.1 * speed.max())
    ke = float(np.median((run.data["power"] * run.data["volts"])[steady] / speed[steady])) if steady.sum() > 50 else 12.0 / c["motor"]["freeRpm"]
    coast = (run.data["power"] == 0) & (speed > 0.1 * speed.max()) & run.good
    # friction from coast rows: accel = -(c0 + c1*w)
    if coast.sum() > 30:
        a = np.column_stack([np.ones(coast.sum()), speed[coast]])
        c0, c1 = np.maximum(-np.linalg.lstsq(a, acc[coast], rcond=None)[0], [10.0, 0.001])
    else:
        c0, c1 = 0.03 * speed.max(), 0.02
    e = run.data["power"] * run.data["volts"] - ke * speed
    push = (e > 1.5) & run.good
    a = float(np.median((acc[push] + c0 + c1 * speed[push]) / e[push])) if push.sum() > 10 else 1000.0
    return np.array([max(a, 50.0), ke, c0, c1, 1e-6, 0.7]), m


def _targets(run, span):
    # encoder travel over windows that do not overlap. the noise is about one tick.
    t = run.t
    out = []
    start = t[0]
    while start + span < t[-1]:
        a, b = np.searchsorted(t, [start, start + span])
        start = t[b] if b < len(t) else t[-1]
        if b < len(t) and b > a + 1 and run.good[a:b + 1].all():
            out.append((a, b, run.data["seg"][a]))
    return np.array(out, dtype=int).reshape(-1, 3)


def _holdout_segments(run):
    # the last burst and all rows after it do not take part in the fit.
    labels = [s["label"] for s in run.segments]
    if labels.count("burst") >= 2:
        return set(range(len(labels) - 1 - labels[::-1].index("burst"), len(labels)))
    return {len(labels) - 1} if len(labels) > 2 else set()


def identify(runs, span=0.1):
    # balls add torque that the model does not have.
    runs = [r for r in runs if r.usable and r.plan != "shoot" and np.isfinite(r.data["power"]).all() and np.isfinite(r.data["volts"]).all()]
    if not runs:
        raise ValueError("no usable run with known motor power. Hub-controlled runs cannot identify the model")
    x0, _ = _guess(max(runs, key=lambda r: np.ptp(r.data["power"])))
    sets = []
    for r in runs:
        w = _targets(r, span)
        hold = np.isin(w[:, 2], list(_holdout_segments(r))) if len(runs) == 1 or r.plan == "characterize" else (
            np.zeros(len(w), bool))
        v0 = max(0.0, float(r.velocity(0.1)[0]))
        shot = np.array([r.segments[int(s)]["label"] == "shoot" for s in w[:, 2]])
        sets.append((r, w, hold, shot, v0))
    scale = np.maximum(np.abs(x0), [1, 1e-5, 1, 1e-3, 1e-6, 0.1])

    def errors(x, which, raw=False):
        out = []
        for r, w, hold, shot, v0 in sets:
            p = Plant(*x[:6]).vec()
            theta, _ = replay(p, r.t, r.data["power"], r.data["volts"], r.tps, v0)
            use = (hold if which == "hold" else ~hold) & ~shot
            a, b = w[use, 0], w[use, 1]
            dur = r.t[b] - r.t[a]
            meas = (r.data["ticks"][b] - r.data["ticks"][a]) / dur / r.tps
            out.append((theta[b] - theta[a]) / dur / r.tps - meas)
        return np.concatenate(out)

    noise = max(np.sqrt(1 / 6) / span / r.tps for r in runs)
    lo = np.array([1, 0.3 * x0[1], 0, 0, 0, 0.0]) / scale
    hi = np.array([1e5, 2 * x0[1], 5e3, 5, 1e-3, 1.0]) / scale
    start = np.clip(x0 / scale, lo + 1e-9, hi - 1e-9)
    f = least_squares(lambda z: errors(z * scale, "fit") / noise, start, bounds=(lo, hi), loss="soft_l1", f_scale=3.0,
                      x_scale=np.maximum(np.abs(start), 0.1), max_nfev=200)
    x = f.x * scale
    res = errors(x, "fit")
    held = errors(x, "hold") if any(h.any() for _, _, h, _, _ in sets) else np.array([np.nan])
    rho = max(0.0, float(np.corrcoef(res[1:], res[:-1])[0, 1])) if len(res) > 10 else 0.0
    dof = max(1, len(res) - 6)
    cov = np.linalg.pinv(f.jac.T @ f.jac) * (res @ res / noise ** 2 / dof) * (1 + rho) / (1 - min(rho, 0.95))
    se = dict(zip(NAMES, (np.sqrt(np.maximum(np.diag(cov), 0)) * scale).tolist()))
    top = max(float(np.max(r.velocity(0.1))) for r in runs)
    rms, hrms = float(np.sqrt(np.mean(res ** 2))), float(np.sqrt(np.mean(held ** 2)))
    pct = hrms / top * 100
    dts = np.concatenate([np.diff(r.t)[r.good[1:]] for r in runs])
    sag = _sag(runs, x)
    plant = Plant(*map(float, x), sag=sag)
    warnings = []
    if not np.isfinite(pct):
        warnings.append("no holdout data, so the prediction error is not known")
        level = "low"
    else:
        level = "high" if pct < 1.0 else "medium" if pct < 2.5 else "low"
        if level != "high":
            warnings.append(f"the model misses the holdout data by {pct:.1f} % of top speed. "
                            "Check for belt slip, a loose hub or a changed load")
    motor = runs[0].config["motor"]
    said, seen = motor["freeRpm"] / motor["motorRatio"], 12 / x[1] / motor["motorRatio"]
    if abs(seen / said - 1) > 0.25:
        warnings.append(f"the setup has a motor top speed of {said:.0f} RPM at 12 V, but the data shows {seen:.0f} RPM. "
                        "Examine the motor, the ratio and the top speed in the robot setup")
    for n, v in zip(NAMES[:2], x[:2]):
        if se[n] > 0.15 * v:
            warnings.append(f"{n} is uncertain: {v:.4g} +/- {se[n]:.2g}")
            level = "low" if level == "low" else "medium"
    return Model(plant, se, rms, hrms, noise, pct, _jitter(runs, plant), np.percentile(dts, np.linspace(1, 99.5, 40)).tolist(),
                 sag, level, physical(runs[0].config, plant), warnings)


def _sag(runs, x):
    # bus volts against motor load: volts = open - sag * power * current_term
    a, b = [], []
    for r in runs:
        w = r.velocity(0.1)
        u, v = r.data["power"][:-1], r.data["volts"][1:]
        load = u * np.maximum(0, u * v - x[1] * w[1:])
        a.append(load[r.good[1:]])
        b.append(v[r.good[1:]])
    a, b = np.concatenate(a), np.concatenate(b)
    if np.ptp(a) < 1:
        return 0.0
    return float(np.clip(-np.polyfit(a, b, 1)[0], 0, 0.3))


def _jitter(runs, plant):
    # time error of the position reads, from steady rows. quantization is removed.
    best = []
    for r in runs:
        speed = r.velocity(0.4)
        rate = np.abs(np.gradient(speed, r.t))
        k = np.flatnonzero(r.good & (speed > 0.4 * speed.max()) & (rate < 0.05 * speed.max()))
        k = k[(k > 5) & (k < len(r.t) - 5)]
        if len(k) < 100:
            continue
        p, t = r.data["ticks"], r.t
        # second difference removes speed. its noise variance is 6 x (jitter^2 + tick^2/12) for equal steps.
        d = (p[k + 1] - p[k]) / (t[k + 1] - t[k]) - (p[k] - p[k - 1]) / (t[k] - t[k - 1])
        h = np.median(np.diff(t))
        var = (1.4826 * np.median(np.abs(d - np.median(d))) * h) ** 2 / 6
        tick_time = 1 / (speed[k].mean() * r.tps)
        best.append(np.sqrt(max(0.0, var - 1 / 12)) * tick_time)
    return float(np.clip(np.median(best), 0, 0.005)) if best else 0.0005


def physical(c, p):
    # converts the fit to SI with the catalog stall torque. the inertia has the same error as that torque.
    m = cfg.motors().get(c["motor"]["model"])
    if not m:
        return {}
    count = len(c["hardware"]["motors"])
    nm_per_volt = m["stall_nm"] * count / c["motor"]["motorRatio"] / m["volts"]
    rad = np.pi / 30
    inertia = nm_per_volt / (p.a * rad)
    return {
        "inertia_kg_m2": inertia,
        "free_rpm_no_friction": 12.0 / p.ke,
        "friction_nm_static": p.c0 * rad * inertia,
        "friction_nm_at_3000": p.friction(3000.0) * rad * inertia,
        "time_constant_s": 1 / (p.a * p.ke + p.c1),
    }
