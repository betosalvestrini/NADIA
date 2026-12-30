<#
.SYNOPSIS
  One-click Windows installer for N.A.D.I.A. (Phase 20B).
  Supports Everyday Companion mode and Old-Hardware Rescue (--serve-only) mode.
  Compatible with Windows PowerShell 5.1.
#>
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "NADIA"),
    [string]$Model = "gemma-4-e2b",
    [int]$Port = 8080,
    [switch]$RescueServeOnly,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

Write-Host "=== N.A.D.I.A. Windows Installer ==="
Write-Host "InstallDir      : $InstallDir"
Write-Host "Model           : $Model"
Write-Host "Port            : $Port"
Write-Host "RescueServeOnly : $RescueServeOnly"

$venvDir = Join-Path $InstallDir ".venv"
$nadiaExe = Join-Path $venvDir "Scripts\nadia.exe"
$pythonBin = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonBin) {
    $pythonBin = Get-Command py -ErrorAction SilentlyContinue
}

if ($DryRun) {
    Write-Host "[DryRun] Would create $venvDir"
    Write-Host "[DryRun] Would install nadia-ai and prebuilt ik_llama backend"
    if ($RescueServeOnly) {
        Write-Host "[DryRun] Would register logon task running: $nadiaExe serve $Model --serve-only --host 0.0.0.0 --port $Port"
        Write-Host "[DryRun] Would print terminal pairing QR via: $nadiaExe pair"
    } else {
        Write-Host "[DryRun] Would create Desktop shortcut launching N.A.D.I.A. Companion UI (?welcome=1)"
    }
    exit 0
}

if (-not $pythonBin) {
    Write-Error "Python 3.10+ not found in PATH. Install Python from https://www.python.org/downloads/ and re-run."
    exit 1
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null

if (-not (Test-Path $venvDir)) {
    Write-Host "Creating Python virtual environment at $venvDir..."
    & $pythonBin.Source -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$pipExe = Join-Path $venvDir "Scripts\pip.exe"
Write-Host "Installing nadia-ai..."
& $pipExe install --upgrade pip nadia-ai
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Installing prebuilt ik_llama runtime..."
& $nadiaExe backend install ik_llama --prebuilt
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Prebuilt backend install reported a warning; run 'nadia doctor' after setup."
}

$launcherPath = Join-Path $InstallDir "start-nadia.ps1"
if ($RescueServeOnly) {
    $launcher = @(
        "# N.A.D.I.A. Old-Hardware Rescue Serve-Only Launcher"
        "& '$nadiaExe' serve '$Model' --serve-only --host 0.0.0.0 --port $Port --node-name '$env:COMPUTERNAME'"
    ) -join "`r`n"
    Set-Content -Path $launcherPath -Value $launcher -Encoding UTF8
    Write-Host "Registering Windows Task Scheduler logon entry (NadiaRescueGateway)..."
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Minimized -File `"$launcherPath`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    try {
        Register-ScheduledTask -TaskName "NadiaRescueGateway" -Action $action -Trigger $trigger -Force | Out-Null
    } catch {
        Write-Warning "Could not register scheduled task automatically; run $launcherPath manually."
    }
    Write-Host "Pairing QR code (scan from your phone or desktop N.A.D.I.A. app):"
    & $nadiaExe pair
} else {
    $launcher = @(
        "# N.A.D.I.A. Everyday Companion Launcher"
        "Start-Process -WindowStyle Minimized -FilePath '$nadiaExe' -ArgumentList 'serve','$Model','--host','127.0.0.1','--port','$Port'"
        "Start-Sleep -Seconds 3"
        "& '$nadiaExe' ui open --url 'http://127.0.0.1:$Port'"
    ) -join "`r`n"
    Set-Content -Path $launcherPath -Value $launcher -Encoding UTF8

    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnkPath = Join-Path $desktop "N.A.D.I.A..lnk"
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($lnkPath)
    $sc.TargetPath = "powershell.exe"
    $sc.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$launcherPath`""
    $sc.WorkingDirectory = $InstallDir
    $sc.Description = "Launch N.A.D.I.A. Local AI Companion"
    $sc.Save()
    Write-Host "Created Desktop shortcut: $lnkPath"
}

Write-Host "Setup complete! Open http://127.0.0.1:$Port/ui?welcome=1 for the visual setup wizard."
