@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 BLDC 电机霍尔磁钢实测采集上位机...
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo 程序异常退出，请查看上方报错信息。
    pause
)
