@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title 네이버 순위표 (PC 미리보기)

REM ---------- 1) Python 확인 ----------
set "PY="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto :got_python
python -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=python"
:got_python
if not defined PY goto :no_python

REM ---------- 2) 가상환경 .venv 준비 ----------
if exist ".venv\Scripts\python.exe" goto :venv_ready
echo [1/3] 처음 한 번만 가상환경 .venv 를 만듭니다...
%PY% -m venv .venv
if errorlevel 1 goto :venv_fail
:venv_ready
set "VPY=%~dp0.venv\Scripts\python.exe"

REM ---------- 3) 필요한 패키지 설치 (처음 한 번만) ----------
if exist ".venv\.deps_ok" goto :deps_ready
echo [2/3] 필요한 패키지를 설치합니다. 처음 한 번만 1~3분 걸려요...
echo       streamlit, pandas, requests
"%VPY%" -m pip install --upgrade pip >nul 2>&1
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :pip_fail
echo ok> ".venv\.deps_ok"
:deps_ready

REM ---------- 4) Streamlit 미리보기 실행 ----------
set "STREAMLIT_BROWSER_GATHER_USAGE_STATS=false"
echo.
echo ============================================================
echo   브라우저에서 내 순위표 미리보기를 엽니다.
echo   (검은 창을 닫거나 Ctrl+C 를 누르면 종료돼요)
echo   GitHub / Streamlit Cloud 계정은 필요 없어요.
echo ============================================================
echo.
"%VPY%" -m streamlit run streamlit_app.py
echo.
echo 순위표 미리보기가 종료됐어요.
pause
exit /b 0

:no_python
echo.
echo ============================================================
echo  [안내] Python 이 설치되어 있지 않아요.
echo ============================================================
echo  1. https://www.python.org/downloads/ 에서 Python 3.x 를 설치
echo  2. 설치 첫 화면에서 [Add python.exe to PATH] 꼭 체크
echo  3. 이 창을 닫고 run_dashboard_local.bat 을 다시 더블클릭
echo.
pause
exit /b 1

:venv_fail
echo.
echo [오류] 가상환경 .venv 를 만들지 못했어요. Python 설치를 확인해 주세요.
pause
exit /b 1

:pip_fail
echo.
echo [오류] 패키지 설치에 실패했어요. 인터넷 연결을 확인하고 다시 실행해 주세요.
pause
exit /b 1
