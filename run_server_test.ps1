$ErrorActionPreference = "Stop"
$environmentPath = "Registry::HKEY_CURRENT_USER\Environment"
foreach ($name in @("DJANGO_SECRET_KEY", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "DJANGO_CSRF_ORIGINS")) {
    $stored = Get-ItemProperty -Path $environmentPath -Name $name -ErrorAction SilentlyContinue
    if ($null -ne $stored -and $null -ne $stored.$name) {
        [Environment]::SetEnvironmentVariable($name, [string]$stored.$name, "Process")
    }
}
if (-not $env:DJANGO_DEBUG) { $env:DJANGO_DEBUG = "0" }
if (-not $env:DJANGO_SECRET_KEY) { throw "DJANGO_SECRET_KEY تنظیم نشده است." }
if (-not $env:DJANGO_ALLOWED_HOSTS) { throw "DJANGO_ALLOWED_HOSTS تنظیم نشده است." }
${env:DJANGO_SECRET_KEY} = $p.DJANGO_SECRET_KEY
${env:DJANGO_DEBUG} = $p.DJANGO_DEBUG
${env:DJANGO_ALLOWED_HOSTS} = $p.DJANGO_ALLOWED_HOSTS
${env:DJANGO_CSRF_ORIGINS} = $p.DJANGO_CSRF_ORIGINS
Set-Location 'D:\main po\drkhast kharid 01\v4'
Write-Host "DEBUG=$env:DJANGO_DEBUG"
Write-Host "SECRET_KEY set (hidden): $([bool]$env:DJANGO_SECRET_KEY)"
$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Python محیط مجازی پیدا نشد: $python" }
$pi = Start-Process -FilePath $python -ArgumentList "manage.py","runserver","0.0.0.0:8000" -WorkingDirectory "D:\main po\drkhast kharid 01\v4" -RedirectStandardOutput "runserver.out.log" -RedirectStandardError "runserver.err.log" -PassThru
Start-Sleep -Seconds 5
Write-Host "--- runserver.out.log tail ---"
Get-Content runserver.out.log -Tail 20 -ErrorAction SilentlyContinue
Write-Host "--- runserver.err.log tail ---"
Get-Content runserver.err.log -Tail 20 -ErrorAction SilentlyContinue
Write-Host "--- HTTP test ---"
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:8000/" -TimeoutSec 10 -ErrorAction Stop
    Write-Host "HTTP status: $($r.StatusCode)"
} catch {
    Write-Host "HTTP request failed: $($_.Exception.Message)"
}
Write-Host "--- stopping server ---"
Stop-Process -Id $pi.Id -Force -ErrorAction SilentlyContinue
Write-Host "Done."
