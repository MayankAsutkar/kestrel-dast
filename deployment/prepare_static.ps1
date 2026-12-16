# Build from a fresh directory and link only the allowlisted site to Vercel.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$ProductOrigin)
$ErrorActionPreference = 'Stop'
if ($ProductOrigin -cnotmatch '^https://[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.onrender\.com$') {
    throw 'Use the approved HTTPS Render Product origin, without a trailing slash.'
}
$Repo = Split-Path -Parent $PSScriptRoot
$Build = Join-Path ([System.IO.Path]::GetTempPath()) ("kestrel-" + [guid]::NewGuid().ToString("N"))
$Source = Join-Path $Build 'components/product'
$Site = Join-Path $Build 'dist'
New-Item -ItemType Directory -Path $Source -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Repo 'components/product/ui') -Destination $Source -Recurse
$OldOrigin = $env:KESTREL_CONSOLE_ORIGIN
$OldMode = $env:KESTREL_PUBLIC_STAGING
Push-Location -LiteralPath $Build
try {
    $env:KESTREL_CONSOLE_ORIGIN = $ProductOrigin
    $env:KESTREL_PUBLIC_STAGING = '1'
    node (Join-Path $PSScriptRoot 'static.mjs') | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Static build failed.' }
    $Config = Get-Content -LiteralPath (Join-Path $Repo 'vercel.json') -Raw | ConvertFrom-Json
    $Json = @{ framework=$null; installCommand=''; buildCommand=''; outputDirectory='.'; headers=$Config.headers } | ConvertTo-Json -Depth 20
    [System.IO.File]::WriteAllText((Join-Path $Site 'vercel.json'), $Json, [System.Text.UTF8Encoding]::new($false))
    if ((Get-ChildItem -LiteralPath $Site -File -Force -Recurse).Count -ne 24) { throw 'Unexpected upload inventory.' }
    if (-not (Select-String -LiteralPath (Join-Path $Site 'index.html') -SimpleMatch ($ProductOrigin + '/') -Quiet)) { throw 'Missing console link.' }
    Write-Output $Site
} finally {
    $env:KESTREL_CONSOLE_ORIGIN = $OldOrigin
    $env:KESTREL_PUBLIC_STAGING = $OldMode
    Pop-Location
}
