@echo off
echo Wallet operations are disabled in the public research edition.
exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Create and back up a separate Solana wallet
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" setup-wallet
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
