@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 截图目录：扩展固定写在「下载目录\auto-tutorial」里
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
  echo 没找到 python 命令。请先安装 Python 3.10+，安装时勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)

echo 截图目录：%SHOTS%
echo 浏览器会打开 http://127.0.0.1:8766/ ，录制结束会自动成文；改完点「保存并生成教程」。
echo 关掉这个窗口服务就停了。
echo.

python pipeline\studio.py --shots "%SHOTS%" --out output\latest %EXTRA%
pause
