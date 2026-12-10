@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
where python >nul 2>nul
if errorlevel 1 (
  echo [MdFlow] 未找到 python，请先安装 Python 3.9+ 并加入 PATH。
  pause
  exit /b 1
)
echo [MdFlow] 启动中... 浏览器会自动打开，按 Ctrl+C 停止。
python -m mdflow %*
pause
