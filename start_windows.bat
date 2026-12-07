@echo off
cd /d "%~dp0"

if not exist ".venv" (
  echo [Bedrock Market Tracker] Creating Python virtual environment...
  python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install -q -r requirements.txt

echo [Bedrock Market Tracker] Starting server at http://127.0.0.1:8765
python run.py
pause
