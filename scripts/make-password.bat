@echo off
chcp 65001 >nul
cd /d "%~dp0..\backend"
if not exist .venv (
  echo 먼저 scripts\setup.bat 을 실행해 주세요.
  exit /b 1
)
rem 클라우드 로그인 비밀번호의 해시와 세션 비밀값을 만든다(비밀번호 원문은 어디에도 저장하지 않음)
set PYTHONUTF8=1
.venv\Scripts\python -m app.auth
echo.
pause
