#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -f .env ]; then cp .env.example .env; echo "Add your GEMINI_API_KEY to the .env file, then run again."; exit 1; fi
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
echo "Open http://localhost:8000"
uvicorn app.main:app --port 8000
