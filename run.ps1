param([int]$Port = 8081, [switch]$Lan)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run: python -m venv .venv; then install requirements.txt using .venv\Scripts\python.exe' }
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.env'))) { throw 'Copy .env.example to .env and fill in your configuration first.' }
    $bindAddress = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
    & $pythonPath -m uvicorn app:app --host $bindAddress --port $Port --workers 1
    exit $LASTEXITCODE
} finally { Pop-Location }
