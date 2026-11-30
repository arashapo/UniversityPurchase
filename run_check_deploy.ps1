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
& ".\.venv\Scripts\python.exe" manage.py check --deploy 2>&1
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
