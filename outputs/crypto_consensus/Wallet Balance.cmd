@echo off
echo Wallet operations are disabled in the public research edition.
exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Check a wallet without starting trades
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" balance
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
