#!/usr/bin/env bash
# macOS/Linux: create venv (if needed), install deps, start the dashboard at http://127.0.0.1:5000
set -e
cd "$(dirname "$0")"
[ -d ../.venv ] || python3 -m venv ../.venv
PY=../.venv/bin/python; [ -x "$PY" ] || PY=../.venv/Scripts/python.exe
"$PY" -m pip install -q -r backend/requirements.txt
"$PY" backend/app.py
