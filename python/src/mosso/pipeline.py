import contextlib
import hashlib
import math

from . import data, evaluate, export, feedforward, ident, lut, optimize, report
from .config import check, drive
from .store import compare

TAGS = {"slow": ("settle", "recovery", "rise"), "noisy": ("effort", "oscillation"), "overshoot": ("overshoot",),
        "drops": ("recovery", "dip"), "inaccurate": ("steady_error",)}
MISS = "the simulation misses the measured run by"


def load_runs(paths):
    runs = [data.read(p) for p in paths]
    if not any(r.usable for r in runs):
        raise ValueError("no usable data: " + "; ".join(str(i) for r in runs for i in r.issues if i.level == "error"))
    return runs


def feedback_weights(weights, feedback):
    # a tag increases its weights by 50 %, and by 0 to 100 % if there is a rating from 5 to 1. the limit is 3 x.
    out = dict(weights)
    for f in feedback:
        if (f.get("rating") or 1) not in range(1, 6):
            raise ValueError("the rating must be from 1 to 5")
        bad = set(f.get("tags", [])) - set(TAGS)
        if bad:
            raise ValueError(f"tag {', '.join(sorted(bad))} is not known. Use: {', '.join(TAGS)}")
        gain = 1.5 if not f.get("rating") else 1 + 0.25 * (5 - f["rating"])
        for tag in f.get("tags", []):
            for k in TAGS[tag]:
                out[k] = min(3 * max(weights[k], 0.5), max(out[k], 0.5) * gain)
    return out


def check_options(presets, weights, voltage):
    for p in presets:
        optimize.make_weights(p, weights)
    with contextlib.suppress(ValueError):
        if voltage in ("auto", "off") or 0 <= float(voltage) <= 1.5:
            return
    raise ValueError("voltage must be auto, off or a number from 0 to 1.5")


def check_speeds(c, speeds):
    # a very low speed is usually a value in a different unit.
    top = c["limits"]["maxRpm"]
    if not all(0.05 * top <= s <= top for s in speeds):
        raise ValueError(f"a target speed must be from {math.ceil(0.05 * top)} to {top:.0f} RPM of the flywheel")


def characterize(runs, vnom=12.0, voltage="auto", nodes=12):
    # only open-loop runs have a known power without feedback effects.
    usable = [r for r in runs if r.usable]
    known = [r for r in usable if r.config["controller"] == "custom" or r.plan in ("characterize", "open")]
    vx = feedforward.voltage_exponent(known, vnom)
    if voltage == "off":
        exponent, reason = 0.0, "off by the user"
    elif voltage == "auto" and vx["exponent"] is not None and vx["se"] < 0.15:
        exponent, reason = vx["exponent"], f"measured from {vx['points']} steady points, +/- {vx['se']:.2f}"
    elif voltage == "auto":
        why = vx.get("reason", f"standard error {vx.get('se', 0):.2f} is too large")
        exponent, reason = 1.0, f"motor equation. Not measured: {why}"
    else:
        exponent, reason = float(voltage), "value from the user"
    model = ident.identify(known)
    base = [r for r in known if any(s["kind"] == "power" for s in r.segments)] or known
    try:
        reg = feedforward.regress(base, vnom, exponent or 1.0)
    except ValueError as e:
        reg = None
        model.warnings.append(f"regression: {e}")
    points = feedforward.steady(known, vnom, exponent or 1.0, 1 / (model.plant.a * vnom))
    line = feedforward.operating_line(points)
    table = None
    if line and len(points) >= 4:
        lo, hi = points[0]["rpm"], min(points[-1]["rpm"], runs[0].config["limits"]["maxRpm"])
        table = lut.build(points, line, lo, hi, min(nodes, 2 * len(points)))
    return {"model": model, "regression": reg, "points": points, "line": line, "lut": table,
            "voltage": {**vx, "used": exponent, "reason": reason}}


def tune(store, paths, controller=None, speeds=None, params=None, presets=("balanced",), weights=None, effort="normal",
         ff_mode="auto", voltage="auto", drop=None, seed=0, base=None, feedback=(), name="tuned", previous=None, progress=None,
         refined_from=None):
    say = progress or (lambda *a: None)
    check_options(presets, weights, voltage)
    paths = list(dict.fromkeys(store.import_file(p) for p in paths))
    runs = load_runs(paths)
    if any(r.config["hardware"]["brake"] for r in runs):
        raise ValueError("the data has brake = true. Coast data is then not free motion. Set hardware.brake to false and record again")
    if drop is not None and not 0 < drop <= 0.5:
        raise ValueError("the shot drop must be more than 0 and not more than 0.5, for example 0.12")
    say("identify", 0.0)
    c = check(runs[-1].config if base is None else base)
    if len({r.simulated for r in runs}) > 1:
        raise ValueError("some files are from a simulated robot and some are from a real robot. Select one type")
    for r in runs:
        if drive(r.config) != drive(c):
            raise ValueError(f"{r.name} has a different motor, ratio, encoder or number of motors. Select files from one robot setup")
    if controller:
        c["controller"] = controller
    ch = characterize(runs, c["voltage"]["nominal"], voltage)
    model = ch["model"]
    c = optimize.with_feedforward(c, model, ch["line"], ch["lut"], ff_mode, ch["voltage"]["used"])
    speeds = [float(s) for s in (speeds or optimize.default_speeds(model, c))]
    check_speeds(c, speeds)
    shots = [x for r in runs if r.usable for x in evaluate.shooting(r)]
    seen = [y["drop"] for x in shots for y in x["list"]]
    if drop is not None:
        shot = {"value": float(drop), "source": "user"}
    elif len(seen) >= 3:
        # the motor adds speed during contact, so the real loss is a little larger than the measured drop.
        shot = {"value": float(min(0.4, sorted(seen)[int(0.75 * len(seen))])), "source": f"measured from {len(seen)} shots"}
    else:
        shot = {"value": optimize.SHOT_DROP, "source": "assumed"}
    main = feedback_weights(optimize.make_weights("balanced", weights), feedback)
    rejected = {f["candidate"] for f in feedback if f.get("reject")}
    found = []
    for i, preset in enumerate(presets):
        w = feedback_weights(optimize.make_weights(preset, weights), feedback)
        o = optimize.optimize(model, c, speeds, params, w, effort, shot["value"], seed,
                              progress=lambda f, v, i=i: say(f"optimize {presets[i]}", (i + min(f, 1)) / len(presets)))
        found.append((preset, o))
    say("check robustness", 1.0)
    configs = [o["config"] for _, o in found] + [found[0][1]["start"]]
    rob = optimize.robustness(model, configs, speeds, main, shot["value"], seed=seed + 1000)
    candidates = []
    for (preset, o), z in zip(found, rob):
        q = {**o["config"], "name": f"{name}-{preset}"}
        candidates.append({"name": preset, "config": q, "robust": z, "history": o["history"], "cost": o["cost"],
                           "at_limit": o["at_limit"]})
    order = sorted(range(len(candidates)), key=lambda i: (candidates[i]["name"] in rejected, candidates[i]["robust"]["fail_share"] > 0.02,
                                                          candidates[i]["robust"]["score"]))
    chosen = order[0]
    o = found[chosen][1]
    warnings = list(model.warnings)
    if ch["regression"]:
        warnings += ch["regression"].warnings
    # the fit changes a little with new data.
    fast = [s for s in speeds if s > 1.02 * optimize.fastest(model, c)]
    if fast:
        warnings.append(f"the motor cannot hold {', '.join(f'{s:.0f}' for s in fast)} RPM. It holds up to {optimize.fastest(model, c):.0f} RPM. "
                        "Use a lower speed or a different ratio")
    if candidates[chosen]["robust"]["fail_share"] > 0.02:
        warnings.append(f"the candidate fails in {candidates[chosen]['robust']['fail_share']:.0%} of the random conditions")
    if o["at_limit"]:
        warnings.append(f"these values are at a search limit: {', '.join(o['at_limit'])}")
    result = {
        "id": store.new_id(name), "config": candidates[chosen]["config"], "candidates": candidates, "chosen": chosen,
        "baseline": rob[-1], "speeds": speeds, "weights": main, "shot_drop": shot, "model": _clean(model.dict()),
        "regression": ch["regression"].dict() if ch["regression"] else None, "lut": ch["lut"], "points": ch["points"],
        "voltage": ch["voltage"], "optimizer": {k: o[k] for k in ("method", "seed", "effort", "evaluations", "params")},
        "simulated": runs[0].simulated, "feedback": list(feedback), "warnings": warnings, "refined_from": refined_from, "data": [_source(r, p) for r, p in zip(runs, paths)],
        "shooting": [], "measured": None, "prediction": None, "settings": {"voltage": voltage, "ff_mode": ff_mode, "drop": drop,
        "presets": list(presets), "params": params, "user_weights": weights, "speeds": speeds, "name": name},
    }
    result["config"]["meta"] = {"id": result["id"], "evidence": "simulation"}
    # runs that used these exact gains are physical evidence for this result.
    for r in runs:
        attach(result, r, model)
    return finish(store, result, previous)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, float) and o != o:
        return None
    return o


def _source(run, path):
    return {"name": path.name, "sha": hashlib.sha256(path.read_bytes()).hexdigest(), "plan": run.plan, "usable": run.usable,
            "issues": [str(i) for i in run.issues], "timing": evaluate.timing(run)}


def same_controller(a, b):
    keys = ("controller", "limits", "motor", "voltage") + (("hub",) if a["controller"] == "hub" else ("gains", "feedforward", "filter", "lut"))

    def close(x, y):
        if isinstance(x, dict):
            return all(close(v, y.get(k, v)) for k, v in x.items())
        if isinstance(x, list):
            return len(x) == len(y) and all(map(close, x, y))
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            return abs(x - y) <= 1e-9 + 1e-6 * abs(x)
        return x == y

    # the top speed does not change the controller.
    a = {**a, "motor": {k: v for k, v in a["motor"].items() if k != "freeRpm"}}
    return all(close(a[k], b[k]) for k in keys)


def attach(result, run, model):
    if not run.usable or not same_controller(result["config"], run.config):
        return False
    m = evaluate.measured(run, model, result["weights"])
    if m:
        result["warnings"] = [w for w in result["warnings"] if not w.startswith(MISS)]
        result["measured"] = m
        result["prediction"] = evaluate.prediction(run, model)
        result["config"]["meta"]["evidence"] = "simulated robot" if run.simulated else "measured"
        if result["prediction"] and result["prediction"]["rms_pct"] > 4:
            result["warnings"].append(f"{MISS} {result['prediction']['rms_pct']:.1f} %. Tune again with this run")
    s = evaluate.shooting(run)
    if s:
        result["shooting"] = s
    return bool(m or s)


def validate(store, run_id, paths):
    result = store.load(run_id)
    model = ident.Model.load(result["model"])
    used = same = 0
    for p in paths:
        p = store.import_file(p)
        run = data.read(p)
        if not run.usable:
            raise ValueError(f"{p.name} is not usable: " + "; ".join(str(i) for i in run.issues))
        same += same_controller(result["config"], run.config)
        if attach(result, run, model):
            used += 1
            if p.name not in [x["name"] for x in result["data"]]:
                result["data"].append(_source(run, p))
    if not used:
        if same:
            raise data.TooShort("the run is too short. It has no speed step or shot to measure")
        raise ValueError("no run used the gains, the limits and the motor of this result")
    return finish(store, result, None)


def refine(store, run_id, paths=(), feedback=(), progress=None, **changes):
    # fits the model again with all data, then optimizes again.
    old = store.load(run_id)
    files = [store.raw_path(d["name"]) for d in old["data"] if d["usable"]] + [p for p in paths]
    s = old["settings"]
    args = dict(controller=old["config"]["controller"], speeds=s["speeds"], params=s["params"], presets=tuple(s["presets"]),
                weights=s["user_weights"], ff_mode=s["ff_mode"], voltage=s["voltage"], drop=s["drop"], name=s["name"],
                effort=old["optimizer"]["effort"], seed=old["optimizer"]["seed"], base=old["config"])
    args.update({k: v for k, v in changes.items() if v is not None})
    return tune(store, files, feedback=old["feedback"] + list(feedback), previous=old, refined_from=run_id, progress=progress, **args)


def choose(store, run_id, index):
    result = store.load(run_id)
    if not 0 <= index < len(result["candidates"]):
        raise ValueError("the candidate does not exist")
    result["chosen"] = index
    result["config"] = {**result["candidates"][index]["config"], "meta": {"id": run_id, "evidence": "simulation"}}
    result["measured"], result["prediction"], result["shooting"] = None, None, []
    result["warnings"] = [w for w in result["warnings"] if not w.startswith(MISS)]
    model = ident.Model.load(result["model"])
    for d in result["data"]:
        attach(result, data.read(store.raw_path(d["name"])), model)
    return finish(store, result, None)


def finish(store, result, previous=None):
    if not previous and result.get("previous"):
        with contextlib.suppress(ValueError):
            previous = store.load(result["previous"]["id"])
    if previous:
        def score(r):
            return r["candidates"][r["chosen"]]["robust"]["score"], (r.get("measured") or {}).get("score")

        (s0, m0), (s1, m1) = score(previous), score(result)
        result["previous"] = {"id": previous["id"], "simulated": s0, "simulated_now": s1, "measured": m0, "measured_now": m1,
                              "warnings": compare([previous, result])["warnings"]}
    result["warnings"] = [w for w in result["warnings"] if not w.startswith("shot drop: ")]
    drops = [y["drop"] for x in result["shooting"] for y in x["list"]]
    if result["shot_drop"]["source"] == "assumed":
        text = "shot drop: assumed, because there is no shooting data"
        if len(drops) >= 3:
            typical = sorted(drops)[len(drops) // 2]
            text = f"shot drop: the optimizer assumed {result['shot_drop']['value']:.0%}, the shots show {typical:.0%}. Tune again to use it"
        result["warnings"].append(text)
    result["config"] = check(result["config"])
    store.save(result, report.text(result), export.java(result["config"]))
    return result
