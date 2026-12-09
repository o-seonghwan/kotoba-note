@echo off
chcp 65001 >nul
cd /d "%~dp0.."
if not exist backend\.venv (
  echo 먼저 scripts\setup.bat 을 실행해 주세요.
  exit /b 1
)
echo 백엔드(8000)와 프론트엔드(5173)를 각각 새 창에서 실행합니다.
start "Kotoba Backend" cmd /k "cd /d %cd%\backend && set PYTHONUTF8=1 && .venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
start "Kotoba Frontend" cmd /k "cd /d %cd%\frontend && npm run dev"
timeout /t 4 >nul
start http://localhost:5173
