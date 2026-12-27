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

To run the tests in parallel, install `pytest-xdist` and run `NUMBA_NUM_THREADS=1 pytest -n auto --dist worksteal`.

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

## release

1. On `dev`, run `python scripts/set_version.py patch`, `minor` or `major`. It sets the version for the robot and the computer. Commit the change.
2. Merge `dev` into `main`.

| command | use it when |
|---|---|
| `patch` | The old robot code works with the new computer code, and the other way. |
| `minor` | Before 1.0: robot and computer must both update. After 1.0: a new function that does not break old code. |
| `major` | After 1.0: robot and computer must both update, or team code must change. |

When `main` has a version without a tag, the `release` workflow sends it to PyPI, and makes the tag and the GitHub release. It runs the tests first if they did not pass on this commit before. If the version has a tag, there is no release. To try the build without a release, start the workflow by hand. If PyPI fails, correct the cause and run the failed jobs again.

PyPI accepts only the workflow `release.yml` of this repository. There is no password or token.

`main` also updates the `robot-controller` branch. Do not edit that branch.
