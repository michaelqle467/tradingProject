# Windows: create venv (if needed), install deps, start the dashboard at http://127.0.0.1:5000
$venv = Join-Path $PSScriptRoot "..\.venv"
if (-not (Test-Path $venv)) { python -m venv $venv }
& "$venv\Scripts\python.exe" -m pip install -q -r "$PSScriptRoot\backend\requirements.txt"
& "$venv\Scripts\python.exe" "$PSScriptRoot\backend\app.py"
