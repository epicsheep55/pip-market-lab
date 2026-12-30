@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Market dashboard
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
