@echo off
rem Double-click to start the Soul long-run Codex session.
rem Prefers pwsh; falls back to Windows PowerShell 5.1 (the script stays 5.1 compatible).
rem Arguments pass through, e.g.: start-codex.cmd -Resume
where pwsh >nul 2>nul
if %errorlevel%==0 (
  pwsh -NoProfile -File "%~dp0start-codex.ps1" %*
) else (
  echo pwsh not found, using Windows PowerShell 5.1.
  powershell -NoProfile -File "%~dp0start-codex.ps1" %*
)
pause
