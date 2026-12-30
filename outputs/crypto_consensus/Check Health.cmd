@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Check scanner and all twelve workers
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" health
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
