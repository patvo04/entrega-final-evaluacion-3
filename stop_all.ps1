$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot '.runtime'
$statusPath = Join-Path $runtime 'status.json'
if (-not (Test-Path -LiteralPath $statusPath)) { Write-Host 'No hay una instancia registrada.'; exit 0 }
$state = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
if ($state.status -in @('stopped', 'error')) { Write-Host 'El sistema ya está detenido.'; exit 0 }
New-Item -ItemType File -Path (Join-Path $runtime 'stop') -Force | Out-Null
$deadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 400
    $state = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
    if ($state.status -in @('stopped', 'error')) { Write-Host 'Servicios detenidos. Bases de datos conservadas.'; exit 0 }
}
throw 'El supervisor no confirmó la detención. Revisa .runtime\manager-error.log.'
