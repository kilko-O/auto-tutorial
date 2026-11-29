@echo off
chcp 65001 >nul
pushd "%~dp0"

rem Shots dir: the extension always writes events.json into "Downloads\auto-tutorial"
set "SHOTS=%USERPROFILE%\Downloads\auto-tutorial"
set "EXTRA="

if /i "%~1"=="--no-open" (
  set "EXTRA=--no-open"
) else (
  if not "%~1"=="" set "SHOTS=%~1"
)
if /i "%~2"=="--no-open" set "EXTRA=--no-open"

where python >nul 2>&1
if errorlevel 1 (
  echo Python not found. Install Python 3.10+ and keep "Add python.exe to PATH" checked.
  pause
  exit /b 1
)

echo Shots dir: %SHOTS%
echo Browser opens http://127.0.0.1:8766/ after start; recording builds the tutorial automatically.
echo Edit in the review page, then click "Save and build".
echo Keep this window open - closing it stops the service.
echo.

python pipeline\studio.py --shots "%SHOTS%" --out output\latest %EXTRA%
pause
