---
name: mosso-writing
description: Writing rules for the mosso repo and for chat about it. Use before you write chat replies, issues, commits, comments, docs or screen text.
---

# Who gets which style

| Text | Style |
|---|---|
| Chat, issue text, comments, skills | Caveman: short, blunt, small words |
| Commit messages, issue titles | See `mosso-git` |
| Docs, UI, CLI output, error text | ASD-STE100 simplified technical English |

# Lowercase

Brand style. The name is `mosso`, always, also first in a sentence.

- Lowercase: headings, buttons, tabs, field names, badges, chart titles, table headers, short toasts, code comments. No period at the end of a label.
- Normal case: full sentences in docs and UI, warnings, safety text, long error text.
- Keep capitals: RPM, PIDF, LUT, SDK, CSV, OpMode, Wi-Fi, Java, Python, kP, class names, FTC words, motor names.

# ASD-STE100

- One idea in one sentence. Instruction: 20 words or less. Description: 25 or less.
- Active voice. Present tense. Instruction starts with the verb.
- One word has one meaning. Same thing, same name, always.
- No "-ing" chains, no slang, no idioms, no contractions.
- Error text says what is wrong, then what to do.

# No AI patterns

Source: Wikipedia, "Signs of AI writing". Do not use:

- "not X but Y", "not just X, also Y", "Y rather than X"
- forced groups of three, one-line dramatic endings, "In summary", "Overall"
- words: additionally, align with, boasts, bolster, crucial, deep dive, delve, enhance, foster, highlight, landscape, leverage, pivotal, robust, seamless, showcase, testament, underscore, valuable, vibrant
- "serves as", "stands as", "features". Write "is" or "has"
- "associated with", "connected to". Say the real link
- big claims of importance, sales words, "-ing" tails ("..., ensuring that ...")
- vague sources ("experts say"), guesses that sound like facts
- em dashes, curly quotes, emoji, Title Case headings, bold in prose, lists where each line starts with a bold label
- mottos, taglines, slogans. A line below a heading must tell the user something they need: a time, a step, a warning
- text about the text ("This section describes ..."), chat leftovers ("I hope this helps")
- commit text about good process ("preserved", "ensured", "improved clarity"). Say the change

# Truth

- Say "simulated" for each simulated result. Never write it as a robot result.
- Test failed or not run? Say it.
- Critique own idea before you give it.
- Use they/them for people.
