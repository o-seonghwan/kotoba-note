@echo off
chcp 65001 >nul
cd /d "%~dp0..\backend"
if not exist data\kotoba.db ( echo 데이터베이스 파일이 없습니다. & exit /b 1 )
if not exist backups mkdir backups
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set TS=%%i
copy data\kotoba.db backups\manual-%TS%.db >nul && echo backups\manual-%TS%.db 로 백업했습니다. (서버를 끈 상태에서 실행하는 것을 권장)
