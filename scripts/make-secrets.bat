@echo off
chcp 65001 >nul
cd /d "%~dp0..\backend"
if not exist .venv (
  echo 먼저 scripts\setup.bat 을 실행해 주세요.
  exit /b 1
)
rem 클라우드(구글 로그인)용 비밀값 두 개를 만든다: 세션 서명용, 사용자 Gemini Key 암호화용
set PYTHONUTF8=1
.venv\Scripts\python -m app.auth --secrets
echo.
pause
