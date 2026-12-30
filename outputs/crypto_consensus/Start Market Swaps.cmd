@echo off
echo Wallet operations are disabled in the public research edition.
exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Review market strategy swaps
cd /d "%~dp0" || exit /b 1
echo EXPERIMENTAL MARKET STRATEGY - LIVE SOLANA SWAPS
echo This is for an existing balance profile only. No wallet-wide loss pause.
echo Real money can be lost. Unlocking the wallet will not place an order.
echo You can cancel at the confirmation prompt. Keep all secrets private.
call "%~dp0Pip.cmd" arm-market
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
