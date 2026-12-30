@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Pip - Export finalized transaction records
cd /d "%~dp0" || exit /b 1
call "%~dp0Pip.cmd" export-ledger
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
