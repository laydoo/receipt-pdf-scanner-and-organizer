#!/bin/bash
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "First run: setting up..."
  python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt
fi
.venv/bin/python receipt_renamer.py "$@"
