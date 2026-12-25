---
name: rev
description: Full review of the Mosso repo from five views, issues for each finding, then fixes.
argument-hint: "[focus] [merge]"
disable-model-invocation: true
---

# /rev

Extra words from the owner: $ARGUMENTS

Read all `mosso-*` skills in `.claude/skills` first. Then:

1. `git fetch`. `dev` clean and has all of `main`.
2. Read all source, tests, docs and workflows. Look at old issues, so no finding comes two times.
3. Review from five views. Findings cannot overlap. First view that owns it keeps it.
   - FTC software engineer: SDK, hub, OpMode, match code. Label `review: ftc`
   - Robotics engineer from outside FTC: control, timing, safety, model, simulator. Label `review: robotics`
   - Average user: a student at the robot, first time. Label `review: user`
   - Power user: CLI, scripts, own hardware, limits. Label `review: power user`
   - Vibe code auditor: false tests, false claims, dead code, supply chain, copy drift. Label `review: audit`
4. Prove each finding: run it, or show the line. Not real = drop it. Big structural ones and tiny ones both count.
5. One issue for each finding. See `mosso-git`.
6. Fix all of them, not only easy ones. Bug gets a test that fails before the fix. Truly unclear big choice = ask the owner.
7. Run all checks. Push `dev`. CI green.
8. Merge into `main` only if the owner wrote `merge`. Else ask.
9. Report: caveman, short. Worst findings, what the owner will notice, what was not tested.
