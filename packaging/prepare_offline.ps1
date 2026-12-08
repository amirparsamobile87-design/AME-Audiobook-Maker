<#
.SYNOPSIS
  Prepares an OFFLINE KIT on a Windows PC that has internet, so AvaKetab can later be built/installed
  on machines without internet (typical for port / office networks).

.DESCRIPTION
  Windows PowerShell 5.1 compatible, ASCII-only. Creates:
    offline\python-<ver>-embed-amd64.zip   embedded Python
    offline\get-pip.py                     pip bootstrapper
    offline\wheels\*.whl                   every Python package (Windows 64-bit wheels)
  and, with -Models (default all-fa), downloads the voice models into the repo:
    persian_tts\model\...                  Persian neural model (ParsiGoo / pocket-tts-farsi)
    models\piper\*.onnx(.json)             Piper voices
  Copy the whole repo folder (with offline\ and the models) to the offline build machine and run:
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\prepare_offline.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\prepare_offline.ps1 -Models none
#>
[CmdletBinding()]
param(
    [string]$PythonVersion = "3.11.9",
    # Which models to download: all-fa (Persian voices, default), all (incl. English), none
    [ValidateSet("all-fa", "all", "none")]
    [string]$Models = "all-fa",
    [string]$OfflineDir = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
$ProgressPreference = "SilentlyContinue"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $OfflineDir) { $OfflineDir = Join-Path $RepoRoot "offline" }
$WheelDir = Join-Path $OfflineDir "wheels"
$Bootstrap = Join-Path $OfflineDir "_bootstrap_python"

function Write-Step([string]$Message) { Write-Host ""; Write-Host "==> $Message" -ForegroundColor Cyan }
function Fail([string]$Message) { Write-Host ""; Write-Host "[FAILED] $Message" -ForegroundColor Red; exit 1 }
function Invoke-Native {
    param([string]$FilePath, [string[]]$Arguments)
    Write-Host ("    > " + $FilePath + " " + ($Arguments -join " ")) -ForegroundColor DarkGray
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) { Fail "'$FilePath' exited with code $LASTEXITCODE" }
}
function Save-Url([string]$Url, [string]$Dest) {
    if (Test-Path -LiteralPath $Dest) { Write-Host "    already present: $Dest"; return }
    Write-Host "    downloading $Url"
    try { Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing }
    catch { Fail "Download failed: $Url ($($_.Exception.Message))" }
}

New-Item -ItemType Directory -Force -Path $OfflineDir, $WheelDir | Out-Null

Write-Step "Downloading embedded Python $PythonVersion and get-pip.py"
$pyZipName = "python-$PythonVersion-embed-amd64.zip"
$pyZip = Join-Path $OfflineDir $pyZipName
Save-Url "https://www.python.org/ftp/python/$PythonVersion/$pyZipName" $pyZip
$getPip = Join-Path $OfflineDir "get-pip.py"
Save-Url "https://bootstrap.pypa.io/get-pip.py" $getPip

Write-Step "Creating a temporary Python (to download Windows wheels with correct markers)"
if (Test-Path -LiteralPath $Bootstrap) { Remove-Item -LiteralPath $Bootstrap -Recurse -Force }
Expand-Archive -LiteralPath $pyZip -DestinationPath $Bootstrap -Force
$parts = $PythonVersion.Split(".")
$tag = $parts[0] + $parts[1]
[IO.File]::WriteAllText((Join-Path $Bootstrap ("python" + $tag + "._pth")),
    "python$tag.zip`r`n.`r`nLib\site-packages`r`nimport site`r`n", (New-Object Text.ASCIIEncoding))
$python = Join-Path $Bootstrap "python.exe"
Invoke-Native $python @($getPip, "--no-setuptools", "--no-wheel", "--no-warn-script-location", "--disable-pip-version-check")

Write-Step "Downloading all Python packages into offline\wheels"
$lock = Join-Path $RepoRoot "requirements-lock.txt"
Invoke-Native $python @("-m", "pip", "download", "--disable-pip-version-check", "--only-binary=:all:",
                        "-d", $WheelDir, "-r", $lock)
Invoke-Native $python @("-m", "pip", "download", "--disable-pip-version-check", "--only-binary=:all:",
                        "-d", $WheelDir, "pip")

if ($Models -ne "none") {
    Write-Step "Downloading voice models ($Models) - this can take a while (several hundred MB)"
    Invoke-Native $python @("-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                            "--no-index", "--find-links", $WheelDir, "-r", $lock)
    $env:PYTHONIOENCODING = "utf-8"
    Push-Location $RepoRoot
    try {
        # The embedded runtime ignores the script folder on sys.path; run the server file by absolute path.
        Invoke-Native $python @((Join-Path $RepoRoot "avaketab_server.py"), "--download-model", $Models)
    } finally { Pop-Location }
}

Write-Step "Cleaning up"
Remove-Item -LiteralPath $Bootstrap -Recurse -Force
foreach ($tmp in @("config.ini", "logs", "cache_audio")) {
    $p = Join-Path $RepoRoot $tmp
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}

$size = (Get-ChildItem -LiteralPath $OfflineDir -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host ""
Write-Host ("Offline kit ready: {0} ({1:N0} MB)" -f $OfflineDir, $size) -ForegroundColor Green
Write-Host "Next (on the offline machine): powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Offline -IncludeModels"
