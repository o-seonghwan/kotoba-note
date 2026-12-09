@echo off
chcp 65001 >nul
cd /d "%~dp0.."
if not exist backend\.venv (
  echo 먼저 scripts\setup.bat 을 실행해 주세요.
  exit /b 1
)
rem GitHub Pages 화면용: 백엔드만 내 PC(127.0.0.1:8000)에서 실행하고 Pages 주소를 연다
echo 백엔드(127.0.0.1:8000)를 새 창에서 실행합니다. 이 창을 닫아도 되지만 백엔드 창은 켜 두세요.
start "Kotoba Backend" cmd /k "cd /d %cd%\backend && set PYTHONUTF8=1 && .venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
timeout /t 4 >nul
start https://o-seonghwan.github.io/kotoba-note/
