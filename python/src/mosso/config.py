import copy
import json
import math
from importlib.resources import files
from pathlib import Path

SCHEMA = 1

DEFAULT = {
    "schema": SCHEMA,
    "name": "untuned",
    "hardware": {"motors": ["flywheel"], "reversed": [False], "encoder": "", "encoderReversed": False, "brake": False},
    "motor": {"model": "gobilda-5203-6000", "ticksPerRev": 28.0, "gearRatio": 1.0, "motorRatio": 1.0, "freeRpm": 6000.0},
    "limits": {"maxRpm": 5000.0, "minPower": 0.0, "maxPower": 1.0, "minVolts": 9.0},
    "controller": "custom",
    "gains": {"kP": 0.0, "kI": 0.0, "kD": 0.0, "iZone": 0.0, "iMax": 0.2},
    "feedforward": {"mode": "regression", "kS": 0.0, "kV": 0.0, "kA": 0.0, "maxAccel": 0.0},
    "lut": {"rpm": [], "power": []},
    "filter": {"source": "hub", "windowS": 0.03, "velocityTauS": 0.0, "derivativeTauS": 0.02},
    "voltage": {"nominal": 12.0, "exponent": 0.0},
    "hub": {"p": 0.0, "i": 0.0, "d": 0.0, "f": 0.0},
    "meta": {},
}
ITEMS = {"motors": "", "reversed": False, "rpm": 0.0, "power": 0.0}


def motors():
    return json.loads((files(__package__) / "motors.json").read_text("utf-8"))


def merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in extra.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def at_12_volts(rpm, volts):
    # motor speed without load is in proportion to voltage.
    rpm, volts = float(rpm), float(volts)
    if not 0 < rpm < math.inf:
        raise ValueError("the motor top speed must be more than 0")
    if not 6 <= volts <= 16:
        raise ValueError("the voltage of the motor top speed must be from 6 to 16 V")
    return rpm * 12 / volts


def new(model="gobilda-5203-6000", ratio=1.0, max_rpm=None, encoder_ticks=None, encoder_on_flywheel=False, free_rpm=None, free_volts=12.0, **sections):
    # ratio = flywheel turns for each motor turn. free_rpm = motor speed with no load at free_volts.
    profile = motors().get(model)
    if profile is None:
        if not (free_rpm and encoder_ticks):
            raise ValueError(f"motor {model} is not known. Known motors: {', '.join(motors())}. For a different motor, give its free speed and encoder ticks")
        profile = {}
    if not ratio > 0:
        raise ValueError("ratio must be more than 0")
    free = (at_12_volts(free_rpm, free_volts) if free_rpm else profile["free_rpm"]) * ratio
    c = merge(DEFAULT, sections)
    c["motor"] = {
        "model": model,
        "ticksPerRev": float(encoder_ticks or profile["ticks_per_rev"]),
        "gearRatio": 1.0 if encoder_on_flywheel else float(ratio),
        "motorRatio": float(ratio),
        "freeRpm": free,
    }
    c["limits"]["maxRpm"] = float(max_rpm or round(0.8 * free, 1))
    if c["limits"]["maxRpm"] * tps_per_rpm(c) > 32767:
        c["filter"]["source"] = "position"
    return check(c)


def tps_per_rpm(c):
    m = c["motor"]
    return m["ticksPerRev"] / m["gearRatio"] / 60.0


def plain(e):
    # an OSError has a number and Python words in its text.
    if not isinstance(e, OSError) or not e.strerror:
        return str(e)
    return f"{e.filename}: {e.strerror}" if e.filename else e.strerror


def problems(c):
    out = []

    def walk(o, path):
        for k, v in o.items():
            if isinstance(v, dict) and k != "meta":
                walk(v, f"{path}{k}.")
            elif any(isinstance(x, float) and not math.isfinite(x) for x in (v if isinstance(v, list) else [v])):
                out.append(f"{path}{k} is not finite")

    walk(c, "")
    if c["schema"] != SCHEMA:
        out.append(f"schema {c['schema']} is not supported")
    m, lim, f, lut = c["motor"], c["limits"], c["filter"], c["lut"]
    if len(c["hardware"]["motors"]) != len(c["hardware"]["reversed"]) or not c["hardware"]["motors"]:
        out.append("hardware.reversed must have one value for each motor")
    if "" in c["hardware"]["motors"] or len(set(c["hardware"]["motors"])) < len(c["hardware"]["motors"]):
        out.append("each motor needs its own name")
    if not (m["ticksPerRev"] > 0 and m["gearRatio"] > 0 and m["motorRatio"] > 0 and m["freeRpm"] > 0):
        out.append("motor values must be more than 0")
    if not lim["maxRpm"] > 0:
        out.append("limits.maxRpm must be more than 0")
    if not (0 < lim["maxPower"] <= 1 and -1 <= lim["minPower"] <= 0):
        out.append("power limits are not valid")
    if not 0 <= c["voltage"]["exponent"] <= 1.5 or not 6 <= c["voltage"]["nominal"] <= 16:
        out.append("voltage values are not valid")
    if any(v < 0 for v in (*c["gains"].values(), *c["hub"].values())):
        out.append("gains must not be negative")
    if c["controller"] not in ("custom", "hub") or f["source"] not in ("hub", "position"):
        out.append("controller or filter.source is not known")
    if f["windowS"] <= 0 or f["velocityTauS"] < 0 or f["derivativeTauS"] < 0:
        out.append("filter times are not valid")
    if c["feedforward"]["mode"] not in ("regression", "lut", "regression_lut"):
        out.append("feedforward.mode is not known")
    if len(lut["rpm"]) != len(lut["power"]) or any(b <= a for a, b in zip(lut["rpm"], lut["rpm"][1:])):
        out.append("lut must have equal lengths and increasing rpm")
    if c["feedforward"]["mode"] != "regression" and len(lut["rpm"]) < 2:
        out.append("lut mode needs 2 or more points")
    if not out and lim["maxRpm"] * tps_per_rpm(c) > 32767 and (f["source"] == "hub" or c["controller"] == "hub"):
        out.append("hub velocity overflows at maxRpm. Use the position source and the custom controller")
    h = c["hardware"]
    if c["controller"] == "hub" and (h["encoderReversed"] or h["encoder"] not in ("", *h["motors"][:1])):
        out.append("the hub controller uses only the motor encoder. Clear hardware.encoder and hardware.encoderReversed")
    if c["controller"] == "hub" and lim["maxPower"] < 1:
        out.append("the hub controller cannot limit power. Set limits.maxPower to 1")
    return out


def wrong_type(v, known):
    if isinstance(known, bool):
        return None if isinstance(v, bool) else "true or false"
    if isinstance(known, (int, float)):
        return None if isinstance(v, (int, float)) and not isinstance(v, bool) else "a number"
    return None if isinstance(v, type(known)) else {str: "text", list: "a list", dict: "an object"}[type(known)]


def unknown(c, known, path=""):
    out = []
    for k, v in c.items():
        if k not in known:
            out.append(f"{path}{k} is not known")
        elif need := wrong_type(v, known[k]):
            out.append(f"{path}{k} must be {need}")
        elif k != "meta" and isinstance(v, dict):
            out += unknown(v, known[k], f"{path}{k}.")
        elif isinstance(v, list) and (need := next(filter(None, (wrong_type(x, ITEMS[k]) for x in v)), None)):
            out.append(f"each value in {path}{k} must be {need}")
    return out


def check(c):
    if not isinstance(c, dict):
        raise ValueError("config: the file must have one JSON object")
    bad = unknown(c, DEFAULT)
    if bad:
        raise ValueError("config: " + "; ".join(bad))
    old = "motorRatio" not in c.get("motor", {})
    h = c.get("hardware", {})
    if "motors" in h and "reversed" not in h:
        c = merge(c, {"hardware": {"reversed": [False] * len(h["motors"])}})
    c = merge(DEFAULT, c)
    if old:
        c["motor"]["motorRatio"] = c["motor"]["gearRatio"]
    p = problems(c)
    if p:
        raise ValueError("config: " + "; ".join(p))
    return c


def drive(c):
    # the parts that make old gains and old data wrong when they change.
    m = c["motor"]
    return m["model"], *(round(m[k], 6) for k in ("ticksPerRev", "gearRatio", "motorRatio")), len(c["hardware"]["motors"])


def for_robot(c, robot):
    # the gains belong to the motors and the ratio. names, directions, limits and top speed belong to the robot.
    c = check(c)
    if drive(c) != drive(robot):
        raise ValueError("the robot setup has a different motor, ratio or number of motors than this result. Change the robot setup first")
    return check(merge(c, {"hardware": robot["hardware"], "limits": robot["limits"], "motor": {"freeRpm": robot["motor"]["freeRpm"]}}))


def load(path):
    text = Path(path).read_bytes()
    try:
        c = json.loads(text)
    except ValueError as e:
        raise ValueError(f"{path} is not a JSON file: {e}") from None
    return check(c)


def save(c, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(check(c), indent=2) + "\n", "utf-8")
