# Windows launcher: start the local engine if needed, then open Set to Print in its own app window
# (no browser tabs or address bar). Used by the Desktop and Start menu shortcuts.
$ErrorActionPreference = 'Stop'
$port = 8765
$url = "http://127.0.0.1:$port"
try {
    $running = (Invoke-RestMethod "$url/health" -TimeoutSec 2).status -eq 'healthy'
} catch { $running = $false }
if (-not $running) {
    try {
        & (Join-Path $PSScriptRoot 'start-windows.ps1') -Port $port -NoBrowser | Out-Null
    } catch {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show("BrickSetPrint could not start: $($_.Exception.Message)", 'BrickSetPrint') | Out-Null
        exit 1
    }
}
$browsers = @(
    (Join-Path ${env:ProgramFiles} 'Google/Chrome/Application/chrome.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Google/Chrome/Application/chrome.exe'),
    (Join-Path $env:LOCALAPPDATA 'Google/Chrome/Application/chrome.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Microsoft/Edge/Application/msedge.exe'),
    (Join-Path ${env:ProgramFiles} 'Microsoft/Edge/Application/msedge.exe')
)
$browser = $browsers | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($browser) { Start-Process -FilePath $browser -ArgumentList "--app=$url", '--window-size=1280,900' }
else { Start-Process $url }
