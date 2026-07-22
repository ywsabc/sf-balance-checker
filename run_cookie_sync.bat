@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
python sf_ql_sync.py
set "exit_code=%ERRORLEVEL%"
echo.
if not "%exit_code%"=="0" echo 同步失败，请查看上方错误信息。
pause
exit /b %exit_code%
