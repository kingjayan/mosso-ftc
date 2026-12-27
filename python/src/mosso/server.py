import contextlib
import json
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

import numpy as np

from . import __version__, config, data, evaluate, ident, optimize, pipeline
from .autotune import AutoTune, Cancelled
from .robot import NotInstalled, Robot, RobotError, check_version, version_problem
from .sim import replay
from .store import compare

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/figtree.woff2": ("figtree.woff2", "font/woff2"),
          **{f"/{n}.js": (f"{n}.js", "application/javascript") for n in ("uplot", "ui", "tuner")},
          **{f"/{n}.css": (f"{n}.css", "text/css") for n in ("uplot", "ui")}}
LIMIT = 64 * 1024 * 1024


class App:
    def __init__(self, store, robot_url):
        self.store = store
        self.robot = Robot(robot_url, timeout=2.5)
        self.lock = threading.Lock()
        self.job = {"name": None, "step": "", "progress": 0.0, "done": True, "error": None, "result": None}
        self.job_stop = False
        self.auto = None

    def auto_active(self):
        return self.auto is not None and not self.auto.status["done"]

    def busy(self):
        return not self.job["done"] or self.auto_active()

    def start(self, name, fn):
        with self.lock:
            if self.busy():
                raise ValueError("another task is active")
            self.job_stop = False
            self.job = job = {"name": name, "step": name, "progress": 0.0, "done": False, "error": None, "result": None}

        def work():
            def progress(step, p):
                if self.job_stop:
                    raise Cancelled
                job.update(step=step, progress=p)

            try:
                job["result"] = fn(progress)["id"]
            except Cancelled:
                pass
            except Exception as e:
                job["error"] = config.plain(e) or type(e).__name__
            job["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True}

    def start_auto(self, b):
        with self.lock:
            if self.busy():
                raise ValueError("another task is active")
            if not b.get("clear"):
                raise ValueError("confirm that the area around the flywheel is clear")
            robot = Robot(self.robot.url, tries=4)
            state = robot.state(1 << 60)
            if not state["online"]:
                raise RobotError(state["message"])
            check_version(state)
            self.auto = AutoTune(self.store, robot, b.get("controller", "custom"), b.get("speeds") or None, b.get("effort", "normal"),
                                 tuple(b.get("presets") or ("balanced",)), b.get("shooting", True), ff_mode=b.get("ff", "auto"),
                                 voltage=b.get("voltage", "auto"), weights=b.get("weights") or None)
        self.auto_thread = threading.Thread(target=self.auto.run, daemon=True)
        self.auto_thread.start()
        return {"ok": True}

    def get(self, path, q):
        if path == "/api/state":
            return {"version": __version__, "robot": self.robot.url, "job": self.job, "auto": self.auto and self.auto.status, "motors": config.motors(),
                    "weights": optimize.WEIGHTS, "tags": list(pipeline.TAGS), "folder": str(self.store.root.resolve())}
        if path == "/api/robot/state":
            try:
                state = self.robot.state(int(q.get("since", 0)))
            except NotInstalled as e:
                return {"online": False, "missing": True, "message": str(e)}
            return {**state, "versionProblem": version_problem(state)}
        if path == "/api/robot/config":
            return self.robot.setup()
        if path == "/api/robot/setup":
            c = self.robot.setup()
            return {**c["hardware"], "motor": c["motor"]["model"], "ratio": c["motor"]["motorRatio"], "maxRpm": c["limits"]["maxRpm"],
                    "freeRpm": c["motor"]["freeRpm"] / c["motor"]["motorRatio"], "freeVolts": 12}
        if path == "/api/data":
            return {"files": self.store.raw_files()}
        if path == "/api/data/view":
            return self.view(q["name"], q.get("model"))
        if path == "/api/results":
            return {"results": self.store.list()}
        if path == "/api/result":
            return self.store.load(q["id"])
        if path == "/api/compare":
            return compare([self.store.load(i) for i in q["ids"].split(",")])
        return None

    def post(self, path, q, body):
        if path == "/api/data":
            data.read(body if "\n" in body else body + "\n", q["name"])
            return {"name": self.store.add_raw(q["name"], body).name}
        b = json.loads(body or "{}")
        if not isinstance(b, dict):
            raise ValueError("send one JSON object")
        s = self.store
        if path in ("/api/robot/url", "/api/robot/config", "/api/robot/result", "/api/robot/setup", "/api/robot/undo") and self.auto_active():
            raise ValueError("auto tune controls the robot")
        if path == "/api/robot/url":
            self.robot = Robot(b["url"], timeout=2.5)
            return {"ok": True}
        if path == "/api/robot/config":
            self.robot.push(config.check(b))
            return {"ok": True}
        if path == "/api/robot/result":
            self.robot.push_result(s.load(b["id"]))
            return {"ok": True}
        if path == "/api/robot/undo":
            self.robot.undo()
            return {"ok": True}
        if path == "/api/robot/command":
            if self.auto_active() and b.get("cmd") not in ("mark", "next", "stop"):
                raise ValueError("auto tune controls the robot")
            if b.get("cmd") == "start":
                check_version(self.robot.state(1 << 60))
            self.robot.command(**b)
            return {"ok": True}
        if path == "/api/robot/pull":
            have = set(s.raw_files())
            return {"names": [s.add_raw(n, self.robot.fetch(n)).name for n in self.robot.runs() if n not in have]}
        if path == "/api/robot/setup":
            return self.setup(b)
        if path == "/api/tune":
            paths = [s.raw_path(n) for n in b["files"]]
            args = {k: b[k] for k in ("controller", "speeds", "params", "weights", "effort", "ff_mode", "voltage", "drop", "name") if b.get(k)}
            args["presets"] = tuple(b.get("presets") or ("balanced",))
            return self.start("tune", lambda p: pipeline.tune(s, paths, progress=p, **args))
        if path == "/api/validate":
            paths = [s.raw_path(n) for n in b["files"]]
            return self.start("validate", lambda p: pipeline.validate(s, b["id"], paths))
        if path == "/api/refine":
            paths = [s.raw_path(n) for n in b.get("files", [])]
            return self.start("refine", lambda p: pipeline.refine(s, b["id"], paths, b.get("feedback", []), p))
        if path == "/api/job/cancel":
            self.job_stop = True
            return {"ok": True}
        if path == "/api/delete":
            if self.busy():
                raise ValueError("another task is active")
            s.delete(b["kind"], b["name"])
            return {"ok": True}
        if path == "/api/choose":
            return pipeline.choose(s, b["id"], int(b["index"]))
        if path == "/api/auto/start":
            return self.start_auto(b)
        if path in ("/api/auto/answer", "/api/auto/cancel"):
            active = self.auto_active()
            if path.endswith("cancel"):
                if active:
                    self.auto.cancel()
            elif active:
                self.auto.answer(b)
            else:
                raise ValueError("auto tune is not active")
            return {"ok": True}
        return None

    def setup(self, b):
        # a new motor, ratio or number of motors makes the old gains wrong, so they are cleared. a different name or direction keeps them.
        old = self.robot.setup()
        m, ratio = old["motor"], float(b["ratio"])
        same = b["motor"] == m["model"] and abs(ratio - m["motorRatio"]) < 1e-6
        hardware = config.merge(old["hardware"], b["hardware"])
        free = config.at_12_volts(b["freeRpm"], b.get("freeVolts") or 12) if b.get("freeRpm") else None
        if same:
            c = config.merge(old, {"hardware": hardware, "limits": {"maxRpm": float(b.get("maxRpm") or old["limits"]["maxRpm"])},
                                   "motor": {"freeRpm": free * ratio if free else m["freeRpm"]}})
            if len(hardware["motors"]) != len(old["hardware"]["motors"]):
                same = False
                c = config.merge(config.DEFAULT, {k: c[k] for k in ("hardware", "motor", "limits")} | {"filter": {"source": c["filter"]["source"]}})
        elif hardware["encoder"]:
            raise ValueError("this robot has an external encoder. Use the command mosso new to change the motor or ratio")
        else:
            own = {} if b["motor"] in config.motors() else {"encoder_ticks": m["ticksPerRev"]}
            free = free or (m["freeRpm"] / m["motorRatio"] if own else None)
            c = config.new(b["motor"], ratio, b.get("maxRpm") or None, free_rpm=free, hardware=hardware, **own)
        self.robot.push(config.check(c))
        return {"cleared": not same}

    def view(self, name, model_id=None, points=1500):
        r = data.read(self.store.raw_path(name))
        speed = r.velocity(0.06)
        accel = np.gradient(r.velocity(0.15), r.t) if (np.diff(r.t) > 0).all() else np.zeros(len(r.t))
        cols = {"t": r.t, "target": r.data["target"], "rpm": speed, "accel": accel, "power": r.data["power"], "volts": r.data["volts"],
                "amps": r.data["amps"]}
        if model_id and np.isfinite(r.data["power"]).all() and r.usable:
            p = ident.Model.load(self.store.load(model_id)["model"]).plant
            _, w = replay(p.vec(), r.t, r.data["power"], r.data["volts"], r.tps, max(0.0, float(speed[0])))
            cols["residual"] = w - speed
        k = np.unique(np.linspace(0, len(r.t) - 1, points).astype(int))
        out = {n: [None if not np.isfinite(x) else round(float(x), 4) for x in v[k]] for n, v in cols.items()}
        return {"name": name, "usable": r.usable, "plan": r.plan, "simulated": r.simulated, "issues": [str(i) for i in r.issues],
                "timing": evaluate.timing(r), "good": float(r.good.mean()), "columns": out, "config": r.config,
                "shots": evaluate.shooting(r), "moments": evaluate.moments(r)}


def handler(app, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def reply(self, code, body, mime="application/json", name=None):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if name:
                self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.end_headers()
            self.wfile.write(body)

        def handle_any(self, method):
            u = urllib.parse.urlparse(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            body = ""
            if method == "POST":
                size = self.headers.get("Content-Length") or "0"
                size = int(size) if size.isdecimal() else LIMIT + 1
                if size > LIMIT:
                    self.close_connection = True
                    return self.reply(413, {"error": "the size is not valid or the file is too large"})
                body = self.rfile.read(size).decode("utf-8", "replace")
            # this page can start a motor, so other web sites must not have access.
            origin = self.headers.get("Origin")
            if self.headers.get("Host") not in hosts or (origin and urllib.parse.urlparse(origin).netloc not in hosts):
                return self.reply(403, {"error": "this address is not permitted"})
            if method == "POST" and self.headers.get("X-Flywheel") != "1":
                return self.reply(403, {"error": "the X-Flywheel header is missing"})
            try:
                if method == "GET" and u.path in STATIC:
                    name, mime = STATIC[u.path]
                    return self.reply(200, (files(__package__) / "web" / name).read_bytes(), mime)
                if method == "GET" and u.path == "/api/file":
                    if q["name"] not in ("config.json", "report.txt", "TunedFlywheel.java", "result.json"):
                        raise ValueError("the file does not exist")
                    return self.reply(200, app.store.file(q["id"], q["name"]).read_bytes(), "text/plain; charset=utf-8",
                                      None if q.get("show") else q["name"])
                out = app.get(u.path, q) if method == "GET" else app.post(u.path, q, body)
                self.reply(200, out) if out is not None else self.reply(404, {"error": "not found"})
            except ConnectionError:
                raise
            except RobotError as e:
                self.reply(502, {"error": str(e)})
            except (ValueError, OSError) as e:
                self.reply(400, {"error": config.plain(e)})
            except (LookupError, TypeError, AttributeError, ArithmeticError, RecursionError) as e:
                self.reply(400, {"error": f"a value is missing or not correct ({type(e).__name__}: {e})"})
            except Exception as e:
                self.reply(500, {"error": f"{type(e).__name__}: {e}"})

        def do_GET(self):
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

    return Handler


class Server(ThreadingHTTPServer):
    # on Windows this option lets two programs use one port.
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        # the browser closed the page before the reply.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def make_server(store, port, robot_url):
    app = App(store, robot_url)
    server = Server(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.RequestHandlerClass = handler(app, server.server_address[1])
    server.app = app
    return server


def serve(store, port, robot_url, browser=True):
    store.ready()
    try:
        server = make_server(store, port, robot_url)
    except PermissionError:
        raise ValueError(f"this computer does not permit port {port}. Use a different --port, for example 8787") from None
    except OSError:
        raise ValueError(f"port {port} is in use. mosso is possibly open in another window. Close it, or use --port {port + 1}") from None
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"{url}  (Ctrl+C to stop)\nresults: {store.root.resolve()}")
    if browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        active = server.app.auto_active()
        if active:
            server.app.auto.cancel()
        with contextlib.suppress(RobotError):
            server.app.robot.stop()
        if active:
            # auto tune puts the match config back.
            server.app.auto_thread.join(10)
