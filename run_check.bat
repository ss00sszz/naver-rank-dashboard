@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title 네이버 순위체크 (PC 로컬)

set "AUTO="
if /i "%~1"=="--auto" set "AUTO=1"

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

if defined AUTO goto :run_auto

REM ---------- 4) 대상 선택 메뉴 ----------
:menu
echo.
echo ============================================================
echo   어떤 순위를 체크할까요?
echo ============================================================
echo    1. 전체  (슬립시티 + 월보장)
echo    2. 슬립시티만
echo    3. 월보장만
echo    0. 끝내기
echo.
set "SEL="
set /p "SEL=번호를 입력하고 Enter (그냥 Enter = 1): "
if "%SEL%"=="" set "SEL=1"
set "TARGET="
if "%SEL%"=="1" set "TARGET=all"
if "%SEL%"=="2" set "TARGET=sleepcity"
if "%SEL%"=="3" set "TARGET=wolbojang"
if "%SEL%"=="0" goto :end_ok
if not defined TARGET goto :bad_menu

REM ---------- 5) GitHub 자동 푸시 여부 ----------
set "DEFPUSH=n"
if exist ".git" set "DEFPUSH=y"
echo.
echo 끝나고 GitHub 에 자동으로 올릴까요? (git push)
if "%DEFPUSH%"=="y" echo   이 폴더는 git 저장소예요. 그냥 Enter 를 누르면 자동으로 올려요.
if "%DEFPUSH%"=="n" echo   이 폴더는 git 저장소가 아니에요. 그냥 Enter = 올리지 않음. GitHub 웹에서 두 JSON 파일만 올려도 돼요.
set "PUSHCH="
set /p "PUSHCH=자동 푸시할까요? [y/n] (Enter = %DEFPUSH%): "
if "%PUSHCH%"=="" set "PUSHCH=%DEFPUSH%"
set "PUSHARG=--no-push"
if /i "%PUSHCH%"=="y" set "PUSHARG=--push"

REM ---------- 6) 순위 체크 실행 ----------
:run
echo.
echo [3/3] 순위 체크를 시작합니다.
echo       순차 1개씩 · 2.5초 간격 · 연속 3회 실패하면 자동 중단
echo       창을 닫지 말고 기다려 주세요. 키워드가 많으면 6~7분 걸려요.
echo.
"%VPY%" checker.py --target %TARGET% %PUSHARG%
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" echo [완료] 순위 체크가 끝났어요! Streamlit 순위표를 새로고침해서 확인하세요.
if "%RC%"=="1" echo [오류] 설정이나 데이터 파일에 문제가 있어요. 위 메시지를 확인해 주세요.
if "%RC%"=="2" echo [알림] 연속 실패로 자동 중단됐어요. 성공한 부분까지는 이미 저장됐어요. 30분~1시간 뒤에 다시 실행해 주세요.
if "%RC%"=="3" echo [알림] 체크는 끝났지만 GitHub 자동 푸시에 실패했어요. 위 안내를 확인하거나 GitHub 웹에서 data 폴더의 JSON 두 개를 올려 주세요.
echo.
pause
goto :menu

:bad_menu
echo   1, 2, 3, 0 중에서 골라 주세요.
goto :menu

REM ---------- 작업 스케줄러용: run_check.bat --auto ----------
:run_auto
set "TARGET=all"
set "PUSHARG=--no-push"
if exist ".git" set "PUSHARG=--push"
"%VPY%" checker.py --target %TARGET% %PUSHARG% --log
set "RC=%ERRORLEVEL%"
exit /b %RC%

:no_python
echo.
echo ============================================================
echo  [안내] Python 이 설치되어 있지 않아요.
echo ============================================================
echo  1. 브라우저를 열고 https://www.python.org/downloads/ 에서
echo     "Download Python 3.x" 노란 버튼을 눌러 설치 파일을 받아요.
echo  2. 설치 첫 화면 맨 아래의 [Add python.exe to PATH] 를 꼭 체크!
echo  3. 그다음 [Install Now] 클릭, 설치가 끝나면 이 창을 닫고
echo     run_check.bat 을 다시 더블클릭해 주세요.
echo.
if defined AUTO exit /b 1
pause
exit /b 1

:venv_fail
echo.
echo [오류] 가상환경 .venv 를 만들지 못했어요. Python 설치를 확인해 주세요.
goto :fail

:pip_fail
echo.
echo [오류] 패키지 설치에 실패했어요. 인터넷 연결을 확인하고 다시 실행해 주세요.
goto :fail

:fail
if defined AUTO exit /b 1
pause
exit /b 1

:end_ok
exit /b 0
