from dataclasses import asdict, dataclass, field

import numpy as np
from scipy.optimize import least_squares

from .data import steady_points


@dataclass
class Fit:
    # power = kS + kV*rpm + kA*accel, at nominal volts
    kS: float
    kV: float
    kA: float
    ci: dict
    r2: float
    rms_power: float
    windows: int
    outliers: int
    warnings: list = field(default_factory=list)
    split: dict = field(default_factory=dict)

    def dict(self):
        return asdict(self)


def windows(run, vnom, exponent, span=0.12):
    # rows: speed, acceleration, normalized power, block id. each window has constant drive direction.
    t, p = run.t, run.data["ticks"]
    y = run.data["power"] * (run.data["volts"] / vnom) ** exponent
    out = []
    for i, s in enumerate(run.segments):
        if s["kind"] == "coast":
            continue
        r = run.rows(i)
        if len(r) < 10:
            continue
        start = t[r[0]] + 0.03
        while start + 2 * span < t[r[-1]]:
            a, m, b = np.searchsorted(t, [start, start + span, start + 2 * span])
            start += span
            if b - a < 8 or not run.good[a:b + 1].all() or not np.isfinite(y[a:b]).all() or (y[a:b] <= 0).any():
                continue
            v1 = (p[m] - p[a]) / (t[m] - t[a])
            v2 = (p[b] - p[m]) / (t[b] - t[m])
            acc = (v2 - v1) / ((t[b] - t[a]) / 2) / run.tps
            w = np.diff(t[a:b + 1])
            out.append(((p[b] - p[a]) / (t[b] - t[a]) / run.tps, acc, (y[a:b] * w).sum() / w.sum(), i))
    return np.array(out).reshape(-1, 4)


def _solve(d):
    # acceleration has the noise, so it is the dependent variable. this keeps kA free from bias.
    x = np.column_stack([d[:, 2], -np.ones(len(d)), -d[:, 0]])
    scale = np.abs(x).max(axis=0) + 1e-12
    b0 = np.linalg.lstsq(x / scale, d[:, 1], rcond=None)[0]
    res = d[:, 1] - x / scale @ b0
    mad = 1.4826 * np.median(np.abs(res - np.median(res))) + 1e-9
    fit = least_squares(lambda b: (x / scale @ b - d[:, 1]) / mad, b0, loss="soft_l1", f_scale=1.5)
    b = fit.x / scale
    if b[0] <= 0:
        return None, None
    return np.array([b[1] / b[0], b[2] / b[0], 1 / b[0]]), d[:, 1] - x @ b


def regress(runs, vnom=12.0, exponent=1.0, seed=0):
    parts = []
    for k, run in enumerate(runs):
        w = windows(run, vnom, exponent)
        w[:, 3] += 1000 * k
        parts.append(w)
    d = np.vstack(parts) if parts else np.zeros((0, 4))
    # braking below back-EMF does not obey the linear equation, so it is reported separately.
    drive = d[:, 1] > -0.02 * max(1.0, np.abs(d[:, 1]).max()) if len(d) else np.zeros(0, bool)
    if drive.sum() < 20:
        raise ValueError(f"only {int(drive.sum())} usable windows. Run the characterize plan again")
    x = d[drive]
    if np.ptp(x[:, 0]) < 0.15 * runs[0].config["limits"]["maxRpm"]:
        raise ValueError("the speed range is too small for a regression")
    k, res = _solve(x)
    if k is None:
        raise ValueError("the regression gives a negative kA. Examine the data")
    sigma = 1.4826 * np.median(np.abs(res)) + 1e-9
    keep = np.abs(res) < 5 * sigma
    if 20 <= keep.sum() < len(x):
        k, res = _solve(x[keep])
    x = x[keep] if keep.sum() >= 20 else x
    pred = k[0] + k[1] * x[:, 0] + k[2] * x[:, 1]
    err = x[:, 2] - pred
    # block bootstrap, because windows in one segment are correlated.
    rng = np.random.default_rng(seed)
    blocks = np.unique(x[:, 3] * 100 + np.arange(len(x)) // 6)
    ids = x[:, 3] * 100 + np.arange(len(x)) // 6
    boots = []
    for _ in range(200):
        pick = np.concatenate([np.flatnonzero(ids == b) for b in rng.choice(blocks, len(blocks))])
        a = np.column_stack([x[pick, 2], -np.ones(len(pick)), -x[pick, 0]])
        s = np.abs(a).max(axis=0) + 1e-12
        b = np.linalg.lstsq(a / s, x[pick, 1], rcond=None)[0] / s
        if b[0] > 0:
            boots.append([b[1] / b[0], b[2] / b[0], 1 / b[0]])
    lo, hi = np.percentile(boots, [2.5, 97.5], axis=0)
    warnings = []
    if k[0] < 0:
        warnings.append("kS is negative. The speed range is too small or drag is not linear. Use the LUT")
    if (hi[2] - lo[2]) > 0.5 * k[2]:
        warnings.append("kA has a wide confidence range")
    split = {}
    slow = d[d[:, 1] < -0.1 * np.abs(d[:, 1]).max()]
    if len(slow) >= 3:
        split["kA_decel"] = float(np.median((slow[:, 2] - k[0] - k[1] * slow[:, 0]) / slow[:, 1]))
        split["decel_windows"] = int(len(slow))
    return Fit(*map(float, k), ci={n: [float(a), float(b)] for n, a, b in zip(("kS", "kV", "kA"), lo, hi)},
               r2=float(1 - err.var() / x[:, 2].var()), rms_power=float(np.sqrt((err ** 2).mean())), windows=len(x),
               outliers=int(drive.sum() - len(x)), warnings=warnings, split=split)


def steady(runs, vnom, exponent, kA=0.0):
    out = []
    for run in runs:
        for p in steady_points(run, vnom, exponent):
            p["power"] -= kA * p["accel"]
            out.append(p)
    return sorted(out, key=lambda p: p["rpm"])


def operating_line(points):
    # kS and kV from steady speeds only. These are the values for the controller.
    x = np.array([p["rpm"] for p in points])
    y = np.array([p["power"] for p in points])
    if len(x) < 3 or np.ptp(x) < 0.2 * x.max():
        return None
    w = 1 / np.array([max(p["sem"], 0.002) for p in points])
    a = np.column_stack([np.ones_like(x), x])
    b = np.linalg.lstsq(a * w[:, None], y * w, rcond=None)[0]
    if b[0] < 0:
        b = np.array([0.0, float((x * y * w * w).sum() / (x * x * w * w).sum())])
    return float(b[0]), float(b[1])


def voltage_exponent(runs, vnom=12.0, min_range=0.8):
    # fits g in: raw_power * (volts/vnom)^g = f(rpm), with a quadratic f.
    pts = [p for r in runs for p in steady_points(r, vnom, 0.0)]
    volts = np.array([p["volts"] for p in pts])
    if len(pts) < 8:
        return {"exponent": None, "reason": "fewer than 8 steady points"}
    x = np.array([p["rpm"] for p in pts])
    # the voltage range must exist at the same speed, not only between speeds.
    resid = volts - np.polyval(np.polyfit(x, volts, 1), x)
    if np.ptp(resid) < min_range:
        return {"exponent": None, "reason": f"the voltage range is {np.ptp(resid):.2f} V. {min_range} V is necessary"}
    y = np.log(np.array([p["raw_power"] for p in pts]))
    z = x / x.max()
    a = np.column_stack([-np.log(volts / vnom), np.ones_like(z), z, z * z, z ** 3])
    b, *_ = np.linalg.lstsq(a, y, rcond=None)
    err = y - a @ b
    dof = max(1, len(y) - a.shape[1])
    se = float(np.sqrt((err @ err) / dof * np.linalg.inv(a.T @ a)[0, 0]))
    return {"exponent": float(np.clip(b[0], 0, 1.5)), "se": se, "points": len(pts)}
