---
name: rev
description: Full review of Mosso as one product and one GitHub repo, from five views. Issues for each finding, then fixes.
argument-hint: "[focus] [merge]"
disable-model-invocation: true
---

# /rev

Extra words from the owner: $ARGUMENTS

Scope: the whole repo as one thing, not a list of files. Read all `mosso-*` skills in `.claude/skills` first. Then:

1. `git fetch`. `dev` clean and has all of `main`.
2. Read all source, tests, docs, workflows and build files. Look at old issues, so no finding comes two times.
3. Look at the repo from outside, like a person who finds it on GitHub:
   - Front page: about text, topics, README, license, issue form, releases, tags, wiki tab.
   - Branches: `main`, `dev`, `robot-controller`. What a person gets from each one.
   - Settings with `gh api`: permissions, security alerts, workflow runs, warnings in the runs.
   - Each install path in a clean folder: project branch, source copy, JAR, pip. Also Windows.
   - What is inside the JAR, the wheel and the project: licenses, versions, no extra files.
4. Follow the joints, end to end. Most big bugs live between files:
   - Setup page -> config JSON -> robot -> log CSV -> model -> gains -> robot -> match code.
   - Same thing in two places: Java and Python, two pages, docs and `--help`, version numbers, names.
   - Old and new together: old result, old config, old log, robot and computer with different versions.
   - Break it in the middle: Wi-Fi lost, OpMode stopped, computer sleeps, encoder out, disk full.
   - CI: what it does not run, what it skips with no word, time, cost, dead pins.
   - Shape: names, folders, dead parts, a feature that nobody can find.
5. Review from five views. Findings cannot overlap. First view that owns it keeps it.
   - FTC software engineer: SDK, hub, OpMode, match code. Label `review: ftc`
   - Robotics engineer from outside FTC: control, timing, safety, model, simulator. Label `review: robotics`
   - Average user: a student at the robot, first time. Label `review: user`
   - Power user: CLI, scripts, own hardware, limits. Label `review: power user`
   - Vibe code auditor: false tests, false claims, dead code, supply chain, copy drift. Label `review: audit`
6. Prove each finding: run it, or show the line. Not real = drop it. Big structural ones and tiny ones both count.
7. One issue for each finding. See `mosso-git`.
8. Fix all of them, not only easy ones. Bug gets a test that fails before the fix. Truly unclear big choice = ask the owner.
9. Run all checks. Push `dev`. CI green.
10. Merge into `main` only if the owner wrote `merge`. Else ask. Then look at the runs on `main` and at the `robot-controller` branch.
11. Report: caveman, short. Worst findings, what the owner will notice, what was not tested, what only the owner can do.
