@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 (
  echo.
  echo 安装失败。请确认已安装 Python 3.10 或更高版本，然后重试。
  pause
  exit /b 1
)
echo.
echo 安装完成。用 Cursor 打开本项目后，启用 MCP 服务 l2d-split-mcp。
pause
