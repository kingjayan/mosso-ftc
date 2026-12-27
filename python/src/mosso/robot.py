import contextlib
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .config import DEFAULT, check, for_robot, plain

DEFAULT_URL = "http://192.168.43.1:8080"


class RobotError(RuntimeError):
    pass


class NoConnection(RobotError):
    pass


class NotInstalled(RobotError):
    pass


def _series(version):
    # before 1.0 the middle number breaks. after 1.0 the first.
    m = re.match(r"(\d+)\.(\d+)\.\d+", version or "")
    major, minor = (int(m[1]), int(m[2])) if m else (0, 0)
    return (major, 0 if major else minor)


def version_problem(state):
    there = state.get("version")
    if _series(there) == _series(__version__):
        return ""
    fix = f"Run pip install mosso=={there} on this computer." if _series(there) > _series(__version__) else f"Install mosso {__version__} on the robot."
    return f"The robot has {f'mosso {there}' if there else 'an old mosso version'}. This computer has mosso {__version__}. They do not work together. {fix}"


def check_version(state):
    if problem := version_problem(state):
        raise RobotError(problem)


class Robot:
    def __init__(self, url=DEFAULT_URL, timeout=5.0, tries=1):
        try:
            u = urllib.parse.urlparse(url if "://" in url else "http://" + url)
            ok, port = u.scheme == "http" and u.hostname and not re.search(r"[^!-~]", u.netloc), u.port
        except ValueError:
            ok = False
        if not ok:
            raise ValueError("the robot address is not valid. Use an address such as 192.168.43.1")
        self.url = "http://" + (u.netloc if port else u.netloc.rstrip(":") + ":8080")
        self.timeout, self.tries = timeout, tries
        # a proxy cannot reach the robot network.
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _safe(self, path, body=None):
        # only for requests that can run two times without harm.
        for _ in range(self.tries - 1):
            try:
                return self._call(path, body)
            except NoConnection:
                time.sleep(0.5)
        return self._call(path, body)

    def _call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + "/flywheel" + path, data, {"Content-Type": "application/json", "X-Flywheel": "1"})
        try:
            with self.open(req, timeout=self.timeout) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code == 404 and not text.startswith("{"):
                raise NotInstalled("the robot has no mosso code. Install the robot project from github.com/kingjayan/mosso-ftc") from None
            with contextlib.suppress(ValueError, KeyError, TypeError):
                text = json.loads(text)["error"]
            raise RobotError(f"the robot refused: {text}") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            reason = getattr(e, "reason", e)
            raise NoConnection(f"cannot connect to {self.url}: {plain(reason) if isinstance(reason, Exception) else reason}") from None

    def state(self, since=0):
        return json.loads(self._call(f"/state?since={int(since)}"))

    def config(self):
        return check(json.loads(self._safe("/config")))

    def _now(self):
        return json.loads(self._safe(f"/state?since={1 << 60}"))

    def _same_version(self):
        check_version(self._now())

    def stop_id(self):
        # a robot with mosso 0.2.0 does not have this value.
        return self._now().get("stopId")

    def setup(self):
        # a damaged config on the robot must not block the setup that corrects it.
        try:
            return self.config()
        except (NoConnection, NotInstalled):
            raise
        except (RobotError, ValueError):
            return DEFAULT

    def push_result(self, result):
        state = self._now()
        check_version(state)
        simulated = result.get("simulated") or (result.get("measured") or {}).get("simulated")
        if simulated and not state.get("simulated"):
            raise RobotError("this result is from the simulated robot. Do not use it on a real robot. Tune your robot")
        self.push(for_robot(result["config"], self.config()))

    def push(self, config, save=True):
        # save=False tests a config. The match config on the robot does not change.
        self._same_version()
        self._safe("/config" + ("" if save else "?save=0"), config)

    def undo(self):
        # not safe to send again, because two times undo is no undo.
        self._call("/config?undo=1", {})

    def command(self, **cmd):
        self._call("/command", cmd)

    def stop(self):
        self._safe("/command", {"cmd": "stop"})

    def runs(self):
        return json.loads(self._safe("/runs"))["runs"]

    def fetch(self, name):
        return self._safe("/run?name=" + urllib.parse.quote(name))

    def run(self, plan, progress=None, cancelled=None, limit=600, **args):
        # starts a plan, waits, and returns (name, csv text). the robot stops if it gets no beat for 5 s.
        state = self.state(1 << 60)
        if not state["online"]:
            raise RobotError(state["message"])
        check_version(state)
        old = state["lastRun"]
        self.command(cmd="start", plan=plan, **args)
        try:
            return self._wait(old, progress, cancelled, time.monotonic() + limit)
        except KeyboardInterrupt:
            self.stop()
            raise

    def _wait(self, old, progress, cancelled, end):
        errors = 0
        while time.monotonic() < end:
            time.sleep(0.2)
            if cancelled and cancelled():
                self.stop()
                raise RobotError("stopped by the user")
            try:
                state = self.state(1 << 60)
                if state["online"]:
                    self.command(cmd="beat")
                errors = 0
            except RobotError:
                errors += 1
                if errors > 25:
                    raise
                continue
            if not state["online"]:
                raise RobotError("the OpMode stopped")
            if state["mode"] == "fault":
                raise RobotError(state["message"])
            if progress:
                progress(state)
            if state["mode"] == "idle" and state["message"].startswith(("rejected", "cannot save")):
                raise RobotError(state["message"])
            if state["mode"] == "idle" and not state["saving"] and state["lastRun"] != old:
                return state["lastRun"], self.fetch(state["lastRun"])
        self.stop()
        raise RobotError("the run took too long")
