#!/usr/bin/env bash
# AvaKetab Studio - Linux/macOS launcher (extra args are passed on, e.g. --lan / --check)
set -e
cd "$(dirname "$0")"
PYTHON_EXE="python3"
if [ -x "env/bin/python" ]; then PYTHON_EXE="env/bin/python"; fi
if [ -x ".venv/bin/python" ]; then PYTHON_EXE=".venv/bin/python"; fi
exec "$PYTHON_EXE" avaketab_server.py "$@"
