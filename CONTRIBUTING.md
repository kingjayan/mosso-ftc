# contributing

## structure

```
core/     Java 8. Controller, config, logs, test plans, web API. No FTC classes.
ftc/      SDK adapter, tuner OpMode, Flywheel class for teams.
sim/      The same robot code with a simulated flywheel.
python/   Data checks, model, optimizer, reports, CLI, web page.
examples/ Java files that CI compiles and puts in the robot project.
```

The robot and the computer exchange only JSON configs and CSV logs. The motor loop never waits for the network.

## test

```
./gradlew build :sim:installDist
pip install -e 'python[dev]' && playwright install chromium
cd python && ruff check . && pytest
```

`python python/bench/optimizers.py` compares optimizers and controllers in simulation.

## rules

- Comments have one line. Use few of them. Do not use JavaDoc.
- Use ASD-STE100 in documents and in text on the screen.
- UI: flat matte faces. Depth comes from the solid wall below a key, not from blur. Only round metal parts have a gradient. Colors are tokens in `ui.css`.
- Do not allocate memory in the controller.
- `ui.js`, `ui.css`, `figtree.woff2`, uPlot and `LICENSES.txt` are in `core/` and in `python/`. Keep the copies the same. A test checks this.
- The controller is in Java and in `sim.py`. Change both, then run `python python/tests/make_parity.py`.
- Name simulated results as simulated. Give a source for motor data and for each number in the simulator.
- Write the name as mosso. Labels, headings and comments are lowercase. Full sentences and warnings have normal capitals.
- Use short, lowercase commit messages. Write `fixes #n` for an issue.

`.claude/skills` has the same rules for Claude Code. `/rev` does a full review. `/impl <tasks>` does tasks with all rules loaded.

## release

Set the same version in `TunerApi.java` and `python/src/mosso/__init__.py`. Then push the tag `v<version>` from `main`. To try the build without a release, start the `release` workflow by hand.

`main` also updates the `robot-controller` branch. Do not edit that branch.
