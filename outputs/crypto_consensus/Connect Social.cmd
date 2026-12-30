@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Optional social research
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -E -s -B -X utf8 -m data.social_access
if errorlevel 1 goto failed
exit /b 0
:missing
echo Open Pip once to prepare its local environment, then try again.
:failed
echo Social setup did not complete. See docs\FREE_SOCIAL.md.
pause
exit /b 1
