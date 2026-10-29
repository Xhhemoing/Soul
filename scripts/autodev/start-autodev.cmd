@echo off
rem Double-click: run the Soul autodev driver (docs/operations/autodev.md).
rem Prefers pwsh; falls back to Windows PowerShell 5.1 (the driver stays 5.1 compatible).
rem Arguments pass through, e.g.: start-autodev.cmd -MaxCycles 10 -Note "..."
cd /d "%~dp0..\.."
where pwsh >nul 2>nul
if %errorlevel%==0 (
  pwsh -NoProfile -File "%~dp0autodev.ps1" %*
) else (
  echo pwsh not found, using Windows PowerShell 5.1.
  powershell -NoProfile -File "%~dp0autodev.ps1" %*
)
echo autodev exit code %errorlevel%
pause
