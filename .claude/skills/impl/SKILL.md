---
name: impl
description: Do the tasks in the message with all mosso rules loaded.
argument-hint: "<tasks>"
disable-model-invocation: true
---

# /impl

Tasks: $ARGUMENTS

1. Read each `mosso-*` skill in `.claude/skills`. They are the rules for all tasks.
2. Split the message into tasks. Do all of them, in order. Follow the words exactly. No extra features.
3. No task in the message = ask for one. Large engineering choice that is unclear = ask before code.
4. Read the code that you change. Make the smallest right change. Add a test. Update docs and UI text.
5. Run the checks in `mosso-code`. Commit and push `dev` as in `mosso-git`. CI green.
6. Look at own work as a hard critic. Fix what you find.
7. Report: caveman, short. Done, not done, not tested.
