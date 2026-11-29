@echo off
cd /d "D:\main po\drkhast kharid 01\v2"
call .venv\Scripts\activate.bat
set DJANGO_DEBUG=1
python serve.py
