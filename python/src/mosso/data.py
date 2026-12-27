import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import check, tps_per_rpm

COLUMNS = ("t", "seg", "target", "ref", "hub_tps", "ticks", "vel", "power", "volts", "amps", "mark")
REQUIRED = ("t", "seg", "ticks", "power", "volts")


class TooShort(ValueError):
    pass


@dataclass
class Issue:
    level: str
    kind: str
    text: str
    t0: float = 0.0
    t1: float = 0.0

    def __str__(self):
        span = f" [{self.t0:.2f}-{self.t1:.2f} s]" if self.t1 > 0 else ""
        return f"{self.level}: {self.kind}{span}: {self.text}"


@dataclass
class Run:
    name: str
    config: dict
    segments: list
    data: dict
    plan: str = "custom"
    status: str = "ok"
    good: np.ndarray = None
    issues: list = field(default_factory=list)
    usable: bool = True
    simulated: bool = False

    @property
    def t(self):
        return self.data["t"]

    @property
    def tps(self):
        return tps_per_rpm(self.config)

    def rows(self, index):
        return np.flatnonzero(self.data["seg"] == index)

    def velocity(self, window=0.06):
        # centered velocity from position, in RPM. not for control, because it uses future samples.
        t, p = self.t, self.data["ticks"]
        a = np.clip(np.searchsorted(t, t - window / 2), 0, len(t) - 1)
        b = np.clip(np.searchsorted(t, t + window / 2), 0, len(t) - 1)
        a = np.where(a == b, np.maximum(a - 1, 0), a)
        return (p[b] - p[a]) / np.maximum(t[b] - t[a], 1e-6) / self.tps


def load_text(path):
    try:
        return path.read_text("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} is not a text file. Use a CSV log from the robot") from None


def read(source, name=None):
    path = None if isinstance(source, str) and "\n" in source else Path(source)
    text = load_text(path) if path else source
    lines = text.rstrip().splitlines()
    if not lines or not lines[0].startswith("#{"):
        raise ValueError("the first line must be # and a JSON header. See docs/reference.md")
    try:
        head = json.loads(lines[0][1:])
    except json.JSONDecodeError as e:
        raise ValueError(f"the header is not valid JSON: {e}") from None
    if not isinstance(head, dict) or head.get("schema") != 1:
        raise ValueError("this log schema is not supported")
    segments = head.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("the header has no segments")
    for s in segments:
        if not (isinstance(s, dict) and isinstance(s.get("label"), str) and s.get("kind") in ("power", "velocity", "coast")
                and all(isinstance(s.get(k), (int, float)) for k in ("from", "to"))):
            raise ValueError("each segment in the header must have label, kind, from and to. See docs/reference.md")
    names = lines[1].split(",") if len(lines) > 1 else []
    missing = [c for c in REQUIRED if c not in names]
    if missing:
        raise ValueError(f"columns are missing: {', '.join(missing)}")
    status, declared = "incomplete", None
    body = lines[2:]
    if body and body[-1].startswith("#end,"):
        end = re.fullmatch(r"#end,(\d+),(.+)", body.pop())
        if end:
            declared, status = int(end[1]), end[2]
    issues, keep = [], []
    for i, line in enumerate(body):
        if line.count(",") == len(names) - 1:
            keep.append(line)
        else:
            issues.append(Issue("warning", "broken row", f"line {i + 3} does not have {len(names)} values"))
    if len(keep) < 50:
        raise TooShort(f"the log has only {len(keep)} complete rows")
    table = np.genfromtxt(io.StringIO("\n".join(keep)), delimiter=",", ndmin=2)
    data = {c: table[:, names.index(c)] if c in names else np.full(len(table), np.nan) for c in COLUMNS}
    last = np.nanmax(data["seg"], initial=-1)
    if last < 0:
        raise ValueError("the seg column has no segment numbers")
    if not last < len(segments):
        raise ValueError(f"the seg column has a segment that is not in the header. The header has {len(segments)}")
    if declared is not None and declared != len(keep):
        issues.append(Issue("warning", "missing rows", f"the logger wrote {declared} rows, the file has {len(keep)}"))
    run = Run(name or (path.name if path else head.get("name", "run")), check(head.get("config")), segments, data,
              head.get("plan", "custom"), status, issues=issues,
              simulated=bool(head.get("simulated", False)))
    return validate(run)


def _spans(mask):
    edge = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(int), [0]])))
    return edge.reshape(-1, 2)


def fill(d, name):
    # the model needs a number in each row. good is false for these rows.
    ok = np.isfinite(d[name])
    if ok.any() and not ok.all():
        k = np.arange(len(ok))
        d[name] = np.interp(k, k[ok], d[name][ok])


def validate(run):
    d, issues = run.data, run.issues
    t = d["t"]
    n = len(t)
    good = np.ones(n, bool)

    def reject(mask, kind, text, level="warning"):
        for a, b in _spans(mask)[:20]:
            issues.append(Issue(level, kind, text, t[a], max(t[min(b, n - 1)], t[a] + 1e-3)))
        good[mask] = False

    def fail(kind, text):
        issues.append(Issue("error", kind, text))
        run.usable = False

    for c in REQUIRED[:3]:
        reject(~np.isfinite(d[c]), "missing value", f"{c} is empty")
        fill(d, c)
    t = d["t"]
    dt = np.diff(t, prepend=t[0] - 0.01)
    reject(~(dt > 0), "time", "time does not increase")
    if (~(dt > 0)).mean() > 0.02:
        fail("time", "the time column is not usable")
    step = float(np.median(dt[dt > 0])) if (dt > 0).any() else 1.0
    gap = dt > max(5 * step, 0.05)
    reject(gap, "gap", f"loop time is more than {max(5 * step, 0.05) * 1000:.0f} ms")
    if gap.sum() > 0.01 * n:
        issues.append(Issue("warning", "timing", "many loop gaps. Reduce telemetry or other work in the loop"))
    if step > 0.03:
        issues.append(Issue("warning", "timing", f"median loop time is {step * 1000:.0f} ms. Use 20 ms or less"))

    v = d["volts"]
    reject(~((v > 6) & (v < 16)), "voltage", "battery voltage is not possible")
    fill(d, "volts")
    v = d["volts"]
    if np.nanmedian(v) < 11.5:
        issues.append(Issue("warning", "voltage", f"median battery voltage is only {np.nanmedian(v):.1f} V"))

    if np.any(dt <= 0):
        run.good = good
        run.usable = False
        return run
    top = 1.25 * max(run.config["limits"]["maxRpm"], run.config["motor"]["freeRpm"])
    jump = np.abs(np.diff(d["ticks"], prepend=d["ticks"][0])) > top * run.tps * dt * 1.5 + 3
    reject(jump, "encoder", "position jumps more than the motor can move")
    speed = run.velocity()
    power = np.nan_to_num(d["power"])
    if np.median(speed[power > 0.2]) < 0 if (power > 0.2).any() else False:
        fail("direction", "the encoder counts down during positive power. Change encoderReversed")
    still = (np.abs(speed) < 0.01 * top) & (power > 0.3)
    for a, b in _spans(still):
        if t[b - 1] - t[a] > 1.0:
            fail("encoder", f"no motion for {t[b - 1] - t[a]:.1f} s with power on. Examine the encoder cable")
            good[a:b] = False
    if np.isfinite(d["hub_tps"]).all() and good.sum() > 50:
        ref = run.velocity(0.05)
        rate = np.abs(np.gradient(ref, t))
        calm = good & (rate < 1500) & (np.abs(ref) > 0.1 * top)
        if calm.sum() > 50:
            ratio = float(np.median(d["hub_tps"][calm] / run.tps / ref[calm]))
            if abs(ratio - 1) > 0.05:
                kind = "The 16-bit hub value possibly overflows. " if ratio < 0 else ""
                issues.append(Issue("warning", "encoder", f"hub velocity / position velocity is {ratio:.2f}. {kind}"
                                    "Use the position source"))
    if run.status != "ok":
        issues.append(Issue("warning", "incomplete", f"run status is: {run.status}"))
    done = int(np.nanmax(d["seg"])) + 1
    if done < len(run.segments):
        issues.append(Issue("warning", "incomplete", f"{done} of {len(run.segments)} segments have data"))
    sat = (power >= run.config["limits"]["maxPower"] - 1e-6) & (np.nan_to_num(d["target"]) > 0)
    for i, s in enumerate(run.segments):
        r = run.rows(i)
        if s["kind"] == "velocity" and len(r) > 100 and sat[r[len(r) // 2:]].mean() > 0.5:
            issues.append(Issue("warning", "saturation", f"{s['to']:.0f} RPM needs full power. The controller has no reserve",
                                t[r[0]], t[r[-1]]))
    share = 1 - good.mean()
    if share > 0.1:
        fail("quality", f"{share:.0%} of the rows are rejected")
    run.good = good
    return run


def steady_points(run, vnom, exponent=1.0, min_time=0.5):
    # mean speed and mean normalized power at the end of each steady segment.
    out = []
    t, speed = run.t, run.velocity(0.1)
    y = run.data["power"] * (run.data["volts"] / vnom) ** exponent
    for i, s in enumerate(run.segments):
        if s["kind"] == "coast" or s["label"] in ("shoot", "ramp", "burst"):
            continue
        r = run.rows(i)
        if len(r) < 30 or t[r[-1]] - t[r[0]] < min_time + 0.2:
            continue
        r = r[(t[r] > t[r[-1]] - 1.0) & (t[r] < t[r[-1]] - 0.06) & run.good[r]]
        if len(r) < 20 or not np.isfinite(y[r]).all():
            continue
        if (run.data["power"][r] <= 0).mean() > 0.02:
            continue
        slope = np.polyfit(t[r] - t[r[0]], speed[r], 1)[0]
        ticks = run.data["ticks"][r]
        rpm = (ticks[-1] - ticks[0]) / (t[r[-1]] - t[r[0]]) / run.tps
        if rpm <= 0:
            continue
        # a small slope is corrected later with kA.
        out.append({"run": run.name, "seg": i, "rpm": float(rpm), "power": float(y[r].mean()), "accel": float(slope),
                    "volts": float(run.data["volts"][r].mean()), "raw_power": float(run.data["power"][r].mean()),
                    "sem": float(y[r].std() / np.sqrt(max(1, len(r) / 10)) + 1e-4)})
    return [p for p in out if abs(p["accel"]) < 0.015 * run.config["limits"]["maxRpm"]]
