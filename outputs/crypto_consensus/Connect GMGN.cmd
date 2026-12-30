@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Read-only GMGN setup
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" connect-gmgn
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
