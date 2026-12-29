# Contributor Setup

Requires Python 3.10 or newer. Only one dependency: PyYAML.

```sh
python3 -m venv .venv
.venv/bin/pip install pyyaml
```

Run the test suite:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Run the leak check before every commit:

```sh
.venv/bin/python tools/leakcheck.py . --patterns-only --history
```

Run the engine from the repo without installing: `PYTHONPATH=engine .venv/bin/python -m fw --help`.
