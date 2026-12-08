param([switch]$Foreground)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = if (Test-Path -LiteralPath '.venv\Scripts\python.exe') { (Resolve-Path '.venv\Scripts\python.exe').Path } else { (Get-Command python -ErrorAction Stop).Source }
if ($Foreground) {
    & $python '.\backend\run_system.py'
    exit $LASTEXITCODE
}
$runtime = Join-Path $PSScriptRoot '.runtime'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$statusPath = Join-Path $runtime 'status.json'
if (Test-Path -LiteralPath $statusPath) {
    $old = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
    if ($old.status -in @('ready', 'starting') -and (Get-Process -Id $old.pid -ErrorAction SilentlyContinue)) {
        throw 'Ya hay una instancia activa. Ejecuta .\stop_all.ps1 antes de reiniciar.'
    }
}
$process = Start-Process -FilePath $python -ArgumentList '"backend\run_system.py"' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime 'manager.log') -RedirectStandardError (Join-Path $runtime 'manager-error.log')
$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 500
    $process.Refresh()
    if (Test-Path -LiteralPath $statusPath) {
        $state = Get-Content -LiteralPath $statusPath -Raw | ConvertFrom-Json
        if ($state.pid -eq $process.Id -and $state.status -eq 'ready') {
            Write-Host "Sistema verificado: $($state.url)" -ForegroundColor Green
            Write-Host 'Certificado local: .runtime\tls-cert.pem.'
            Write-Host 'Para detener: .\stop_all.ps1'
            exit 0
        }
        if ($state.pid -eq $process.Id -and $state.status -eq 'error') { throw $state.message }
    }
    if ($process.HasExited) { throw 'El arranque falló. Revisa .runtime\manager-error.log y los logs de los servicios.' }
}
# Solicita detener solo la instancia creada por este proyecto.
New-Item -ItemType File -Path (Join-Path $runtime 'stop') -Force | Out-Null
throw 'Se agotó el plazo de arranque. Revisa los logs de .runtime.'
