$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Python محیط مجازی پیدا نشد: $Python" }
$OldLocation = Get-Location
$OldSettings = $env:DJANGO_SETTINGS_MODULE
try {
    Set-Location $ProjectRoot
    $env:DJANGO_SETTINGS_MODULE = "procurement.test_settings"
    Write-Host "1/4 - کامپایل کدهای Python"
    & $Python -m compileall -q accounts organization purchasing procurement web notifications
    if ($LASTEXITCODE -ne 0) { throw "کامپایل کدها ناموفق بود." }
    Write-Host "2/4 - بررسی تنظیمات Django"
    & $Python manage.py check
    if ($LASTEXITCODE -ne 0) { throw "Django check ناموفق بود." }
    Write-Host "3/4 - بررسی migrationها بدون ساخت یا اعمال آن‌ها"
    & $Python manage.py makemigrations --check --dry-run
    if ($LASTEXITCODE -ne 0) { throw "بررسی migrationها ناموفق بود." }
    Write-Host "4/4 - اجرای همهٔ تست‌ها با SQLite حافظه‌ای"
    & $Python manage.py test --verbosity 2
    if ($LASTEXITCODE -ne 0) { throw "حداقل یک تست ناموفق بود." }
    Write-Host "همهٔ بررسی‌ها و تست‌ها با موفقیت تمام شدند."
} finally {
    if ($null -eq $OldSettings) { Remove-Item Env:DJANGO_SETTINGS_MODULE -ErrorAction SilentlyContinue }
    else { $env:DJANGO_SETTINGS_MODULE = $OldSettings }
    Set-Location $OldLocation
}
