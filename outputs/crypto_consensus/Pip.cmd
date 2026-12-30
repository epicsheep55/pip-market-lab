@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="disarm" goto emergency
if /i "%~1"=="stop" goto emergency
if "%~1"=="" (
  start "" "%~dp0..\..\demo\index.html"
  exit /b 0
)
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PIPENV=.venv\Scripts\python.exe"
if not exist "%PIPENV%" goto create
"%PIPENV%" -B -X utf8 -c "import sys; assert sys.version_info>=(3,11); import rich,httpx,dotenv,nacl,solders,mnemonic" >nul 2>nul
if errorlevel 1 goto packages
goto run

:create
echo Preparing a private Python environment in this folder...
where.exe uv.exe >nul 2>nul
if errorlevel 1 goto std
uv.exe venv .venv --python 3.12
if errorlevel 1 goto error
goto packages
:std
where.exe py.exe >nul 2>nul
if errorlevel 1 goto python
py.exe -3.12 -m venv .venv
if not errorlevel 1 goto packages
:python
python.exe -m venv .venv
if errorlevel 1 goto error

:packages
where.exe uv.exe >nul 2>nul
if errorlevel 1 goto standardpip
uv.exe pip install --python "%PIPENV%" -r requirements.txt
if errorlevel 1 goto error
goto run
:standardpip
"%PIPENV%" -m pip install -r requirements.txt
if errorlevel 1 goto error
:run
"%PIPENV%" -B -X utf8 main.py %*
exit /b %errorlevel%
:error
echo Setup failed. Check your internet connection and Python 3.12 or uv installation.
exit /b 1

:emergency
rem Always request a stop before any dependency, interpreter or network check.
set "STOPERR=0"
if not exist "runtime\mainnet\" mkdir "runtime\mainnet" 2>nul
type nul > "runtime\mainnet\DISARM" || set "STOPERR=1"
if defined LOCALAPPDATA if exist "%LOCALAPPDATA%\PipMarketLab\wallet.json" (
  type nul > "%LOCALAPPDATA%\PipMarketLab\DISARM" || set "STOPERR=1"
)
if /i "%~1"=="stop" (
  type nul > "runtime\mainnet\STOP" || set "STOPERR=1"
  echo Scanner stop requested.
)
echo Swap stop requested. Already submitted transactions may still settle.
echo Open positions remain open. Check the wallet session for confirmation.
if "%STOPERR%"=="0" exit /b 0
echo Could not write every stop flag. Press Ctrl+C in the wallet window now.
exit /b 1
