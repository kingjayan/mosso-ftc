import re
import sys
from pathlib import Path

FILES = {"core/src/main/java/mosso/flywheel/TunerApi.java": 'VERSION = "{}"', "python/src/mosso/__init__.py": '__version__ = "{}"'}


def following(old, step):
    major, minor, patch = map(int, old.split("."))
    steps = {"patch": (major, minor, patch + 1), "minor": (major, minor + 1, 0), "major": (major + 1, 0, 0)}
    if step not in steps:
        raise SystemExit("usage: python scripts/set_version.py patch|minor|major")
    return "{}.{}.{}".format(*steps[step])


def main(step, root):
    text = {root / f: (root / f).read_text("utf-8") for f in FILES}
    found = {re.search(p.format(r"(\d+\.\d+\.\d+)"), t)[1] for p, t in zip(FILES.values(), text.values())}
    if len(found) != 1:
        raise SystemExit(f"the versions are different: {', '.join(sorted(found))}. Make them the same.")
    old = found.pop()
    new = following(old, step)
    for (path, t), p in zip(text.items(), FILES.values()):
        path.write_text(t.replace(p.format(old), p.format(new)), "utf-8", newline="\n")
    print(f"{old} -> {new}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "", Path(__file__).resolve().parents[1])
