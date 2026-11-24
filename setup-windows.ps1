[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$LdviewExecutable,
    [string]$LdrawLibraryPath
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Checked {
    param([string]$File, [string[]]$Arguments)
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$File failed (exit $LASTEXITCODE)." }
}

Invoke-Checked -File $Python -Arguments @('-c', 'import sys; assert sys.version_info >= (3,13), "Python 3.13 or newer is required"')
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    Invoke-Checked -File $Python -Arguments @('-m', 'venv', '.venv')
}
$venvPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
Invoke-Checked -File $venvPython -Arguments @('-m', 'pip', 'install', '-r', 'requirements-windows.txt')

# Download only from the original projects. Existing tools/libraries are preserved.
if (-not $LdviewExecutable) {
    $LdviewExecutable = Join-Path $PSScriptRoot 'tools/ldview/LDView.com'
    if (-not (Test-Path -LiteralPath $LdviewExecutable)) {
        if (Test-Path -LiteralPath 'tools/ldview') { throw 'tools/ldview exists but has no LDView.com. Supply -LdviewExecutable or inspect that folder.' }
        New-Item -ItemType Directory -Force -Path 'tools' | Out-Null
        Invoke-WebRequest 'https://github.com/tcobbs/ldview/releases/download/v4.6/LDView-4600.zip' -OutFile 'tools/LDView-4600.zip'
        Expand-Archive -LiteralPath 'tools/LDView-4600.zip' -DestinationPath 'tools/ldview'
    }
}
if (-not (Test-Path -LiteralPath $LdviewExecutable -PathType Leaf)) { throw 'The supplied LDView executable does not exist.' }
if (-not $LdrawLibraryPath) {
    $LdrawLibraryPath = Join-Path $PSScriptRoot 'data/ldraw/ldraw'
    if (-not (Test-Path -LiteralPath (Join-Path $LdrawLibraryPath 'parts/3001.dat'))) {
        if (Test-Path -LiteralPath 'data/ldraw') { throw 'data/ldraw exists but lacks parts/3001.dat. Supply -LdrawLibraryPath or inspect that folder.' }
        New-Item -ItemType Directory -Force -Path 'data' | Out-Null
        Invoke-WebRequest 'https://library.ldraw.org/library/updates/complete.zip' -OutFile 'data/ldraw-complete.zip'
        Expand-Archive -LiteralPath 'data/ldraw-complete.zip' -DestinationPath 'data/ldraw'
    }
}
if (-not (Test-Path -LiteralPath (Join-Path $LdrawLibraryPath 'parts/3001.dat'))) { throw 'The LDraw path must contain parts/3001.dat and the p directory.' }

# Custom LDD Updates (MIT, stephan3321): shapes for brand-new parts and the artwork for printed parts.
# The app looks for it in an 'ldd' folder next to the LDraw library.
$lddLibrary = Join-Path (Split-Path -Parent $LdrawLibraryPath) 'ldd'
if (-not (Test-Path -LiteralPath (Join-Path $lddLibrary 'Primitives'))) {
    $lddArchive = Join-Path $PSScriptRoot 'data/ldd-20260816_v1.0.zip'
    $lddSha256 = '461c1cff801bcf4ec0d0f9c934fedf84926024d6f3e445359813b3924f36652b'
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $lddArchive) | Out-Null
    if (-not (Test-Path -LiteralPath $lddArchive)) {
        Write-Host 'Downloading the Custom LDD Updates pack (about 200 MB)...'
        Invoke-WebRequest 'https://github.com/stephan3321/LDD-custom-update-releases/releases/download/20260816_v1.0/20260816_v1.0.zip' -OutFile $lddArchive
    }
    if ((Get-FileHash -LiteralPath $lddArchive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $lddSha256) {
        Remove-Item -LiteralPath $lddArchive
        throw 'The LDD pack download did not match the expected file. Run setup again.'
    }
    Invoke-Checked -File $venvPython -Arguments @('-c', 'import sys; from pathlib import Path; from backend.core.ldd_source import install_pack; print(install_pack(Path(sys.argv[1]), Path(sys.argv[2])))', $lddArchive, $lddLibrary)
}

if (-not (Test-Path -LiteralPath '.env')) {
    $environmentText = Get-Content -LiteralPath '.env.example-windows' -Raw
    $secretBytes = New-Object byte[] 32
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($secretBytes) } finally { $generator.Dispose() }
    $jwtSecret = ([BitConverter]::ToString($secretBytes)).Replace('-', '').ToLowerInvariant()
    $environmentText = $environmentText.Replace('replace_with_a_random_local_secret', $jwtSecret)
    # python-dotenv accepts forward slashes, including paths containing spaces.
    $ldviewPath = (Resolve-Path -LiteralPath $LdviewExecutable).Path.Replace('\', '/').Replace("'", "\'")
    $ldrawPath = (Resolve-Path -LiteralPath $LdrawLibraryPath).Path.Replace('\', '/').Replace("'", "\'")
    $environmentText = $environmentText.Replace('./tools/ldview/LDView.com', $ldviewPath).Replace('./data/ldraw/ldraw', $ldrawPath)
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), $environmentText, (New-Object Text.UTF8Encoding($false)))
    Write-Host 'Created private .env. Enter your Rebrickable key there before looking up a set.'
} else {
    Write-Host 'Preserved existing .env. Check LDVIEW_EXECUTABLE and LDRAW_LIBRARY_PATH if you changed tools.'
}

Push-Location -LiteralPath 'frontend'
try {
    Invoke-Checked -File 'npm.cmd' -Arguments @('ci', '--no-audit', '--no-fund')
    Invoke-Checked -File 'npm.cmd' -Arguments @('run', 'build')
} finally { Pop-Location }
New-Item -ItemType Directory -Force -Path 'backend/static' | Out-Null
Copy-Item -Path 'frontend/dist/*' -Destination 'backend/static' -Recurse -Force
Write-Host 'Windows setup complete. Run .\start-windows.ps1.'
