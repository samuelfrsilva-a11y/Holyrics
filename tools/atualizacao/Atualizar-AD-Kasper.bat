@echo off
chcp 65001 >nul
title Atualizar o AD Kasper
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Atualizar-AD-Kasper.ps1" %*
echo.
pause
