import numpy as np


def isotonic(y, w):
    # pool adjacent violators
    blocks = []
    for v, weight in zip(y, w):
        blocks.append([v, weight, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            b, a = blocks.pop(), blocks.pop()
            tot = a[1] + b[1]
            blocks.append([(a[0] * a[1] + b[0] * b[1]) / tot, tot, a[2] + b[2]])
    return np.concatenate([[v] * n for v, _, n in blocks])


def build(points, line, lo, hi, nodes=12):
    # smooth correction to the line kS + kV*rpm. with no local data it goes back to the line.
    # the result has linear interpolation on the robot, so it cannot oscillate between nodes.
    if not (0 <= lo < hi) or not 2 <= nodes <= 64:
        raise ValueError("the LUT needs a range from a low to a high speed, and 2 to 64 points")
    x = np.array([p["rpm"] for p in points])
    y = np.array([p["power"] for p in points])
    s = np.array([max(p["sem"], 0.002) for p in points])
    inside = (x > lo - 0.1 * (hi - lo)) & (x < hi + 0.1 * (hi - lo))
    if inside.sum() < 3:
        raise ValueError("fewer than 3 steady points are in the LUT range. Run the holds plan")
    x, y, s = x[inside], y[inside], s[inside]
    kS, kV = line
    grid = np.linspace(lo, hi, nodes)
    pos = np.clip((x - lo) / (hi - lo) * (nodes - 1), 0, nodes - 1)
    i = np.minimum(pos.astype(int), nodes - 2)
    a = np.zeros((len(x), nodes))
    a[np.arange(len(x)), i] = 1 - (pos - i)
    a[np.arange(len(x)), i + 1] = pos - i
    r = y - kS - kV * x
    w = 1 / s
    aw, rw = a * w[:, None], r * w
    d2 = np.diff(np.eye(nodes), 2, axis=0) if nodes > 2 else np.zeros((0, nodes))
    ridge = 1e-3 * np.eye(nodes)
    best = None
    for lam in np.logspace(-1, 4, 21) * (w.mean() ** 2):
        m = aw.T @ aw + lam * d2.T @ d2 + ridge * w.mean() ** 2
        inv = np.linalg.inv(m)
        c = inv @ (aw.T @ rw)
        lever = np.einsum("ij,jk,ik->i", aw, inv, aw)
        cv = float((((rw - aw @ c) / np.maximum(1 - lever, 0.05)) ** 2).mean())
        if best is None or cv < best[0] * 0.999:
            best = (cv, c, inv, lam)
    cv, c, inv, lam = best
    base = float((rw ** 2).mean())
    weight = aw.T.sum(axis=1) + 1e-6
    total = isotonic(kS + kV * grid + c, weight)
    std = np.sqrt(np.diag(inv) * max(1.0, cv))
    return {
        "rpm": grid.round(1).tolist(), "power": np.clip(total, 0, 1).round(5).tolist(),
        "correction": (total - kS - kV * grid).round(5).tolist(), "std": std.round(5).tolist(),
        "points": int(len(x)), "smoothing": float(lam), "cv_rms": float(np.sqrt(cv) / w.mean()),
        "line_rms": float(np.sqrt(base) / w.mean()),
        "worth_it": bool(cv < 0.8 * base and np.abs(total - kS - kV * grid).max() > 0.004),
    }


def next_speeds(points, lo, hi, count=3):
    # greedy choice: the largest distance to a measured speed.
    have = [p["rpm"] for p in points] or [lo]
    out = []
    grid = np.linspace(lo, hi, 201)
    for _ in range(count):
        gap = np.min(np.abs(grid[:, None] - np.array(have)[None]), axis=1)
        k = int(np.argmax(gap))
        if gap[k] < 0.03 * (hi - lo):
            break
        out.append(round(float(grid[k])))
        have.append(grid[k])
    return sorted(out)
