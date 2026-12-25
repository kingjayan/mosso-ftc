---
name: mosso-code
description: Code rules for the mosso repo. Use before you write or change Java, Python, JS, CSS or workflow files here.
---

# Code

- No JavaDoc. No multi-line comments. One line, caveman words, only when code cannot say it. Zero comments is best.
- No TODO, no placeholder math, no dead code.
- Small change. Same style as the file. No new dependency if old one works.
- Java 8 only. `core/` has no FTC class. No memory allocation in the controller.
- Check SDK behavior in the SDK jar before you say it. SDK version is in `build.gradle`. mosso version: only `scripts/set_version.py` changes it. HTTP API, config or log change that an old robot cannot use = `minor` before 1.0.
- Controller is in `FlywheelController.java` and in `sim.py`. Change both. Run `python python/tests/make_parity.py`.
- `ui.js`, `ui.css`, `figtree.woff2`, uPlot, `LICENSES.txt` are in `core/` and `python/`. Same bytes.
- Windows too: a file cannot be renamed over an old one there. CI has a Windows job.
- Config key change: Java, Python, `export.py`, `testdata/bad_configs.json`.
- Motor safety first: hold to start, stop always works, no retry of a start command.
- Never make up motor data, test data or results. Number in the simulator = source in `docs/reference.md`.
- Bug fix gets a test that fails on old code. Do not make a test weaker to get green.

# Check

Run parts at the same time.

```
./gradlew build :sim:installDist
cd python && ruff check . && pytest
```

Browser tests: set `CHROMIUM` to use an installed browser. UI change: take screenshots, dark and light, wide and phone, and look at them.
