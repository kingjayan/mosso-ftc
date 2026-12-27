import argparse
import contextlib
import json
import os
import sys
from pathlib import Path

from . import __version__, config, data, evaluate, export, feedforward, ident, lut, optimize, pipeline
from .robot import DEFAULT_URL, Robot, RobotError, check_version
from .store import Store, compare


def _floats(text):
    try:
        return [float(x) for x in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("use numbers with a comma between them, for example 2500,3200") from None


def _range(text):
    v = _floats(text)
    if len(v) != 2:
        raise argparse.ArgumentTypeError("use two numbers, for example 1500,4800")
    return v


def _port(text):
    if not (text.isdecimal() and 0 < int(text) < 65536):
        raise argparse.ArgumentTypeError("use a number from 1 to 65535")
    return int(text)


def _between(low, high):
    def number(text):
        with contextlib.suppress(ValueError):
            if low <= float(text) <= high:
                return float(text)
        raise argparse.ArgumentTypeError(f"use a number from {low} to {high}")
    return number


def _whole(text):
    if not text.isdecimal():
        raise argparse.ArgumentTypeError("use a whole number, 0 or more")
    return int(text)


def _weights(text):
    try:
        return {k.strip(): float(v) for k, v in (p.split("=") for p in text.split(","))}
    except ValueError:
        raise argparse.ArgumentTypeError("use a name and a number, for example recovery=5,effort=0.5") from None


def _names(text):
    return [x.strip() for x in text.split(",")]


def _bools(text):
    known = {"1": True, "true": True, "0": False, "false": False}
    if any(x.lower() not in known for x in _names(text)):
        raise argparse.ArgumentTypeError("use 1 or 0 for each motor, for example 1,0")
    return [known[x.lower()] for x in _names(text)]


def _bar(step, share):
    if sys.stderr.isatty():
        print(f"\r{step:<30} {share:4.0%} ", end="", file=sys.stderr, flush=True)


def _write(path, text):
    if path:
        Path(path).write_text(text, "utf-8")
        print(f"wrote {path}")
    else:
        print(text)


def cmd_motors(a, store):
    for k, m in config.motors().items():
        print(f"{k:<20} {m['name']:<40} {m['free_rpm']} RPM  {m['stall_nm']} Nm  {m['ticks_per_rev']} ticks/turn  {m['note']}")


def cmd_new(a, store):
    if a.encoder and not a.encoder_ticks:
        raise ValueError("an external encoder needs --encoder-ticks, the ticks for each turn of the encoder")
    hw = {"motors": a.names, "reversed": a.reversed or [False] * len(a.names),
          "encoder": a.encoder or "", "encoderReversed": a.encoder_reversed, "brake": False}
    c = config.new(a.motor, a.ratio, a.max_rpm, a.encoder_ticks, a.encoder_on_flywheel, a.free_rpm, a.free_volts, hardware=hw)
    config.save(c, a.out)
    print(f"wrote {a.out}")


def cmd_check(a, store):
    bad = False
    for f in a.files:
        r = data.read(f)
        t = evaluate.timing(r)
        print(f"{r.name}: {'usable' if r.usable else 'NOT USABLE'}, {t['rows']} rows, loop {t['median_ms']:.1f} ms (95 %: {t['p95_ms']:.1f}, max {t['max_ms']:.1f}), "
              f"{r.good.mean():.1%} good")
        for i in r.issues:
            print("  " + str(i))
        bad |= not r.usable
    return 1 if bad else 0


def cmd_ident(a, store):
    m = ident.identify(pipeline.load_runs(a.files))
    _write(a.out, json.dumps(pipeline._clean(m.dict()), indent=2))


def cmd_ff(a, store):
    runs = [r for r in pipeline.load_runs(a.files) if r.usable]
    f = feedforward.regress(runs, a.volts, a.exponent)
    pts = feedforward.steady(runs, a.volts, a.exponent, f.kA)
    line = feedforward.operating_line(pts)
    print(json.dumps({"regression": f.dict(), "operating": line and {"kS": line[0], "kV": line[1]}, "steady_points": len(pts)}, indent=2))


def cmd_lut(a, store):
    runs = [r for r in pipeline.load_runs(a.files) if r.usable]
    pts = feedforward.steady(runs, a.volts, a.exponent)
    line = feedforward.operating_line(pts)
    if not line:
        raise ValueError("the steady points do not cover a sufficient speed range")
    lo, hi = a.range or (pts[0]["rpm"], pts[-1]["rpm"])
    t = lut.build(pts, line, lo, hi, a.nodes)
    t["next_speeds"] = lut.next_speeds(pts, lo, hi)
    _write(a.out, json.dumps({"kS": line[0], "kV": line[1], **t}, indent=2))


def _tune_args(a):
    return dict(controller=a.controller, speeds=a.speeds, params=a.params, weights=a.weights, effort=a.effort, ff_mode=a.ff, voltage=a.voltage,
                drop=a.drop, seed=a.seed, name=a.name, presets=tuple(dict.fromkeys(a.presets)))


def _finish(r, store):
    if sys.stderr.isatty():
        print(file=sys.stderr)
    print(store.file(r["id"], "report.txt").read_text("utf-8"))
    print(f"files: {store.root / r['id']}")


def cmd_tune(a, store):
    base = config.load(a.config) if a.config else None
    prev = store.load(a.previous) if a.previous else None
    _finish(pipeline.tune(store, a.files, base=base, previous=prev, progress=_bar, **_tune_args(a)), store)


def cmd_validate(a, store):
    _finish(pipeline.validate(store, a.id, a.files), store)


def cmd_refine(a, store):
    fb = []
    if a.rating or a.tags or a.reject:
        r = store.load(a.id)
        fb = [{"candidate": r["candidates"][r["chosen"]]["name"], "rating": a.rating, "tags": a.tags or [], "reject": a.reject}]
    _finish(pipeline.refine(store, a.id, a.files, fb, _bar, effort=a.effort), store)


def cmd_compare(a, store):
    c = compare([store.load(i) for i in a.ids])
    if a.json:
        print(json.dumps(c, indent=2))
        return
    keys = list(c["rows"][0])
    for k in keys:
        cells = []
        for r in c["rows"]:
            v = r[k]
            cells.append("-" if v is None else f"{v:.4g}" if isinstance(v, float) else " ".join(f"{x:.4g}" for x in v) if isinstance(v, list) else str(v))
        print(f"{k:<24}" + "".join(f"{x:<32}" for x in cells))
    for w in c["warnings"]:
        print("NOT THE SAME CONDITIONS: " + w)


def cmd_list(a, store):
    if a.json:
        print(json.dumps(store.list(), indent=2))
        return
    results = store.list()
    if not results:
        print(f"no results in {store.root.resolve()}", file=sys.stderr)
    for r in results:
        print(f"{r['id']:<34} {r['controller']:<7} simulated {r['simulated'] or 0:.3f}  robot {'-' if r['measured'] is None else format(r['measured'], '.3f')}  {r['evidence']}  {r['motor']}")


def cmd_delete(a, store):
    for i in a.ids:
        store.delete("recording" if i.endswith(".csv") else "result", i)
        print(f"deleted {i}")


def cmd_export(a, store):
    c = config.load(a.source) if a.source.endswith(".json") else store.load(a.source)["config"]
    java = a.java or (a.out or "").endswith(".java")
    _write(a.out, export.java(c, a.package, Path(a.out).stem if a.out else "TunedFlywheel") if java else json.dumps(c, indent=2))


def _confirm(a, task="Remove balls and keep clear."):
    print("WARNING: the flywheel will turn at high speed. " + task)
    return a.yes or input("Type yes to start: ").strip().lower() == "yes"


def cmd_robot(a, store):
    robot = Robot(a.robot)
    if a.action == "state":
        s = robot.state(1 << 60)
        s.pop("rows", None)
        print(json.dumps(s, indent=2))
    elif a.action == "push":
        if a.item.endswith(".json"):
            robot.push(config.load(a.item))
        else:
            robot.push_result(store.load(a.item))
        print("config sent")
    elif a.action == "pull":
        have = set(store.raw_files())
        names = [a.item] if a.item else [n for n in robot.runs() if n not in have]
        if not names:
            print("no new recordings", file=sys.stderr)
        for n in names:
            print(store.add_raw(n, robot.fetch(n)))
    elif a.action == "undo":
        robot.undo()
        print("the robot uses its last config again")
    elif a.action == "stop":
        robot.stop()
        print("stop sent")
    elif a.action == "run":
        store.ready()
        if not _confirm(a, *(["Keep clear. Feed single balls, 1 s apart or more."] if a.item == "shoot" else [])):
            return 1
        extra = {"rpm": a.speeds} if a.speeds else {}
        name, text = robot.run(a.item, lambda s: _bar(s["segment"], 0), **extra)
        print(store.add_raw(name, text))


def cmd_auto(a, store):
    from .autotune import AutoTune

    print(f"Start the mosso tuner OpMode at {a.robot}.")
    if not _confirm(a):
        return 1
    robot = Robot(a.robot, tries=4)
    check_version(robot.state(1 << 60))
    t = AutoTune(store, robot, a.controller or "custom", a.speeds, a.effort, tuple(dict.fromkeys(a.presets)), not a.no_shooting,
                 a.shoot_seconds, max_refine=a.max_refine, ff_mode=a.ff, voltage=a.voltage, name=a.name, weights=a.weights)

    def ask(kind, text):
        print("\n" + text)
        if kind != "rate":
            t.answer({"action": "continue" if input("Start? [y/N] ").lower() == "y" else "skip"})
            return
        while True:
            rating = input("Rating 1-5 (empty = none): ").strip()
            tags = input(f"Problems ({', '.join(pipeline.TAGS)}; empty = none): ").strip()
            fb = {"rating": int(rating) if rating.isdecimal() else rating or None, "tags": [x.strip() for x in tags.split(",") if x.strip()]}
            try:
                pipeline.feedback_weights(optimize.WEIGHTS, [fb])
                break
            except ValueError as e:
                print(e)
        again = input("Refine again? [y/N] ").lower() == "y"
        t.answer({"action": "refine" if again else "accept", "feedback": fb})

    t.on_wait = ask
    say = t.say

    def show(step, progress=None, detail=""):
        if step != t.status["step"]:
            print(step)
        say(step, progress, detail)

    t.say = show
    s = t.run()
    if s["error"]:
        raise RobotError(s["error"] + (f". The last validated result is {s['result']}" if s["result"] else ""))
    _finish(store.load(s["result"]), store)


def cmd_serve(a, store):
    from .server import serve

    serve(store, a.port, a.robot, not a.no_browser)


def parser():
    p = argparse.ArgumentParser(prog="mosso", description="mosso, a flywheel tuner for FTC robots")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--runs", default="runs", help="folder for data and results")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, fn, text):
        s = sub.add_parser(name, help=text, description=text)
        s.set_defaults(fn=fn)
        s.add_argument("--runs", default=argparse.SUPPRESS, help="folder for data and results")
        return s

    def tuning(s):
        s.add_argument("--controller", choices=("custom", "hub"), help="custom runs in the robot code. hub is the PIDF of the hub")
        s.add_argument("--speeds", type=_floats, help="RPM, for example 2500,3200,4000")
        s.add_argument("--weights", type=_weights, help="for example recovery=5,effort=0.5")
        s.add_argument("--effort", choices=tuple(optimize.EFFORT), default="normal", help="a longer search tries more gains")
        s.add_argument("--ff", choices=("auto", "regression", "lut", "regression_lut"), default="auto", help="feedforward mode")
        s.add_argument("--voltage", default="auto", help="auto, off or an exponent")
        s.add_argument("--presets", type=_names, default="balanced", help="balanced,fast,smooth")
        s.add_argument("--name", default="tuned", help="name of the result")

    add("motors", cmd_motors, "show the motor profiles")
    s = add("new", cmd_new, "make a robot config")
    s.add_argument("--motor", default="gobilda-5203-6000", help="a name from mosso motors, or your own name with --free-rpm and --encoder-ticks")
    s.add_argument("--free-rpm", type=float, help="motor speed with no load, in RPM")
    s.add_argument("--free-volts", type=float, default=12.0, help="battery voltage for --free-rpm. Default: 12")
    s.add_argument("--ratio", type=float, default=1.0, help="flywheel turns for each motor turn")
    s.add_argument("--max-rpm", type=float, help="speed limit of the flywheel. Default: 80 %% of its top speed")
    s.add_argument("--names", type=_names, default=["flywheel"], help="motor names in the robot configuration")
    s.add_argument("--reversed", type=_bools, help="1 or 0 for each motor, for example 1,0")
    s.add_argument("--encoder", help="motor port name of an external encoder")
    s.add_argument("--encoder-ticks", type=float, help="encoder ticks for each turn")
    s.add_argument("--encoder-on-flywheel", action="store_true", help="the encoder turns with the flywheel, not with the motor")
    s.add_argument("--encoder-reversed", action="store_true", help="the encoder counts down in the shooting direction")
    s.add_argument("-o", "--out", default="flywheel.json", help="file to write. Default: flywheel.json")
    s = add("check", cmd_check, "examine log files")
    s.add_argument("files", nargs="+", help="CSV log files")
    s = add("ident", cmd_ident, "fit the plant model")
    s.add_argument("files", nargs="+", help="CSV log files")
    s.add_argument("-o", "--out", help="file to write. Default: show the text")
    for name, fn, text in (("ff", cmd_ff, "fit kS, kV and kA"), ("lut", cmd_lut, "make a feedforward table")):
        s = add(name, fn, text)
        s.add_argument("files", nargs="+", help="CSV log files")
        s.add_argument("--volts", type=_between(6, 16), default=12.0, help="battery voltage for the values. Default: 12")
        s.add_argument("--exponent", type=_between(0, 1.5), default=1.0, help="voltage exponent. 0 = ignore voltage")
        if name == "lut":
            s.add_argument("--range", type=_range, help="RPM limits, for example 1500,4800")
            s.add_argument("--nodes", type=int, default=12, help="number of points in the table. Default: 12")
            s.add_argument("-o", "--out", help="file to write. Default: show the text")
    s = add("tune", cmd_tune, "optimize a controller from log files")
    s.add_argument("files", nargs="+", help="CSV log files")
    s.add_argument("--config", help="start config. Default: the config in the log")
    s.add_argument("--params", help=f"parameters or groups: {', '.join(optimize.GROUPS)}")
    s.add_argument("--drop", type=float, help="speed loss of one shot, for example 0.12")
    s.add_argument("--seed", type=_whole, default=0, help="number for the random conditions. The same number gives the same result")
    s.add_argument("--previous", help="result id for the comparison in the report")
    tuning(s)
    s = add("validate", cmd_validate, "add physical runs to a result")
    s.add_argument("id", help="result id from mosso list")
    s.add_argument("files", nargs="+", help="CSV log files")
    s = add("refine", cmd_refine, "tune again with more data or driver feedback")
    s.add_argument("id", help="result id from mosso list")
    s.add_argument("files", nargs="*", help="more CSV log files")
    s.add_argument("--effort", choices=tuple(optimize.EFFORT), help="a longer search tries more gains. Default: the same as before")
    s.add_argument("--rating", type=int, choices=range(1, 6), help="1 to 5. 5 is good")
    s.add_argument("--tags", type=_names, help="problems that you saw: " + ", ".join(pipeline.TAGS))
    s.add_argument("--reject", action="store_true", help="do not select this version again if there is a different one")
    s = add("compare", cmd_compare, "compare results")
    s.add_argument("ids", nargs="+", help="result ids from mosso list")
    s.add_argument("--json", action="store_true", help="write JSON")
    s = add("list", cmd_list, "show the saved results")
    s.add_argument("--json", action="store_true", help="write JSON")
    s = add("delete", cmd_delete, "delete results or recordings from the computer")
    s.add_argument("ids", nargs="+", help="result id or CSV name")
    s = add("export", cmd_export, "write a config or Java file")
    s.add_argument("source", help="result id or config file")
    s.add_argument("--java", action="store_true", help="write Java. A file name with .java does the same")
    s.add_argument("--package", default="org.firstinspires.ftc.teamcode", help="Java package of the file")
    s.add_argument("-o", "--out", help="file to write. Default: show the text")
    s = add("robot", cmd_robot, "talk to the robot")
    s.add_argument("action", choices=("state", "push", "undo", "pull", "run", "stop"), help="what to do")
    s.add_argument("item", nargs="?", help="push: id or file. pull: file name. run: characterize, validate, holds or shoot")
    s.add_argument("--speeds", type=_floats, help="run: RPM, for example 2500,3200")
    s.add_argument("--robot", default=os.environ.get("MOSSO_ROBOT") or DEFAULT_URL, help="robot address. MOSSO_ROBOT sets the default")
    s.add_argument("--yes", action="store_true", help="do not ask before the start")
    s = add("auto", cmd_auto, "do the complete workflow with the robot")
    s.add_argument("--robot", default=os.environ.get("MOSSO_ROBOT") or DEFAULT_URL, help="robot address. MOSSO_ROBOT sets the default")
    s.add_argument("--no-shooting", action="store_true", help="no test with balls")
    s.add_argument("--shoot-seconds", type=float, default=40, help="time at each speed in the shooting test")
    s.add_argument("--max-refine", type=_whole, default=2, help="maximum number of extra searches")
    s.add_argument("--yes", action="store_true", help="do not ask before the start")
    tuning(s)
    s = add("serve", cmd_serve, "start the local web page")
    s.add_argument("--port", type=_port, default=8787, help="port of the web page. Default: 8787")
    s.add_argument("--robot", default=os.environ.get("MOSSO_ROBOT") or DEFAULT_URL, help="robot address. MOSSO_ROBOT sets the default")
    s.add_argument("--no-browser", action="store_true", help="do not open the browser")
    return p


def main(argv=None):
    p = parser()
    a = p.parse_args(argv)
    if a.command == "robot" and a.action in ("push", "run") and not a.item:
        p.error(f"robot {a.action} needs an item")
    try:
        return a.fn(a, Store(a.runs)) or 0
    except (ValueError, RobotError, OSError) as e:
        print(f"error: {config.plain(e)}", file=sys.stderr)
        return 1
    except EOFError:
        print("error: there is no keyboard input. Use --yes, and --no-shooting for auto", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
