param([string]$Time="02:00",[string]$TaskName="UniversityPurchase-DailyBackup")
$ErrorActionPreference="Stop"
if ($Time -notmatch '^([01]\d|2[0-3]):[0-5]\d$') { throw "ساعت را به شکل HH:mm وارد کنید؛ مثال 02:00" }
$project=(Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$runner=Join-Path $project "scripts\run_daily_backup.ps1"
$backupDir="C:\ProgramData\UniversityPurchase\Backups"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$key=[Environment]::GetEnvironmentVariable("BACKUP_ENCRYPTION_KEY","User")
if (-not $key) {
    $bytes=New-Object byte[] 32
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $key=[Convert]::ToBase64String($bytes)
    [Environment]::SetEnvironmentVariable("BACKUP_ENCRYPTION_KEY",$key,"User")
}
try {
    $keyBytes=[Convert]::FromBase64String($key)
    if ($keyBytes.Length -ne 32) { throw "bad key size" }
} catch { throw "کلید BACKUP_ENCRYPTION_KEY موجود معتبر نیست؛ آن را اصلاح یا حذف کنید و دوباره اجرا کنید." }
[Environment]::SetEnvironmentVariable("BACKUP_DIR",$backupDir,"User")
$env:BACKUP_ENCRYPTION_KEY=$key
$env:BACKUP_DIR=$backupDir
$action=New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -ProjectPath `"$project`""
$runAt=[datetime]::Today.Add([TimeSpan]::Parse($Time))
$trigger=New-ScheduledTaskTrigger -Daily -At $runAt
$identity="$env:USERDOMAIN\$env:USERNAME"
$principal=New-ScheduledTaskPrincipal -UserId $identity -LogonType S4U -RunLevel Highest
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Encrypted daily UniversityPurchase database and media backup; 30-day retention." -Force | Out-Null
Write-Host "پشتیبان روزانه ساعت $Time (ساعت محلی سرور) زمان‌بندی شد."
Write-Host "مسیر: $backupDir"
Write-Host "کلید رمزگذاری در متغیر محیطی کاربر ذخیره شد؛ آن را در محل امن جداگانه نگهداری کنید."
