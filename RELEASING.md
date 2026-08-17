# Releasing to PyPI

Builds always come from a clean `git archive`, never the working tree, so a
locally edited brain or a stray `data/cmo.db` can never end up in a wheel.

```
# 0. bump version in pyproject.toml, commit
# 1. clean export + build
rm -rf /tmp/mugen-cmo-rel && mkdir -p /tmp/mugen-cmo-rel/src
git archive HEAD | tar -x -C /tmp/mugen-cmo-rel/src
python3 -m venv /tmp/mugen-cmo-rel/venv
/tmp/mugen-cmo-rel/venv/bin/pip install -q build twine
/tmp/mugen-cmo-rel/venv/bin/python -m build --outdir dist /tmp/mugen-cmo-rel/src
/tmp/mugen-cmo-rel/venv/bin/twine check dist/*

# 2. smoke test the wheel as a stranger would (fake HOME, empty dir)
python3 -m venv /tmp/mugen-cmo-rel/try && /tmp/mugen-cmo-rel/try/bin/pip install -q dist/*.whl
mkdir -p /tmp/mugen-cmo-rel/home && HOME=/tmp/mugen-cmo-rel/home /tmp/mugen-cmo-rel/try/bin/mugen-cmo home
#    expect: "Set up a fresh workspace at .../.mugen-cmo with the demo founder (13 files)"

# 3. upload (needs a PyPI API token; put it in ~/.pypirc or pass -u __token__ -p <token>)
/tmp/mugen-cmo-rel/venv/bin/twine upload dist/*
```

Then confirm from a clean machine: `uvx mugen-cmo home` (or `pipx run mugen-cmo home`).

Wheel contents worth eyeballing before upload:
`python3 -m zipfile -l dist/*.whl | grep _seed` should list only knowledge/,
prompts/, skills/, data/reply_targets.txt, data/kills/specs/demo-example.md and
.env.example. Nothing ending in .db or .jsonl.
