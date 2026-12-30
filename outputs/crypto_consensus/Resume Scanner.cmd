@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Watch only
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
".venv\Scripts\python.exe" -B -X utf8 main.py resume
exit /b %ERRORLEVEL%
