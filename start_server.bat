@echo off
setlocal
cd /d "D:\main po\drkhast kharid 01\v4"

if not defined DJANGO_SECRET_KEY (
    echo ERROR: DJANGO_SECRET_KEY is not set.
    exit /b 1
)
if not defined DJANGO_ALLOWED_HOSTS (
    echo ERROR: DJANGO_ALLOWED_HOSTS is not set.
    exit /b 1
)

set DJANGO_DEBUG=0
call .venv\Scripts\activate.bat
if errorlevel 1 (
    echo ERROR: Could not activate the virtual environment.
    exit /b 1
)
python serve.py
