$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Spec = Join-Path $ProjectRoot "procurement.spec"
$Icon = Join-Path $ProjectRoot "assets\universitypurchase.ico"
$PortableDir = Join-Path $ProjectRoot "dist\Portable"

if (-not (Test-Path $Python -PathType Leaf)) {
    throw "Python environment not found: $Python"
}

if (-not (Test-Path $Icon -PathType Leaf)) {
    throw "Application icon not found: $Icon"
}

Push-Location $ProjectRoot
try {
    Write-Host "Building UniversityPurchase Portable..."
    & $Python -m PyInstaller --clean --noconfirm $Spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }

    if (-not (Test-Path (Join-Path $PortableDir "UniversityPurchase.exe") -PathType Leaf)) {
        throw "Portable executable was not created: $PortableDir"
    }

    $Font = Get-ChildItem $PortableDir -Filter "Vazirmatn-Variable.woff2" -Recurse -File |
        Select-Object -First 1
    if (-not $Font) {
        throw "The bundled Persian font is missing from the Portable output."
    }

    Copy-Item (Join-Path $PSScriptRoot "Start-Portable.bat") $PortableDir -Force
    Copy-Item (Join-Path $PSScriptRoot "PORTABLE-README.txt") $PortableDir -Force

    Write-Host ""
    Write-Host "Portable package created:"
    Write-Host $PortableDir
    Write-Host "The PostgreSQL database server is an external prerequisite and is not embedded in this application package."
}
finally {
    Pop-Location
}
