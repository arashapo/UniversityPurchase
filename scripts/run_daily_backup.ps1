param([Parameter(Mandatory=$true)][string]$ProjectPath)
$ErrorActionPreference = "Stop"
Set-Location $ProjectPath
foreach ($file in @(".env","config.env")) {
    $path = Join-Path $ProjectPath $file
    if (Test-Path $path) {
        Get-Content $path | ForEach-Object {
            $line=$_.Trim()
            if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
                $parts=$line -split "=",2
                $name=$parts[0].Trim()
                $value=$parts[1].Trim().Trim('"').Trim("'")
                if ($name -and -not [Environment]::GetEnvironmentVariable($name,"Process")) {
                    [Environment]::SetEnvironmentVariable($name,$value,"Process")
                }
            }
        }
    }
}
if (-not $env:BACKUP_ENCRYPTION_KEY) {
    $env:BACKUP_ENCRYPTION_KEY=[Environment]::GetEnvironmentVariable("BACKUP_ENCRYPTION_KEY","User")
}
if (-not $env:BACKUP_DIR) {
    $env:BACKUP_DIR=[Environment]::GetEnvironmentVariable("BACKUP_DIR","User")
}
if (-not $env:BACKUP_DIR) { $env:BACKUP_DIR="C:\ProgramData\UniversityPurchase\Backups" }
New-Item -ItemType Directory -Path $env:BACKUP_DIR -Force | Out-Null
$python=Join-Path $ProjectPath ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Python محیط مجازی پیدا نشد: $python" }
$log=Join-Path $env:BACKUP_DIR "backup-task.log"
& $python (Join-Path $ProjectPath "manage.py") backup_db --retention-days 30 *>> $log
if ($LASTEXITCODE -ne 0) { throw "پشتیبان‌گیری ناموفق بود. گزارش: $log" }
