import contextlib
import threading
import time

from . import data, evaluate, ident, lut, pipeline
from .config import merge, plain


class Cancelled(RuntimeError):
    pass


class AutoTune:
    # steps: characterize, model, extra data if necessary, optimize, validate, refine, shoot, refine, final validation.
    def __init__(self, store, robot, controller="custom", speeds=None, effort="normal", presets=("balanced",), shooting=True,
                 shoot_seconds=40, ff_mode="auto", voltage="auto", name="auto", max_refine=2, weights=None, countdown=5):
        self.store, self.robot = store, robot
        self.opts = dict(controller=controller, speeds=speeds, effort=effort, presets=presets, ff_mode=ff_mode, voltage=voltage,
                         name=name, weights=weights)
        self.shooting, self.shoot_seconds, self.max_refine, self.countdown = shooting, shoot_seconds, max_refine, countdown
        # the robot has the same limit. find it now, not after the first tests.
        if shooting and not 0 < shoot_seconds <= 120:
            raise ValueError("the time for each speed in the shooting test must be more than 0 and not more than 120 s")
        if shooting and shoot_seconds * len(speeds or [0]) > 300:
            raise ValueError("the shooting test is longer than 300 s. Use fewer speeds or less time for each speed")
        pipeline.check_options(presets, weights, voltage)
        self.status = {"step": "ready", "detail": "", "progress": 0.0, "wait": None, "done": False, "error": None, "result": None, "log": []}
        self._answer = threading.Event()
        self._reply = None
        self._stop = False
        self._stop_id = None
        self.on_wait = None
        self.original = None

    def say(self, step, progress=None, detail=""):
        if self._stop:
            raise Cancelled("stopped by the user")
        s = self.status
        if step != s["step"]:
            s["log"].append(step)
        s.update(step=step, detail=detail, progress=s["progress"] if progress is None else progress)

    def cancel(self):
        self._stop = True
        self._answer.set()

    def answer(self, reply):
        # reply: {"action": "continue" | "skip", "feedback": {...}}
        self._reply = reply
        self._answer.set()

    def _ask(self, kind, text):
        self.status["wait"] = {"kind": kind, "text": text}
        self._answer.clear()
        if self.on_wait:
            self.on_wait(kind, text)
        # a stop before the clear is not in the event.
        if not self._stop:
            self._answer.wait()
        self.status["wait"] = None
        if self._stop:
            raise Cancelled("stopped by the user")
        return self._reply or {"action": "skip"}

    def _check_robot(self):
        # the motor is off during the search, so no run shows a stop on the robot.
        if self.robot.stop_id() != self._stop_id:
            raise Cancelled("stopped on the robot")

    def _plan(self, step, plan, warn=False, **args):
        # people can be near the robot after a long step with the motor off.
        for n in range(self.countdown if warn else 0, 0, -1):
            self.say(step, 0.0, f"the motor starts in {n} s")
            self._check_robot()
            time.sleep(1)
        self._check_robot()
        self.say(step, 0.0)

        def show(state):
            self.say(step, None, state["segment"])

        name, text = self.robot.run(plan, show, lambda: self._stop, **args)
        path = self.store.add_raw(name, text)
        end = text.rstrip().rsplit(",", 1)[-1]
        if end != "ok":
            raise ValueError(f"the robot did not complete the {plan} plan: {end}")
        run = data.read(path)
        if not run.usable:
            raise ValueError("the data is not usable: " + "; ".join(str(i) for i in run.issues))
        return path

    def run(self):
        try:
            self._run()
        except (Cancelled, KeyboardInterrupt) as e:
            self.status["error"] = str(e) or "stopped by the user"
        except Exception as e:
            self.status["error"] = f"{type(e).__name__}: {e}" if not isinstance(e, (ValueError, RuntimeError, OSError)) else plain(e)
        if self.status["error"]:
            try:
                self.robot.stop()
            except Exception:
                self.status["error"] += ". The stop command failed. Press STOP on the Driver Station"
            if self.original:
                with contextlib.suppress(Exception):
                    self.robot.push(self.original, save=False)
        self.status["done"] = True
        return self.status

    def _run(self):
        self.store.ready()
        original = self.robot.config()
        if original["hardware"]["brake"]:
            raise ValueError("set hardware.brake to false. The model needs free coast data")
        base = merge(original, {"controller": self.opts["controller"]})
        pipeline.check_speeds(base, self.opts["speeds"] or [])
        self._stop_id = self.robot.stop_id()
        self.robot.push(base, save=False)
        self.original = original
        files = [self._plan("collect motor data", "characterize")]
        files += self._more_data(files, base)
        self.say("read the data", 0.0)
        r = pipeline.tune(self.store, files, base=base, progress=lambda s, p: self.say(s, p), **self.opts)
        r = self._validate(r)
        for _ in range(self.max_refine):
            if not self._needs_refine(r):
                break
            self.say("refine the model with the validation data", 0.0)
            new = pipeline.refine(self.store, r["id"], progress=lambda s, p: self.say(s, p))
            r, better = self._best(r, self._validate(new))
            if not better:
                break
        if self.shooting:
            r = self._shoot(r)
        self.robot.push(r["config"])
        self.status["result"] = r["id"]
        self.say("complete", 1.0)

    def _more_data(self, files, base):
        # adds open-loop holds where speeds are far from measured data, or when the model is uncertain.
        ch = pipeline.characterize([data.read(f) for f in files], base["voltage"]["nominal"], self.opts["voltage"])
        model, points = ch["model"], ch["points"]
        top = base["limits"]["maxRpm"]
        want = lut.next_speeds(points, 0.25 * top, 0.95 * top, 4 if model.confidence != "high" else 2)
        segs = []
        volts = max(p["volts"] for p in points) if points else 12.5
        for rpm in want:
            p = min(base["limits"]["maxPower"], model.plant.steady_volts(rpm) / volts)
            segs.append({"label": "hold", "kind": "power", "from": p, "to": p, "s": 7, "settle": True, "above": 1.05 * top})
        return [self._plan("collect more data", "open", True, segments=segs)] if segs else []

    def _best(self, old, new):
        # the new result must be better on the robot. if not, keep the old result.
        a, b = (self._step_score(x) for x in (old, new))
        if b <= 1.05 * a:
            self.status["result"] = new["id"]
            return new, True
        self.say(f"keep {old['id']}: the refined result is worse on the robot ({b:.2f} against {a:.2f})")
        return old, False

    def _step_score(self, r):
        # default weights, so that driver feedback cannot change the comparison.
        run = data.read(self.store.raw_path(r["measured"]["run"]))
        return evaluate.measured(run, ident.Model.load(r["model"]))["score"]

    def _validate(self, r, warn=True):
        self.robot.push(r["config"], save=False)
        s = sorted(r["speeds"])
        rpm = [s[0], s[len(s) // 2], s[-1]] if len(s) > 2 else s
        path = self._plan("validate on the robot", "validate", warn, rpm=rpm)
        r = pipeline.validate(self.store, r["id"], [path])
        self.status["result"] = self.status["result"] or r["id"]
        return r

    @staticmethod
    def _needs_refine(r):
        p = r["prediction"]
        if not r["measured"]:
            raise ValueError("the validation run has no usable step")
        steps = r["measured"]["steps"]
        poor = any(x["overshoot"] > 0.05 or x["oscillation"] > 0.015 or x["steady_error"] > 0.015 for x in steps)
        return poor or bool(p and p["rms_pct"] > 4)

    def _shoot(self, r):
        speeds = self.opts["speeds"] or [r["speeds"][len(r["speeds"]) // 2]]
        text = (f"Load balls. The flywheel holds {', '.join(f'{s:.0f}' for s in speeds)} RPM for {self.shoot_seconds} s each. "
                "Feed single balls, 1 s apart or more. For the next speed, press RIGHT on the gamepad or click next speed.")
        for _ in range(1 + self.max_refine):
            if self._ask("shoot", text)["action"] != "continue":
                return r
            try:
                path = self._plan("shoot", "shoot", rpm=speeds, seconds=self.shoot_seconds)
                r = pipeline.validate(self.store, r["id"], [path])
            except data.TooShort:
                text = "The last test was too short to measure. " + text.removeprefix("The last test was too short to measure. ")
                continue
            reply = self._ask("rate", "Rate this candidate. Select refine to tune again with this data, or accept.")
            fb = reply.get("feedback") or {}
            fb["candidate"] = r["candidates"][r["chosen"]]["name"]
            if reply["action"] != "refine":
                r["feedback"] = r["feedback"] + [fb]
                return pipeline.finish(self.store, r, None)
            new = pipeline.refine(self.store, r["id"], feedback=[fb], progress=lambda s, p: self.say(s, p))
            if self._ask("clear", "The robot tests the new gains without balls. Remove all balls and keep the area clear.")["action"] != "continue":
                return r
            r, better = self._best(r, self._validate(new, False))
            if not better:
                return r
        return r
