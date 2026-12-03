#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/src"
if ! python3 -c "import flask" 2>/dev/null; then
  python3 -m pip install -r ../requirements.txt
fi
echo "Open http://localhost:5000 after startup."
python3 app.py
