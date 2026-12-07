#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "[Bedrock Market Tracker] Creating Python virtual environment..."
  python3 -m venv .venv
fi

source .venv/bin/activate
pip install -q -r requirements.txt

echo "[Bedrock Market Tracker] Starting server at http://127.0.0.1:8765"
python3 run.py
