# Contributing

## Run the tests

From the top folder, with Python 3.12 or newer and Git:

```
python -m unittest          # one after the other
sh tests/run.sh python      # all at once; on Windows in Git Bash
```

The tests use throwaway folders. They never touch your own `~/.yaana` or `~/.claude`, and never call Claude.

GitHub runs them on Windows and Linux for every push and pull request.

## Try a change by hand

Set `YAANA_HOME` to a new folder first, so that your own data stays out of it:

```
YAANA_HOME=/tmp/yaana-try python yaana.py
```

## Rules for a change

- **Standard library only.** No dependencies, for the page either.
- **Windows and Linux** both work.
- **A change ships with its test**, in the file named after the part it tests.
- **Yaana never gives the user work.** It learns by itself. A question can always be skipped.
- **Never keep a message word for word**, and never let text past `yaana/memory/check.py`.
- **Names carry the meaning.** A comment is one line that says why, when the code cannot show it.
- **Say what changed** in [CHANGELOG.md](CHANGELOG.md), and correct the document that describes it.

[Architecture](docs/architecture.md) says where things are.
