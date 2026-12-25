from dataclasses import astuple, dataclass

import numpy as np
from numba import njit, prange

# controller vector
(KP, KI, KD, IZONE, IMAX, MODE, KS, KV, KA, MAXACC, SOURCE, WINDOW, TAUV, TAUD, VNOM, GAMMA, UMIN, UMAX, MAXRPM,
 HUB, HP, HI, HD, HF, TPS) = range(25)
NK = 25
MODES = ("regression", "lut", "regression_lut")

# controller state
S_FRESH, S_T, S_VEL, S_ACC, S_REF, S_INT, S_OUT, S_STALL, S_FAULT, S_TURN, S_FAST, S_LOST = range(12)
NS = 12
# the ball touches the wheel for this time. docs/reference.md gives the source.
CONTACT = 0.03
HOLD = 0.2


@dataclass
class Plant:
    # rpm/s = a * current_term - friction. current_term = power * volts - ke * rpm. Braking current is times brake.
    a: float
    ke: float
    c0: float
    c1: float
    c2: float
    brake: float = 1.0
    # volts lost for each volt of current_term at full power
    sag: float = 0.0
    # time from the encoder read to the motor write: half a bulk read, then one write
    delay: float = 0.005
    # firmware PIDF period. one secondary source gives 50 ms. REV does not publish it.
    hub_cycle: float = 0.05

    def vec(self):
        return np.array(astuple(self), dtype=float)

    def friction(self, rpm):
        return self.c0 + self.c1 * rpm + self.c2 * rpm * rpm

    def steady_volts(self, rpm):
        return self.ke * rpm + self.friction(rpm) / self.a


def pack(c):
    from .config import tps_per_rpm

    k = np.zeros(NK)
    g, f, e, v, h, lim = c["gains"], c["feedforward"], c["filter"], c["voltage"], c["hub"], c["limits"]
    k[[KP, KI, KD, IZONE, IMAX]] = g["kP"], g["kI"], g["kD"], g["iZone"], g["iMax"]
    k[[MODE, KS, KV, KA, MAXACC]] = MODES.index(f["mode"]), f["kS"], f["kV"], f["kA"], f["maxAccel"]
    k[[SOURCE, WINDOW, TAUV, TAUD]] = e["source"] == "position", e["windowS"], e["velocityTauS"], e["derivativeTauS"]
    k[[VNOM, GAMMA, UMIN, UMAX, MAXRPM]] = v["nominal"], v["exponent"], lim["minPower"], lim["maxPower"], lim["maxRpm"]
    k[[HUB, HP, HI, HD, HF]] = c["controller"] == "hub", h["p"], h["i"], h["d"], h["f"]
    k[TPS] = tps_per_rpm(c)
    return k


def lut_arrays(c):
    x, y = np.array(c["lut"]["rpm"], float), np.array(c["lut"]["power"], float)
    return (x, y) if len(x) > 1 else (np.array([0.0, 1.0]), np.zeros(2))


@njit(cache=True)
def lut_get(x, y, q, extend):
    n = len(x)
    if not extend:
        if q <= x[0]:
            return y[0]
        if q >= x[n - 1]:
            return y[n - 1]
    i = 0
    while i < n - 2 and q > x[i + 1]:
        i += 1
    f = (q - x[i]) / (x[i + 1] - x[i])
    return y[i] + f * (y[i + 1] - y[i])


@njit(cache=True)
def _gain(dt, tau):
    return 1.0 if tau <= 0 else 1 - np.exp(-dt / tau)


@njit(cache=True)
def new_state():
    s = np.zeros(NS)
    s[S_FRESH] = 1
    s[S_FAST] = 0.3
    return s


# same steps as FlywheelController.update. testdata/parity.json checks this.
@njit(cache=True)
def controller_step(s, k, lx, ly, t, meas, volts, goal):
    dt = 0.0 if s[S_FRESH] else t - s[S_T]
    if dt < 0 or dt > 0.25:
        s[S_FRESH] = 1
        dt = 0.0
    s[S_T] = t
    if s[S_FRESH]:
        s[S_VEL] = meas
        s[S_ACC] = 0
        s[S_REF] = max(0.0, meas)
        s[S_FRESH] = 0
    elif dt > 0:
        prev = s[S_VEL]
        s[S_VEL] += _gain(dt, k[TAUV]) * (meas - prev)
        s[S_ACC] += _gain(dt, k[TAUD]) * ((s[S_VEL] - prev) / dt - s[S_ACC])
    if goal == 0:
        s[S_OUT] = 0
        return 0.0
    ref_acc = 0.0
    if k[MAXACC] > 0:
        step = k[MAXACC] * dt
        nxt = s[S_REF] + max(-step, min(step, goal - s[S_REF]))
        if dt > 0:
            ref_acc = (nxt - s[S_REF]) / dt
        s[S_REF] = nxt
    else:
        s[S_REF] = goal
    ref = s[S_REF]
    if k[MODE] == 1:
        ff = lut_get(lx, ly, ref, True)
    elif k[MODE] == 2:
        ff = k[KS] + k[KV] * ref + lut_get(lx, ly, ref, False)
    else:
        ff = k[KS] + k[KV] * ref
    ff += k[KA] * ref_acc
    scale = 1.0
    if k[GAMMA] != 0 and 6 < volts < 16:
        scale = (k[VNOM] / volts) ** k[GAMMA]

    push = s[S_OUT] > 0.3 or (k[HUB] and goal > 0.1 * k[MAXRPM])
    stalled = push and abs(s[S_VEL]) < 0.01 * k[MAXRPM]
    s[S_STALL] = s[S_STALL] + dt if stalled else 0.0
    s[S_FAST] = 0.0 if abs(meas) > 0.2 * k[MAXRPM] else s[S_FAST] + dt
    lost = abs(meas) < 0.01 * k[MAXRPM] and goal > 0.1 * k[MAXRPM] and s[S_FAST] < 0.3
    s[S_LOST] = s[S_LOST] + dt if lost else 0.0
    if s[S_STALL] > 1.0 or s[S_LOST] > 0.05:
        s[S_FAULT] = 1
    s[S_TURN] = s[S_TURN] + dt if s[S_FAULT] and abs(s[S_VEL]) > 0.05 * k[MAXRPM] else 0.0
    if s[S_TURN] > 0.2:
        s[S_FAULT] = 0
        s[S_INT] = 0
    if s[S_FAULT]:
        s[S_OUT] = max(k[UMIN], min(k[UMAX], ff * scale))
        return s[S_OUT]
    if s[S_VEL] > 1.2 * k[MAXRPM]:
        s[S_INT] = 0
        s[S_OUT] = 0
        return 0.0
    e = ref - s[S_VEL]
    outside = k[IZONE] > 0 and abs(e) > k[IZONE]
    if k[KI] == 0 or outside:
        s[S_INT] = 0
    want = scale * (ff + k[KP] * e + s[S_INT] + k[KD] * (ref_acc - s[S_ACC]))
    s[S_OUT] = max(k[UMIN], min(k[UMAX], want))
    windup = (want > k[UMAX] and e > 0) or (want < k[UMIN] and e < 0)
    if k[KI] > 0 and not windup and not outside:
        s[S_INT] = max(-k[IMAX], min(k[IMAX], s[S_INT] + k[KI] * e * dt))
    return s[S_OUT]


# same steps as VelocityEstimator.update, on the last n samples.
@njit(cache=True)
def window_velocity(t, p, n, window):
    if n < 1:
        return 0.0
    j = n
    while j > 0 and n - j < 127:
        j -= 1
        if t[n] - t[j] >= window - 1e-9:
            break
    return (p[n] - p[j]) / (t[n] - t[j])


# returns bus volts for an open-circuit voltage.
@njit(cache=True)
def bus_volts(p, voc, u, w):
    if u * voc - p[1] * w <= 0:
        return voc
    return (voc + p[6] * u * p[1] * w) / (1 + p[6] * u * u)


@njit(cache=True)
def derivative(p, u, volts, w, shot=0.0):
    e = 0.0 if u == 0 else u * volts - p[1] * w
    if e < 0:
        e *= p[5]
    s = np.tanh(w / 20)
    return p[0] * e - (p[2] * s + p[3] * w + p[4] * w * abs(w)) - shot * w


# one closed-loop run. dts, goals, noise and shots have one value for each control loop.
@njit(cache=True)
def simulate(k, lx, ly, p, voc, w0, dts, goals, shots, read_jitter, volt_noise, phase):
    n = len(dts)
    out = np.zeros((n, 5))
    ts = np.zeros(n)
    ticks = np.zeros(n)
    ring = np.zeros(6)
    at = 0
    tps = k[TPS]
    t, w, theta = 0.0, w0, phase
    for i in range(6):
        ring[i] = np.floor(theta - (5 - i) * 0.01 * w * tps)
    at = 5
    next_ring = 0.01
    next_hub = 0.0
    hub_sum = 0.0
    hub_last = 0.0
    hub_f = -1.0
    u = 0.0
    # commands wait in a queue, because the delay can be longer than one loop.
    cmds = np.zeros(n)
    sent = 0
    s = new_state()
    shot, shot_end = 0.0, 0.0
    for i in range(n):
        if shots[i] > 0:
            shot = -np.log(1 - shots[i]) / CONTACT
            shot_end = t + CONTACT
        volts = bus_volts(p, voc, u, w) + volt_noise[i]
        ts[i] = t
        ticks[i] = np.floor(theta + read_jitter[i] * w * tps)
        hub_v = (ring[at] - ring[(at + 1) % 6]) / 0.05
        meas = (window_velocity(ts, ticks, i, k[WINDOW]) if k[SOURCE] else hub_v) / tps
        nxt = controller_step(s, k, lx, ly, t, meas, volts, goals[i])
        hub = k[HUB] and goals[i] > 0
        if hub:
            scale = (k[VNOM] / volts) ** k[GAMMA] if k[GAMMA] != 0 else 1.0
            if hub_f < 0 or abs(k[HF] * scale - hub_f) > 0.01 * k[HF]:
                hub_f = k[HF] * scale
            sent = i + 1
        cmds[i] = nxt
        out[i, 0], out[i, 1], out[i, 2], out[i, 3], out[i, 4] = t, w, s[S_VEL], u, volts

        left = dts[i]
        while left > 1e-9:
            h = min(0.002, left)
            while sent <= i and t >= ts[sent] + p[7] - 1e-7:
                u = cmds[sent]
                sent += 1
            if sent <= i:
                h = min(h, max(1e-6, ts[sent] + p[7] - t))
            if hub:
                if t >= next_hub:
                    next_hub = t + p[8]
                    goal = np.rint(goals[i] * tps)
                    e = goal - (ring[at] - ring[(at + 1) % 6]) / 0.05
                    hub_sum += e
                    cmd = k[HP] * e + k[HI] * hub_sum + k[HD] * (e - hub_last) + hub_f * goal
                    hub_last = e
                    u = max(-1.0, min(1.0, cmd / 32767))
            v = bus_volts(p, voc, u, w)
            pull = shot if t < shot_end - 1e-7 else 0.0
            if pull:
                h = min(h, shot_end - t)
            k1 = derivative(p, u, v, w, pull)
            k2 = derivative(p, u, v, w + 0.5 * h * k1, pull)
            theta += h * (w + 0.5 * h * k1) * tps
            w += h * k2
            t += h
            left -= h
            while t >= next_ring:
                next_ring += 0.01
                at = (at + 1) % 6
                ring[at] = np.floor(theta)
    return out


# open-loop replay of a log. returns encoder position in ticks at each row.
@njit(cache=True)
def replay(p, t, power, volts, tps, w0):
    n = len(t)
    theta = np.zeros(n)
    speed = np.zeros(n)
    w = w0
    u = 0.0
    sent = 0
    now = t[0]
    for i in range(n - 1):
        speed[i] = w
        left = t[i + 1] - t[i]
        now = t[i]
        v = volts[i + 1]
        x = theta[i]
        while left > 1e-9:
            h = min(0.004, left)
            while sent <= i and now >= t[sent] + p[7] - 1e-7:
                u = power[sent]
                sent += 1
            if sent <= i:
                h = min(h, max(1e-6, t[sent] + p[7] - now))
            k1 = derivative(p, u, v, w)
            x += h * (w + 0.5 * h * k1) * tps
            w += h * derivative(p, u, v, w + 0.5 * h * k1)
            left -= h
            now += h
        theta[i + 1] = x
    speed[n - 1] = w
    return theta, speed


# time to go from w0 to goal at full power, or with no power if goal is lower. this is the physical limit.
@njit(cache=True)
def best_time(p, voc, umax, w0, goal):
    w, t = w0, 0.0
    up = goal > w0
    u = umax if up else 0.0
    while (w < goal if up else w > goal) and t < 20:
        w += 0.002 * derivative(p, u, bus_volts(p, voc, u, w), w)
        t += 0.002
    return t


# recovery time and speed loss of one shot, if the motor has full power from the first contact.
@njit(cache=True)
def best_shot(p, voc, umax, goal, back, drop):
    shot = -np.log(1 - drop) / CONTACT
    w, t = goal, 0.0
    while t < CONTACT - 1e-9:
        w += 0.001 * derivative(p, umax, bus_volts(p, voc, umax, w), w, shot)
        t += 0.001
    return t + best_time(p, voc, umax, w, back) if w < back else 0.0, max(0.0, 1 - w / goal)


M_RISE, M_SETTLE, M_OVER, M_SSE, M_OSC, M_RECOVER, M_DIP, M_EFFORT, M_POWER = range(9)
METRICS = ("rise", "settle", "overshoot", "steady_error", "oscillation", "recovery", "dip", "effort", "power")
SCALES = np.array([0.1, 0.3, 0.01, 0.005, 0.004, 0.08, 0.01, 0.03, 0.5])


# time when the speed enters the band and stays for HOLD. one noise peak later does not count.
@njit(cache=True)
def time_in_band(t, w, goal, band, a, end):
    enter = -1.0
    for i in range(a, len(t)):
        if t[i] >= end:
            break
        if abs(w[i] / goal - 1) > band:
            enter = -1.0
        elif enter < 0:
            enter = t[i]
        elif t[i] - enter >= HOLD:
            return enter
    return end


# raw metrics of one run: a step at t=0, then shots at shot_t. times in s, speeds as a share of goal.
@njit(cache=True)
def measure(t, w, u, goal, band, shot_t, limit_rise, limit_recover, limit_dip, up):
    n = len(t)
    first = shot_t[0] if len(shot_t) else t[n - 1] + 1e-6
    m = np.zeros(9)
    rise = first
    settle = time_in_band(t, w, goal, band, 0, first)
    risen = False
    peak = 0.0
    n1 = 0
    s1 = s2 = eff = pw = 0.0
    for i in range(n):
        if t[i] >= first:
            break
        err = w[i] / goal - 1
        if not risen and (abs(err) <= 0.03 or (up and err > 0)):
            risen = True
            rise = t[i]
        if risen:
            peak = max(peak, err if up else -err)
        if t[i] >= first - 0.6:
            n1 += 1
            s1 += err
            s2 += err * err
            pw += u[i]
            if i > 0:
                eff += abs(u[i] - u[i - 1])
    m[M_RISE] = max(0.0, rise - limit_rise)
    m[M_SETTLE] = max(0.0, settle - limit_rise)
    m[M_OVER] = max(0.0, peak - 0.002)
    if n1:
        m[M_SSE] = abs(s1 / n1)
        m[M_OSC] = np.sqrt(max(0.0, s2 / n1 - (s1 / n1) ** 2))
        m[M_EFFORT] = eff / n1
        m[M_POWER] = pw / n1
    ns = len(shot_t)
    for j in range(ns):
        end = shot_t[j + 1] if j + 1 < ns else t[n - 1]
        a = np.searchsorted(t, shot_t[j])
        if a >= n:
            break
        low = w[a]
        back = time_in_band(t, w, goal, band, a, end)
        for i in range(a, n):
            if t[i] >= end:
                break
            low = min(low, w[i])
        m[M_RECOVER] += max(0.0, back - shot_t[j] - limit_recover[j]) / ns
        m[M_DIP] += max(0.0, (w[a] - low) / goal - limit_dip[j]) / ns
    return m


@njit(cache=True, parallel=True)
def score_batch(ks, lxs, lys, plants, voc, w0, goals, dts, shots, shot_t, jitter, vnoise, phase, limit_rise,
                limit_recover, limit_dip, band, weights, scales):
    # ks: (candidate, NK). All other arrays have one row for each lane.
    nc, nl = len(ks), len(goals)
    costs = np.zeros((nc, nl))
    raw = np.zeros((nc, nl, 9))
    total = weights.sum()
    for c in prange(nc):
        for q in range(nl):
            g = np.full(dts.shape[1], goals[q])
            r = simulate(ks[c], lxs[c], lys[c], plants[q], voc[q], w0[q], dts[q], g, shots[q], jitter[q], vnoise[q],
                         phase[q])
            m = measure(r[:, 0], r[:, 1], r[:, 3], goals[q], band[q], shot_t[q], limit_rise[q], limit_recover[q], limit_dip[q],
                        w0[q] < goals[q])
            raw[c, q] = m
            cost = 0.0
            for j in range(9):
                cost += weights[j] * min(10.0, m[j] / scales[j])
            costs[c, q] = cost / total
    return costs, raw
