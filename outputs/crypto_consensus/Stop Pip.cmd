@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Stop the wallet and scanner
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" stop
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
