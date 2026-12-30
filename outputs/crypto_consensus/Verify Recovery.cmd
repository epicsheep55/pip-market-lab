@echo off
echo Wallet operations are disabled in the public research edition.
exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Check your separate encrypted backup
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" verify-backup
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
