@echo off
chcp 65001 >nul
title Reverter o AD Kasper
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Reverter-AD-Kasper.ps1" %*
echo.
pause
