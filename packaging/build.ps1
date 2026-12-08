<#
.SYNOPSIS
  Builds the AvaKetab Studio Windows deliverables (portable folder, portable ZIP, optional installer).

.DESCRIPTION
  Compatible with Windows PowerShell 5.1 (and PowerShell 7). This file is intentionally ASCII-only.

  Output (in .\dist):
    dist\AvaKetab\                       portable folder (private Python in runtime\, no install needed)
    dist\AvaKetab-Portable-<ver>.zip     the same folder zipped
    dist\AvaKetab-Setup-<ver>.exe        one-click installer (only if Inno Setup 6 is installed)

  The build machine needs internet, OR an offline kit prepared with packaging\prepare_offline.ps1
  (python embeddable zip + get-pip.py + wheels in .\offline) and the -Offline switch.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels
#>
[CmdletBinding()]
param(
    # Embedded Python version (3.11.x, 64-bit). 3.11.9 is the last 3.11 release with Windows binaries.
    [string]$PythonVersion = "3.11.9",
    # Use only files from the offline kit (no internet access at all).
    [switch]$Offline,
    # Copy downloaded models (persian_tts\model and models\piper from the repo) into the package.
    [switch]$IncludeModels,
    # Do not build the Inno Setup installer.
    [switch]$SkipInstaller,
    # Do not create the portable ZIP.
    [switch]$SkipZip,
    # Testing only: skip the embedded Python runtime (produces an app-files-only layout).
    [switch]$SkipRuntime,
    # Location of the offline kit (default: <repo>\offline).
    [string]$OfflineDir = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster on PS 5.1
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $OfflineDir) { $OfflineDir = Join-Path $RepoRoot "offline" }
$DistRoot = Join-Path $RepoRoot "dist"
$AppDir = Join-Path $DistRoot "AvaKetab"
$RuntimeDir = Join-Path $AppDir "runtime"
$Version = (Get-Content -LiteralPath (Join-Path $RepoRoot "VERSION") -TotalCount 1).Trim()

function Write-Step([string]$Message) { Write-Host ""; Write-Host "==> $Message" -ForegroundColor Cyan }
function Fail([string]$Message) { Write-Host ""; Write-Host "[BUILD FAILED] $Message" -ForegroundColor Red; exit 1 }

function Invoke-Native {
    # Runs an external program and fails the build on a non-zero exit code (PS 5.1-safe, no stderr redirection).
    param([string]$FilePath, [string[]]$Arguments)
    Write-Host ("    > " + $FilePath + " " + ($Arguments -join " ")) -ForegroundColor DarkGray
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) { Fail "'$FilePath' exited with code $LASTEXITCODE" }
}

function Get-File {
    # Returns a local copy of a file: from the offline kit if present, otherwise downloaded (unless -Offline).
    param([string]$FileName, [string]$Url)
    $local = Join-Path $OfflineDir $FileName
    if (Test-Path -LiteralPath $local) { Write-Host "    using offline copy: $local"; return $local }
    if ($Offline) { Fail "Offline mode: '$FileName' not found in $OfflineDir. Run packaging\prepare_offline.ps1 first." }
    New-Item -ItemType Directory -Force -Path $OfflineDir | Out-Null
    Write-Host "    downloading $Url"
    try { Invoke-WebRequest -Uri $Url -OutFile $local -UseBasicParsing }
    catch { Fail "Download failed: $Url ($($_.Exception.Message)). Check internet/proxy or use -Offline with a prepared kit." }
    return $local
}

function Copy-AppItem([string]$RelativePath) {
    $src = Join-Path $RepoRoot $RelativePath
    if (-not (Test-Path -LiteralPath $src)) { Fail "Missing project file: $RelativePath" }
    $dst = Join-Path $AppDir $RelativePath
    $parent = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Copy-Item -LiteralPath $src -Destination $dst -Recurse -Force
}

Write-Host "AvaKetab Studio build - version $Version" -ForegroundColor Green
Write-Host "Repo: $RepoRoot"
if ($PSVersionTable.PSVersion.Major -lt 5) { Fail "PowerShell 5.1 or newer is required." }

# ---------------------------------------------------------------- 1. clean
Write-Step "Cleaning dist\AvaKetab"
if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null

# ---------------------------------------------------------------- 2. application files
Write-Step "Copying application files"
$appFiles = @(
    "avaketab_server.py", "index.html", "sw.js", "manifest.json", "icon.svg", "icon.ico", ".nojekyll",
    "VERSION", "LICENSE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md", "README.md", "README.fa.md",
    "config.default.ini", "requirements.txt", "requirements-lock.txt",
    "AvaKetab.bat", "AvaKetab-LAN.bat", "install_dependencies.bat",
    "vendor", "docs", "persian_tts\scripts", "persian_tts\voices"
)
foreach ($f in $appFiles) { Copy-AppItem $f }
Get-ChildItem -LiteralPath $AppDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# ---------------------------------------------------------------- 3. optional models
if ($IncludeModels) {
    Write-Step "Bundling models (offline voices)"
    $found = $false
    foreach ($rel in @("persian_tts\model", "models\piper")) {
        $src = Join-Path $RepoRoot $rel
        if ((Test-Path -LiteralPath $src) -and (Get-ChildItem -LiteralPath $src -Recurse -File | Select-Object -First 1)) {
            Copy-AppItem $rel
            $found = $true
            Write-Host "    included $rel"
        } else {
            Write-Host "    (none) $rel" -ForegroundColor Yellow
        }
    }
    if (-not $found) { Fail "-IncludeModels given but no models found. Run packaging\prepare_offline.ps1 (or download them in the app) first." }
}

# ---------------------------------------------------------------- 4. embedded Python runtime
if ($SkipRuntime) {
    Write-Host "    -SkipRuntime: embedded Python NOT included (test layout only)" -ForegroundColor Yellow
} else {
    Write-Step "Preparing embedded Python $PythonVersion (64-bit)"
    $pyZipName = "python-$PythonVersion-embed-amd64.zip"
    $pyZip = Get-File $pyZipName "https://www.python.org/ftp/python/$PythonVersion/$pyZipName"
    Expand-Archive -LiteralPath $pyZip -DestinationPath $RuntimeDir -Force

    # Enable site-packages and put the app folder ("..") on sys.path (embedded Python ignores PYTHONPATH).
    $parts = $PythonVersion.Split(".")
    $tag = $parts[0] + $parts[1]
    $pth = Join-Path $RuntimeDir ("python" + $tag + "._pth")
    $pthText = "python$tag.zip`r`n.`r`nLib\site-packages`r`n..`r`nimport site`r`n"
    [IO.File]::WriteAllText($pth, $pthText, (New-Object Text.ASCIIEncoding))
    $python = Join-Path $RuntimeDir "python.exe"

    # onnxruntime needs the Microsoft Visual C++ 2015-2022 runtime (msvcp140*.dll). The embedded Python only
    # ships vcruntime140*.dll, so copy the C++ runtime DLLs app-locally: target PCs then need no VC++ Redistributable.
    $sys32 = if ($env:SystemRoot) { Join-Path $env:SystemRoot "System32" } else { "" }
    $vcDlls = @("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "msvcp140_atomic_wait.dll",
                "msvcp140_codecvt_ids.dll", "vcruntime140.dll", "vcruntime140_1.dll", "concrt140.dll", "vcomp140.dll")
    $copied = 0
    foreach ($dll in $vcDlls) {
        $src = if ($sys32) { Join-Path $sys32 $dll } else { "" }
        $dst = Join-Path $RuntimeDir $dll
        if ($src -and (Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath $dst)) {
            Copy-Item -LiteralPath $src -Destination $dst
            $copied++
        }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $RuntimeDir "msvcp140.dll"))) {
        Write-Host "    WARNING: msvcp140.dll not found on this build PC. Install the 'Microsoft Visual C++ 2015-2022" -ForegroundColor Yellow
        Write-Host "    Redistributable (x64)' here and rebuild, or install it on every target PC." -ForegroundColor Yellow
    } else {
        Write-Host "    Visual C++ runtime DLLs bundled ($copied copied)"
    }

    Write-Step "Installing pip into the runtime"
    $getPip = Get-File "get-pip.py" "https://bootstrap.pypa.io/get-pip.py"
    $wheelDir = Join-Path $OfflineDir "wheels"
    $pipSource = @()
    if ($Offline) {
        if (-not (Test-Path -LiteralPath $wheelDir)) { Fail "Offline mode: $wheelDir not found. Run packaging\prepare_offline.ps1 first." }
        $pipSource = @("--no-index", "--find-links", $wheelDir)
    }
    Invoke-Native $python (@($getPip, "--no-setuptools", "--no-wheel", "--no-warn-script-location", "--disable-pip-version-check") + $pipSource)

    Write-Step "Installing dependencies (requirements-lock.txt)"
    $lock = Join-Path $RepoRoot "requirements-lock.txt"
    Invoke-Native $python (@("-m", "pip", "install", "--no-cache-dir", "--no-warn-script-location",
                             "--disable-pip-version-check", "-r", $lock) + $pipSource)

    Write-Step "Self-check of the packaged app"
    Push-Location $AppDir
    try { Invoke-Native $python @("avaketab_server.py", "--check") } finally { Pop-Location }
    # remove files created by the self-check so every installation starts clean
    foreach ($tmp in @("config.ini", "logs", "cache_audio", "exports", "ambient_uploads")) {
        $p = Join-Path $AppDir $tmp
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
    }
    Get-ChildItem -LiteralPath $AppDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
}

# ---------------------------------------------------------------- 5. portable zip
if (-not $SkipZip) {
    Write-Step "Creating portable ZIP"
    $zipPath = Join-Path $DistRoot "AvaKetab-Portable-$Version.zip"
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($AppDir, $zipPath, [IO.Compression.CompressionLevel]::Optimal, $true)
    Write-Host "    $zipPath"
}

# ---------------------------------------------------------------- 6. installer (Inno Setup 6)
if (-not $SkipInstaller) {
    Write-Step "Building installer (Inno Setup)"
    $iscc = $null
    $cmd = Get-Command "iscc.exe" -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Path }
    if (-not $iscc) {
        $candidates = @()
        if (${env:ProgramFiles(x86)}) { $candidates += Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe" }
        if ($env:ProgramFiles) { $candidates += Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe" }
        if ($env:LOCALAPPDATA) { $candidates += Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe" }
        foreach ($c in $candidates) { if (Test-Path -LiteralPath $c) { $iscc = $c; break } }
    }
    if (-not $iscc) {
        Write-Host "    Inno Setup 6 not found - installer skipped (the portable ZIP is still usable)." -ForegroundColor Yellow
        Write-Host "    Install it from https://jrsoftware.org/isdl.php and run this script again."
    } elseif ($SkipRuntime) {
        Write-Host "    -SkipRuntime: installer skipped." -ForegroundColor Yellow
    } else {
        $iss = Join-Path $PSScriptRoot "installer\AvaKetab.iss"
        Invoke-Native $iscc @("/Q", "/DMyAppVersion=$Version", "/DSourceDir=$AppDir", "/DOutputDir=$DistRoot", $iss)
        Write-Host "    $(Join-Path $DistRoot "AvaKetab-Setup-$Version.exe")"
    }
}

Write-Host ""
Write-Host "Build finished. Output folder: $DistRoot" -ForegroundColor Green
