import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from . import __version__

KEYS = (("motor", "model"), ("motor", "motorRatio"), ("motor", "gearRatio"), ("motor", "ticksPerRev"), ("limits", "maxPower"))


def _write(path, data):
    # a crash cannot leave a part of a file.
    part = path.with_name(path.name + ".part")
    part.write_bytes(data.encode() if isinstance(data, str) else data)
    os.replace(part, path)


class Store:
    # runs/raw has the CSV files. runs/<id> has result.json, config.json, report.txt and TunedFlywheel.java.
    def __init__(self, root="runs"):
        self.root = Path(root)
        self.raw = self.root / "raw"

    def ready(self):
        # a robot test must not run if its log cannot be saved.
        probe = self.raw / ".probe"
        try:
            self.raw.mkdir(parents=True, exist_ok=True)
            probe.write_bytes(b"")
            probe.unlink()
        except OSError as e:
            raise ValueError(f"cannot save in {self.root.resolve()}: {e.strerror}. Use a different folder: mosso --runs <folder>") from None

    def add_raw(self, name, text):
        if not re.fullmatch(r"[\w.-]+\.csv", name) or name.startswith("."):
            raise ValueError(f"file name {name} is not valid")
        self.raw.mkdir(parents=True, exist_ok=True)
        path = self.raw / name
        data = text.encode()
        if path.exists() and path.read_bytes() != data:
            path = self.raw / f"{path.stem}-{hashlib.sha256(data).hexdigest()[:6]}.csv"
        _write(path, data)
        return path

    def import_file(self, path):
        path = Path(path)
        if path.resolve().parent == self.raw.resolve():
            return path
        return self.add_raw(re.sub(r"[^\w.-]", "_", path.name), path.read_text("utf-8"))

    def raw_files(self):
        return sorted(p.name for p in self.raw.glob("*.csv"))

    def raw_path(self, name):
        if not re.fullmatch(r"[\w.-]+\.csv", name) or not (self.raw / name).is_file():
            raise ValueError(f"dataset {name} does not exist")
        return self.raw / name

    def new_id(self, label="tune"):
        base = time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^\w-]", "-", label)[:30]
        i, name = 1, base
        while (self.root / name).exists():
            i += 1
            name = f"{base}-{i}"
        return name

    def save(self, result, report, java):
        d = self.root / result["id"]
        d.mkdir(parents=True, exist_ok=True)
        result["version"] = __version__
        _write(d / "config.json", json.dumps(result["config"], indent=2) + "\n")
        _write(d / "report.txt", report)
        _write(d / "TunedFlywheel.java", java)
        _write(d / "result.json", json.dumps(result, indent=1, allow_nan=False) + "\n")
        return d

    def load(self, run_id):
        if not re.fullmatch(r"[\w-]+", run_id) or not (self.root / run_id / "result.json").is_file():
            raise ValueError(f"result {run_id} does not exist")
        return json.loads((self.root / run_id / "result.json").read_text("utf-8"))

    def delete(self, kind, name):
        if kind == "result":
            self.load(name)
            shutil.rmtree(self.root / name)
            return
        path = self.raw_path(name)
        used = [r["id"] for r in self._results() if name in [d["name"] for d in r["data"]]]
        if used:
            raise ValueError(f"the result {used[0]} uses this recording. Delete the result first")
        path.unlink()

    def _results(self):
        for p in sorted(self.root.glob("*/result.json"), reverse=True):
            try:
                r = json.loads(p.read_text("utf-8"))
                r["id"], r["config"]["name"], r["data"], r["model"]["confidence"]
            except (ValueError, KeyError, TypeError):
                print(f"warning: {p} is damaged", file=sys.stderr)
                continue
            yield r

    def file(self, run_id, name):
        self.load(run_id)
        return self.root / run_id / name

    def list(self):
        out = []
        for r in self._results():
            out.append({"id": r["id"], "name": r["config"]["name"], "controller": r["config"]["controller"],
                        "simulated": r["candidates"][r["chosen"]]["robust"]["score"] if r.get("candidates") else None,
                        "measured": (r.get("measured") or {}).get("score"), "evidence": r["config"].get("meta", {}).get("evidence", "simulation"), "confidence": r["model"]["confidence"],
                        "motor": r["config"]["motor"]["model"]})
        return out


def compare(results):
    # names the differences that make a direct comparison invalid.
    base = results[0]
    warnings = []
    for r in results[1:]:
        for a, b in KEYS:
            x, y = (z["config"][a].get(b) for z in (r, base))
            if x != y:
                warnings.append(f"{r['id']}: {a}.{b} is {x}, not {y}")
        a, b = (len(x["config"]["hardware"]["motors"]) for x in (r, base))
        if a != b:
            warnings.append(f"{r['id']}: the number of motors is {a}, not {b}")
        if r["speeds"] != base["speeds"]:
            warnings.append(f"{r['id']}: the target speeds are different")
        if r["weights"] != base["weights"]:
            warnings.append(f"{r['id']}: the objective weights are different")
        if r["shot_drop"]["value"] != base["shot_drop"]["value"]:
            warnings.append(f"{r['id']}: the shot drop is different")
        ma, mb = r.get("measured"), base.get("measured")
        if bool(ma) != bool(mb):
            warnings.append(f"{r['id']}: only one of the two results was tested on a robot")
        elif ma and ma["simulated"] != mb["simulated"]:
            warnings.append(f"{r['id']}: one result is from a simulated robot")
        elif ma and (abs(ma["volts"] - mb["volts"]) > 0.5):
            warnings.append(f"{r['id']}: battery voltage is {ma['volts']:.1f} V, not {mb['volts']:.1f} V")
        elif ma and ma["speeds"] != mb["speeds"]:
            warnings.append(f"{r['id']}: the measured speeds are different")
    rows = []
    for r in results:
        c = r["config"]
        sim = r["candidates"][r["chosen"]]["robust"] if r.get("candidates") else None
        m = r.get("measured")
        shots = [x for x in r.get("shooting", []) if x["recovery"] is not None]
        rows.append({
            "id": r["id"], "controller": c["controller"], "feedforward": c["feedforward"]["mode"], "motor": c["motor"]["model"],
            "kP": c["gains"]["kP"], "kI": c["gains"]["kI"], "kD": c["gains"]["kD"], "kS": c["feedforward"]["kS"],
            "kV": c["feedforward"]["kV"], "hub": list(c["hub"].values()), "source": c["filter"]["source"],
            "model": f"{r['model']['confidence']} ({r['model']['holdout_pct']:.2f} %)" if r["model"]["holdout_pct"] is not None else "low",
            "simulated score": sim and sim["score"], "simulated recovery s": sim and sim["median"]["recovery"],
            "robot": m and ("simulated" if m["simulated"] else "real"), "robot score": m and m["score"],
            "robot overshoot": m and max(x["overshoot"] for x in m["steps"]),
            "robot steady error": m and max(x["steady_error"] for x in m["steps"]),
            "robot settle s": m and max(x["settle"] for x in m["steps"]),
            "shot recovery s": max(x["recovery"] for x in shots) if shots else None,
            "volts": m and m["volts"]})
    return {"rows": rows, "same_conditions": not warnings, "warnings": warnings}
