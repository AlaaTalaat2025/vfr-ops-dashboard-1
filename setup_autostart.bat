@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS=%STARTUP%\StockSyncProxy.vbs"

echo Installing Stock Sync SFTP Proxy to Startup folder...

REM Write a silent VBScript launcher (no console window)
(
echo Set WshShell = CreateObject^("WScript.Shell"^)
echo WshShell.Run "pythonw.exe ""%SCRIPT_DIR%sftp_proxy.py""", 0, False
) > "%VBS%"

if exist "%VBS%" (
    echo.
    echo [OK] Installed to Startup folder.
    echo      Proxy will start silently every time you log in.
    echo.
    echo Starting the proxy now for this session...
    start "" /B pythonw.exe "%SCRIPT_DIR%sftp_proxy.py"
    echo [OK] Proxy running in background.
    echo.
    echo Open the dashboard - the Upload button should turn green within 10 seconds.
) else (
    echo.
    echo [ERROR] Could not write to Startup folder: %STARTUP%
    echo Please copy this file there manually and rename it StockSyncProxy.vbs
)

echo.
pause
