#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PYTHON_EXE="python3"
if [ -x "env/bin/python" ]; then
  PYTHON_EXE="env/bin/python"
fi
"$PYTHON_EXE" avaketab_server.py --host 0.0.0.0 --port 8000
