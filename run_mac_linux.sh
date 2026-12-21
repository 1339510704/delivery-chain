#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 --version || { echo '请安装 Python 3.11+'; exit 1; }
python3 app/server.py
