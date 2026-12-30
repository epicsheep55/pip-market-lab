@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Stop new swaps
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" disarm
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
