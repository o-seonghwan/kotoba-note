@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
echo [1/3] Python 가상환경 생성 (Python 3.12 권장)
if not exist backend\.venv (
  py -3.12 -m venv backend\.venv || python -m venv backend\.venv || goto :err
)
echo [2/3] 백엔드 패키지 설치
backend\.venv\Scripts\python -m pip install --upgrade pip >nul
backend\.venv\Scripts\pip install -r backend\requirements.txt || goto :err
if not exist backend\.env copy backend\.env.example backend\.env >nul && echo   backend\.env 파일을 만들었습니다. GEMINI_API_KEY 를 입력하세요.
echo [3/3] 프론트엔드 패키지 설치
pushd frontend
call npm install || (popd & goto :err)
popd
echo 데이터베이스 초기화/마이그레이션
pushd backend
.venv\Scripts\python -m app.migrate || (popd & goto :err)
popd
echo.
echo 설치 완료! scripts\run.bat 으로 실행하세요.
exit /b 0
:err
echo.
echo 설치 중 오류가 발생했습니다. 위 메시지를 확인해 주세요. (README의 '오류 해결' 참고)
exit /b 1
