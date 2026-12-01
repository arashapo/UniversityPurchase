@echo off
setlocal
cd /d "%~dp0"
set "APP_PORTABLE=1"

if not exist "UniversityPurchase.exe" (
    echo UniversityPurchase.exe was not found.
    pause
    exit /b 1
)

"UniversityPurchase.exe"
echo.
echo The server has stopped. Review the message above.
pause
