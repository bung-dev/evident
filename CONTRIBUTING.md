# Contributing

The most useful report is **a check that can be fooled**: a script that says PASS, or a hook that lets something through, when the thing it checks is not true. Open an issue with the exact commands and output.

## Running the tests

```bash
python -m unittest discover -s evident/tests
python examples/demo.py
```

The tests need Python 3.10+ and git, and nothing else. Each test creates its own temporary git repository, so the full run takes a few minutes. To run one group: `python -m unittest discover -s evident/tests -k Guard`.

## Ground rules for changes

- **Standard library only.** The scripts are copied into other people's repositories and must run there without installing anything.
- **A change to a script comes with a test** in `evident/tests/test_evident.py` that fails without the change.
- **Evidence stays script-written.** Do not add a path where a skill or an agent writes a result file by hand.
- **Say what was not verified.** The README's Status section lists what has and has not been checked. Keep it true.

## Layout

See "Repository layout" in the README. Skills (`skills/`) and agents (`agents/`) are prose that Claude follows; the scripts in `evident/` are what enforces.
