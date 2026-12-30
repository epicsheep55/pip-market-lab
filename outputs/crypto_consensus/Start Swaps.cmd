@echo off
echo Wallet operations are disabled in the public research edition.
exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Authorize automatic Solana mainnet swaps
cd /d "%~dp0" || exit /b 1
echo Real funds at risk. Open Pip first. Automatic swaps require explicit local confirmation.
echo The first approved session fixes the wallet profile. Match it when restarting.
echo 1   Fixed limit with a 24-hour pause below $8.50
echo 2   Original votes, available balance up to $10. No account-wide pause. You could lose it all.
echo 3   Experimental market votes. Existing balance profile only. You could lose it all.
echo X   Cancel
"%SystemRoot%\System32\choice.exe" /C 123X /N /M "Choose 1, 2, 3 or X "
if errorlevel 4 exit /b 1
if errorlevel 3 goto market
if errorlevel 2 goto available
if not errorlevel 1 exit /b 1
call "%~dp0Pip.cmd" arm
goto finish
:available
call "%~dp0Pip.cmd" arm-balance
goto finish
:market
call "%~dp0Pip.cmd" arm-market
:finish
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
