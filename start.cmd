@echo off
setlocal enableextensions
chcp 65001>nul
pushd "%~dp0"

set "APPDIR=%~dp0"
if "%APPDIR:~-1%"=="\" set "APPDIR=%APPDIR:~0,-1%"

title Auto Tutorial Studio

if not exist "pipeline\studio.py" (
  echo [X] pipeline\studio.py not found.
  echo     Unzip the whole folder first, then double-click start.cmd INSIDE the folder.
  echo     Current folder: %APPDIR%
  echo.
  pause
  exit /b 1
)

echo ================================================================
echo  Auto Tutorial Studio
echo ================================================================

rem ---------- 1. find a usable Python 3.10+ ----------
set "PY="
for /f "delims=" %%p in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%p"
if defined PY echo %PY% | find /i "WindowsApps" >nul && set "PY="

if not defined PY (
  for /f "delims=" %%p in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%p"
  if defined PY echo %PY% | find /i "WindowsApps" >nul && set "PY="
)

if not defined PY (
  for %%d in (
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "C:\Program Files\Python313\python.exe"
    "C:\Program Files\Python312\python.exe"
    "C:\Program Files\Python311\python.exe"
    "C:\Program Files\Python310\python.exe"
    "C:\Python313\python.exe"
    "C:\Python312\python.exe"
  ) do if exist "%%~d" set "PY=%%~d"
)

if not defined PY (
  echo [X] No Python found on this PC.
  echo     1^) Install Python 3.10+ from https://www.python.org/downloads/windows/
  echo     2^) On the first installer screen, tick "Add python.exe to PATH"
  echo     3^) Run this start.cmd again
  echo.
  pause
  exit /b 1
)

"%PY%" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo [X] Python is too old: "%PY%"
  "%PY%" -c "import sys;print(sys.version)"
  echo     Need 3.10 or newer, 3.13 recommended.
  echo.
  pause
  exit /b 1
)
echo Python: "%PY%"

rem ---------- 2. make sure Pillow (required) and python-docx (optional) exist ----------
"%PY%" -c "import PIL" >nul 2>&1
if errorlevel 1 (
  echo Pillow missing, installing ... ^(needs network, 30s-2min^)
  "%PY%" -m pip install --quiet --disable-pip-version-check --no-warn-script-location --timeout 20 --retries 1 pillow
  "%PY%" -c "import PIL" >nul 2>&1
  if errorlevel 1 (
    "%PY%" -m pip install --quiet --disable-pip-version-check --no-warn-script-location --timeout 20 --retries 1 -i https://pypi.tuna.tsinghua.edu.cn/simple pillow
    "%PY%" -c "import PIL" >nul 2>&1
    if errorlevel 1 (
      echo [X] Could not install Pillow. Install it manually:
      echo     "%PY%" -m pip install pillow python-docx
      echo.
      pause
      exit /b 1
    )
  )
  echo Pillow: installed
) else (
  echo Pillow: ok
)

"%PY%" -c "import docx" >nul 2>&1
if errorlevel 1 (
  echo python-docx missing, installing ... ^(Word export; optional^)
  "%PY%" -m pip install --quiet --disable-pip-version-check --no-warn-script-location --timeout 20 --retries 1 python-docx
  "%PY%" -c "import docx" >nul 2>&1
  if errorlevel 1 (
    "%PY%" -m pip install --quiet --disable-pip-version-check --no-warn-script-location --timeout 20 --retries 1 -i https://pypi.tuna.tsinghua.edu.cn/simple python-docx
    "%PY%" -c "import docx" >nul 2>&1
  )
  "%PY%" -c "import docx" >nul 2>&1
  if errorlevel 1 (
    echo [W] python-docx still missing - tutorial.docx will be skipped, md/html still work.
  ) else (
    echo python-docx: installed
  )
) else (
  echo python-docx: ok
)

rem ---------- 3. locate the real Downloads folder (may be redirected to D:) ----------
set "DL="
for /f "skip=1 tokens=2,*" %%a in ('reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders" /v "{374DE290-123F-4565-9164-39C4925E467B}" 2^>nul') do set "DL=%%b"
if defined DL call set "DL=%DL%"
if not defined DL set "DL=%USERPROFILE%\Downloads"
if not exist "%DL%" set "DL=%USERPROFILE%\Downloads"

set "SHOTS=%DL%\auto-tutorial"
set "EXTRA="

if /i "%~1"=="--no-open" (
  set "EXTRA=--no-open"
) else (
  if not "%~1"=="" set "SHOTS=%~1"
)
if /i "%~2"=="--no-open" set "EXTRA=--no-open"

rem If the browser saved events.json somewhere else, follow it instead of guessing.
if not exist "%SHOTS%\events.json" (
  if exist "%USERPROFILE%\Downloads\auto-tutorial\events.json" set "SHOTS=%USERPROFILE%\Downloads\auto-tutorial"
  for %%L in (C D E F G) do if exist "%%L:\auto-tutorial\events.json" set "SHOTS=%%L:\auto-tutorial"
)

if not exist "%SHOTS%" md "%SHOTS%" >nul 2>&1

echo Shots dir: %SHOTS%
echo Output dir: %APPDIR%\output\latest
echo.
echo Next steps:
echo   1^) In Chrome/Edge, load the extension from the "extension" folder ^(this PC only, once^)
echo   2^) Record your clicks, then click "stop recording" - events.json is saved automatically
echo   3^) The tutorial is built automatically; edit it in the review page, then click "Save and build"
echo.
echo The browser page opens in a moment. Keep THIS window open - closing it stops the service.
echo ================================================================

"%PY%" pipeline\studio.py --shots "%SHOTS%" --out output\latest %EXTRA%
set "RC=%ERRORLEVEL%"

echo.
echo ================================================================
if not "%RC%"=="0" (
  echo Studio exited with code %RC%.
  echo If the log above ends with a Python error, copy it when asking for help.
) else (
  echo Studio stopped.
)
echo ================================================================
pause
popd
exit /b %RC%
