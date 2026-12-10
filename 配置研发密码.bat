@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul

set "BLDC_CONFIG_ROOT=%LOCALAPPDATA%"
if not defined BLDC_CONFIG_ROOT set "BLDC_CONFIG_ROOT=%USERPROFILE%\AppData\Local"
set "BLDC_CONFIG_DIR=%BLDC_CONFIG_ROOT%\BLDC_Hall_Calibrator"
set "BLDC_ENGINEER_ENV=%BLDC_CONFIG_DIR%\.env"

if not exist "%BLDC_CONFIG_DIR%" mkdir "%BLDC_CONFIG_DIR%"
if not exist "%BLDC_ENGINEER_ENV%" copy /-Y "%~dp0.env.example" "%BLDC_ENGINEER_ENV%" <nul >nul
if not exist "%BLDC_ENGINEER_ENV%" goto :config_error

start "" "%SystemRoot%\System32\notepad.exe" "%BLDC_ENGINEER_ENV%"
if errorlevel 1 goto :config_error
exit /b 0

:config_error
echo 无法打开研发密码配置文件，请检查以下目录的访问权限。
echo "%BLDC_CONFIG_DIR%"
pause
exit /b 1
