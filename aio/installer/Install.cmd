@echo off
title Voodoo Vince Community Patch
setlocal
rem -ExecutionPolicy Bypass: Windows' default policy refuses an unsigned script unzipped from a download. It applies to this one PowerShell process only and changes no setting.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0patch\VinceAIO.ps1" %*
set "result=%errorlevel%"
echo.
pause
exit /b %result%
