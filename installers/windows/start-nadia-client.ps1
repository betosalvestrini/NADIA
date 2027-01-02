# N.A.D.I.A. Thin Client Launcher (PowerShell 5.1 compatible)
# Zero local LLM weights or Python inference required; opens the bundled static UI paired to a Server.
param(
  [string]$ServerUrl = "",
  [int]$LocalPort = 0
)

$ErrorActionPreference = "Stop"
$WebRoot = Join-Path $PSScriptRoot "web"
if (-not (Test-Path (Join-Path $WebRoot "index.html"))) {
  $WebRoot = Join-Path $PSScriptRoot "..\..\apps\desktop\dist"
}

$IndexFile = Join-Path $WebRoot "index.html"
if (-not (Test-Path $IndexFile)) {
  Write-Error "N.A.D.I.A. Client UI files not found at $WebRoot"
  exit 1
}

$TargetUrl = "file:///" + ($IndexFile -replace "\\", "/")
if ($ServerUrl -and $ServerUrl.Trim() -ne "") {
  $Enc = [System.Uri]::EscapeDataString($ServerUrl.Trim())
  $TargetUrl = $TargetUrl + "?server=" + $Enc
}

# Prefer Edge or Chrome app window for a clean native-like thin client experience
$BrowserCandidates = @(
  "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
)
$Browser = $BrowserCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($Browser) {
  Start-Process -FilePath $Browser -ArgumentList @("--app=$TargetUrl", "--window-size=1180,820")
} else {
  Start-Process $TargetUrl
}
