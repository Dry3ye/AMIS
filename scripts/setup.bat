@echo off
REM ATOS one-time setup: venv, deps, frontend build
cd /d "%~dp0\.."

echo [1/5] Creating Python venv...
python -m venv .venv || goto :error

echo [2/5] Installing backend dependencies...
call .venv\Scripts\pip install --no-deps -r backend\requirements.txt || goto :error
call .venv\Scripts\pip install --no-deps -e backend || goto :error

echo [3/5] Installing frontend dependencies...
cd frontend
call npm ci || goto :error

echo [4/5] Building frontend...
call npm run build || goto :error
cd ..

echo [5/5] Initializing database schema...
call .venv\Scripts\python -m atos.cli db init || goto :error

echo.
echo Setup complete. Run scripts\run_prod.bat to start ATOS.
exit /b 0

:error
echo Setup failed.
exit /b 1