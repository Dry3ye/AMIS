@echo off
REM ATOS production single-process launcher
cd /d "%~dp0\.."
call .venv\Scripts\uvicorn atos.main:app --app-dir backend --host 127.0.0.1 --port 8000 --no-access-log
