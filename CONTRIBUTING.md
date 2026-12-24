# Contributing

- Comments are one line, and few. No JavaDoc.
- Use ASD-STE100 simplified technical English in comments and documents.
- Robot code is Java 8. Do not allocate memory in the controller. Do not use the network in the motor loop.
- If you change the controller, change it in Java and in `sim.py`. Then run `python python/tests/make_parity.py`.
- Name simulated results as simulated. Do not add motor data without a source.
- Commit messages are short and lowercase.

```
./gradlew build :sim:installDist
pip install -e 'python[dev]'
cd python && ruff check . && pytest
```
