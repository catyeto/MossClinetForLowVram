$ErrorActionPreference = "Stop"

$MainScript = "moss_gui_client.py"
if (-not (Test-Path $MainScript)) {
    $pyFiles = Get-ChildItem -Filter "*.py" | Where-Object { $_.Name -notlike "test_*" }
    if ($pyFiles.Count -ge 1) {
        $MainScript = $pyFiles[0].Name
    } else {
        Write-Error "No .py script found in current directory!"
        exit 1
    }
}
$ModuleName = [System.IO.Path]::GetFileNameWithoutExtension($MainScript)

Write-Host "=== 1. Checking Python dependencies ===" -ForegroundColor Cyan
python -m pip install --upgrade pyinstaller requests

Write-Host "=== 2. Generating locale files (zh.json / en.json) ===" -ForegroundColor Cyan
if (-not (Test-Path "locales\zh.json")) {
    python -c "import tkinter as tk; from $ModuleName import MossClientGUI; r=tk.Tk(); app=MossClientGUI(r); r.destroy()"
}

Write-Host "=== 3. Preparing WiX v5.0.2 & WixToolset.UI.wixext.dll ===" -ForegroundColor Cyan
$env:PATH = "$env:USERPROFILE\.dotnet\tools;$env:PATH"
if (-not (Get-Command wix -ErrorAction SilentlyContinue)) {
    dotnet tool install --global wix --version 5.0.2 --add-source https://api.nuget.org/v3/index.json
}

$ExtDir = Join-Path $PSScriptRoot ".wix_ext"
$UiDll = Get-ChildItem -Path $ExtDir -Recurse -Filter "WixToolset.UI.wixext.dll" -ErrorAction SilentlyContinue |
         Where-Object { $_.FullName -like "*wixext5*" } |
         Select-Object -First 1 -ExpandProperty FullName

if (-not $UiDll) {
    New-Item -ItemType Directory -Force -Path $ExtDir | Out-Null
    $NupkgZip = Join-Path $ExtDir "WixToolset.UI.wixext.5.0.2.zip"
    $NupkgUrl = "https://api.nuget.org/v3-flatcontainer/wixtoolset.ui.wixext/5.0.2/wixtoolset.ui.wixext.5.0.2.nupkg"
    Write-Host "Downloading WixToolset.UI.wixext 5.0.2 directly from NuGet CDN..." -ForegroundColor Yellow
    Invoke-WebRequest -Uri $NupkgUrl -OutFile $NupkgZip
    Expand-Archive -Path $NupkgZip -DestinationPath $ExtDir -Force

    $UiDll = Get-ChildItem -Path $ExtDir -Recurse -Filter "WixToolset.UI.wixext.dll" |
             Where-Object { $_.FullName -like "*wixext5*" } |
             Select-Object -First 1 -ExpandProperty FullName
}

if (-not $UiDll) {
    Write-Error "Failed to extract WixToolset.UI.wixext.dll!"
    exit 1
}
Write-Host "Using UI Extension DLL: $UiDll" -ForegroundColor Green

Write-Host "=== 4. Cleaning previous build artifacts ===" -ForegroundColor Cyan
Remove-Item -Recurse -Force build, dist, *.msi -ErrorAction SilentlyContinue

Write-Host "=== 5. Building executable with PyInstaller ===" -ForegroundColor Cyan
pyinstaller --noconfirm --onedir --windowed `
    --name "MossAudioClient" `
    --hidden-import "tkinter" `
    --hidden-import "requests" `
    $MainScript

Write-Host "=== 6. Packaging MSI installer with WiX ===" -ForegroundColor Cyan
wix build Product.wxs `
    -ext "$UiDll" `
    -arch x64 `
    -o "MOSS-Audio-Client-Setup.msi"

Write-Host "`nBuild succeeded! Installer path: $(Resolve-Path 'MOSS-Audio-Client-Setup.msi')" -ForegroundColor Green