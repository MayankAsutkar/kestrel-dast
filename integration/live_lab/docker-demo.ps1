param([ValidateSet('start','v2','v3','status','stop')][string]$Action = 'status')
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Push-Location $root
try { python -m integration.live_lab.docker_cli $Action; exit $LASTEXITCODE }
finally { Pop-Location }
