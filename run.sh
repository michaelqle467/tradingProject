#!/usr/bin/env bash
# macOS/Linux: create a virtual environment (first run only), install dependencies,
# and start the dashboard at http://127.0.0.1:5000
set -e
cd "$(dirname "$0")"
VENV=.venv
[ ! -d "$VENV" ] && [ -d ../.venv ] && VENV=../.venv  # reuse an existing environment one level up
[ -d "$VENV" ] || python3 -m venv "$VENV"
PY="$VENV/bin/python"; [ -x "$PY" ] || PY="$VENV/Scripts/python.exe"
"$PY" -m pip install -q -r backend/requirements.txt
"$PY" backend/app.py
