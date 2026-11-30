# Builds the production Web UI, then writes an allowlisted VPS archive.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $repo '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create the repository Python virtual environment before packaging.'
}

Push-Location (Join-Path $repo 'frontend-src')
try {
    & npm.cmd run build:web
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed ($LASTEXITCODE)." }
} finally {
    Pop-Location
}

& $python (Join-Path $PSScriptRoot 'package_vps_bundle.py')
if ($LASTEXITCODE -ne 0) { throw "VPS packaging failed ($LASTEXITCODE)." }
