# Usage: .\run.ps1 [-Background] [-Reseed] [-BindHost 0.0.0.0] [-Port 8000] [-Workers 1]
param([switch]$Background, [switch]$Reseed, [string]$BindHost = "127.0.0.1", [int]$Port = 8000, [int]$Workers = 1)
$ErrorActionPreference = "Stop"
if ($Workers -lt 1) { throw "-Workers must be at least 1." }
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force -Path data | Out-Null
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  python -m venv .venv
  & $py -m pip install -q -r requirements.txt
}
& $py -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($Reseed) { & $py seed.py --reseed } else { & $py seed.py }
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$args = @("-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", $Port, "--workers", $Workers)
if ($Background) {
  $p = Start-Process -FilePath $py -ArgumentList $args -RedirectStandardOutput data\server.log -RedirectStandardError data\server.err.log -PassThru -WindowStyle Hidden
  $p.Id | Out-File data\server.pid
  Write-Host "Running in background (PID $($p.Id)), log: data\server.log"
} else {
  & $py @args
}
