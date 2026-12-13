@echo off
cd /d "%~dp0"
if not exist .env (
  copy .env.example .env >nul
  echo Paste your Gemini API key into the file that opens, save it, close Notepad.
  notepad .env
)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
echo Open http://localhost:8000 in your browser
uvicorn app.main:app --port 8000
pause
