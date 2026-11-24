[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port = 8765, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run .\setup-windows.ps1 first.' }
if (-not (Test-Path -LiteralPath '.env')) { throw 'Run setup-windows.ps1 or copy .env.example-windows to .env first.' }
if (-not (Test-Path -LiteralPath 'backend/static/index.html')) { throw 'The frontend is not built. Run .\setup-windows.ps1.' }
$baseUrl = "http://127.0.0.1:$Port"
# Refuse occupied ports: never open a browser to an unrelated local service.
$listener = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, $Port)
try { $listener.Start() } catch { throw "Port $Port is already in use. Choose -Port with another port." } finally { $listener.Stop() }
New-Item -ItemType Directory -Force -Path 'cache' | Out-Null
$serverProcess = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', $Port) -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput 'cache/server.stdout.log' -RedirectStandardError 'cache/server.stderr.log'
$ready = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $serverProcess.Refresh()
    if ($serverProcess.HasExited) { throw 'BrickSetPrint stopped during startup. Check cache/server.stderr.log.' }
    try {
        $health = Invoke-RestMethod "$baseUrl/health" -TimeoutSec 1
        if ($health.status -eq 'healthy') { $ready = $true; break }
    } catch { Start-Sleep -Milliseconds 250 }
}
if (-not $ready) {
    Stop-Process -Id $serverProcess.Id -ErrorAction SilentlyContinue
    throw 'BrickSetPrint did not become ready. Check cache/server.stderr.log.'
}
if (-not $NoBrowser) {
    $chromeCandidates = @(
        (Join-Path ${env:ProgramFiles} 'Google/Chrome/Application/chrome.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Google/Chrome/Application/chrome.exe'),
        (Join-Path $env:LOCALAPPDATA 'Google/Chrome/Application/chrome.exe')
    )
    $chromePath = $chromeCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if ($chromePath) { Start-Process -FilePath $chromePath -ArgumentList $baseUrl }
    else { Write-Host "Chrome was not found. Open Chrome and visit $baseUrl." }
}
Write-Host "BrickSetPrint is running at $baseUrl (process $($serverProcess.Id))."
Write-Host "To stop it: Stop-Process -Id $($serverProcess.Id)"
