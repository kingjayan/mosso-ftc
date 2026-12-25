# A reference flywheel for the tests. It does not use flywheel_tuner.sim, and it can break the model rules.
import json
from dataclasses import dataclass

import numpy as np

from flywheel_tuner import config


@dataclass
class Truth:
    free_rpm: float = 5500.0
    stall_nm: float = 0.144
    stall_amps: float = 9.2
    inertia: float = 3.0e-4
    static_nm: float = 0.005
    viscous: float = 4e-6
    drag: float = 2e-8
    brake: float = 0.7
    ratio: float = 1.0
    ticks: float = 28.0
    volts: float = 12.7
    ohms: float = 0.08
    deadband: float = 0.0
    heating: float = 0.0
    slip_nm: float = 1e9
    wobble: float = 0.0

    @property
    def ke(self):
        return 12 / self.free_rpm

    @property
    def a(self):
        return self.stall_nm / 12 / self.inertia * 30 / np.pi

    def friction_rpm(self, rpm):
        w = rpm * np.pi / 30
        return (self.static_nm + self.viscous * w + self.drag * w * w) / self.inertia * 30 / np.pi


def characterize_segments(top, free):
    segs = []
    for f in (0.25, 0.4, 0.55, 0.7, 0.85, 1.0):
        p = min(1.0, 1.08 * f * top / free)
        segs.append(dict(label="hold", kind="power", **{"from": p, "to": p}, s=5.0))
    p = 1.08 * 0.4 * top / free
    segs.append(dict(label="down", kind="power", **{"from": p, "to": p}, s=5.0))
    for _ in range(2):
        segs.append(dict(label="burst", kind="power", **{"from": 1.0, "to": 1.0}, s=5.0, above=0.95 * top))
        segs.append(dict(label="coast", kind="coast", **{"from": 0.0, "to": 0.0}, s=8.0, below=0.05 * top))
    return segs


def record(truth, segments=None, c=None, loop=(0.007, 0.010), jitter=0.0002, seed=0, plan="characterize", shots=()):
    # Returns the log text that the robot would write.
    from flywheel_tuner import sim

    rng = np.random.default_rng(seed)
    c = c or config.new("gobilda-5203-6000", 1.0, 5000)
    top = c["limits"]["maxRpm"]
    segments = segments or characterize_segments(top, c["motor"]["freeRpm"])
    tps = config.tps_per_rpm(c)
    w, theta, t, heat, bus = 0.0, 0.0, 0.0, 1.0, truth.volts
    ring = [0.0] * 6
    ring_t = 0.0
    rows, seg, seg_t, u, amps = [], 0, 0.0, 0.0, 0.0
    k, (lx, ly), state = sim.pack(c), sim.lut_arrays(c), sim.new_state()
    ts, ticks = np.zeros(60000), np.zeros(60000)
    shots = list(shots)
    pull, pull_end = 0.0, 0.0
    n = 0
    h = 0.0005
    rpm = 30 / np.pi
    while True:
        s = segments[seg]
        now = w * rpm
        if t - seg_t >= s["s"] or (s.get("above") and now >= s["above"]) or (s.get("below") and now <= s["below"]):
            seg, seg_t = seg + 1, t
            if seg == len(segments):
                break
            s = segments[seg]
        if shots and t >= shots[0][0]:
            pull, pull_end = -np.log(1 - shots.pop(0)[1]) / 0.03, t + 0.03
        ts[n], ticks[n] = t, np.floor(theta + rng.normal(0, jitter) * w * rpm * tps)
        hub = (ring[-1] - ring[0]) / 0.05
        volts = bus + rng.normal(0, 0.02)
        goal = s["to"] if s["kind"] == "velocity" else 0.0
        meas = (sim.window_velocity(ts, ticks, n, k[sim.WINDOW]) if k[sim.SOURCE] else hub) / tps
        cmd = sim.controller_step(state, k, lx, ly, t, meas, volts, goal)
        new = cmd if goal else (s["to"] if s["kind"] == "power" else 0.0)
        rows.append((t, seg, goal, goal, hub, ticks[n], meas, new, volts, amps, 0))
        n += 1
        dt = rng.uniform(*loop)
        end, apply = t + dt, t + 0.003
        while t < end:
            if t >= apply:
                u = new
            if t >= ring_t:
                ring_t += 0.01
                ring = ring[1:] + [np.floor(theta)]
            drive = 0.0 if abs(u) < truth.deadband else u
            emf = truth.ke * w * rpm
            i = 0.0 if drive == 0 else (drive * bus - emf) / (12 / truth.stall_amps * heat)
            if i < 0:
                i *= truth.brake
            torque = np.clip(i * truth.stall_nm / truth.stall_amps, -truth.slip_nm, truth.slip_nm)
            loss = truth.static_nm * np.tanh(w / 2) + truth.viscous * w + truth.drag * w * w
            w += h * (torque - loss + truth.wobble * np.sin(theta / truth.ticks * 6 * np.pi)) / truth.inertia
            if t < pull_end:
                w -= h * pull * w
            theta += h * w * rpm * tps
            heat += h * i * i * truth.heating
            amps = abs(i)
            bus += h / 0.02 * (truth.volts - truth.ohms * max(0.0, i * drive) - bus)
            t += h
    head = dict(schema=1, name="test.csv", plan=plan, unix=0, simulated=True, config=c, segments=segments)
    body = "\n".join(",".join(f"{v:.5f}" for v in r) for r in rows)
    names = "t,seg,target,ref,hub_tps,ticks,vel,power,volts,amps,mark"
    return f"#{json.dumps(head)}\n{names}\n{body}\n#end,{len(rows)},ok\n"


def steps(*rpm, s=3.0):
    return [dict(label="step", kind="velocity", **{"from": float(r), "to": float(r)}, s=s) for r in rpm]
