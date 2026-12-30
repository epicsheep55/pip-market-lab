@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Check social connections
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -E -s -B -X utf8 -m data.connection_checks
pause
exit /b 0
:missing
echo Open Pip once to prepare its local environment.
pause
exit /b 1
