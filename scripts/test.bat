@echo off
chcp 65001 >nul
cd /d "%~dp0..\backend"
set PYTHONUTF8=1
.venv\Scripts\python -m pytest -q %*
set CODE=%ERRORLEVEL%
cd /d "%~dp0..\frontend"
echo.
echo 프론트엔드 타입 검사
call npx tsc -b
exit /b %CODE%
