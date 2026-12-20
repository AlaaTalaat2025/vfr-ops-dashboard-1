@echo off
set "VBS=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StockSyncProxy.vbs"
if exist "%VBS%" (
    del "%VBS%"
    echo [OK] Removed from Startup folder.
) else (
    echo [INFO] Not found - already removed.
)
pause
