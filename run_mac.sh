#!/bin/sh
# The development stack on a Mac or Linux: the same as `python -m tools.dev` (see tools/dev.py), with the
# project's .venv if there is one. First time: python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
[ -x .venv/bin/python ] && PYTHON=.venv/bin/python
exec "$PYTHON" -m tools.dev "$@"
