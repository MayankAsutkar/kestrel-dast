param([ValidateSet('start','v2','v3','release','reveal','ai-key','ai-check','status','stop')][string]$Action = 'status', [Parameter(ValueFromRemainingArguments)][string[]]$Rest = @())
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Push-Location $root
try { python -m integration.live_lab.docker_cli $Action @Rest; exit $LASTEXITCODE }
finally { Pop-Location }
