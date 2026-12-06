$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$pythonExe = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
if (Test-Path -LiteralPath $venvPython) {
    & $venvPython -c 'import sys; from importlib.util import find_spec; raise SystemExit(not all(map(find_spec, sys.argv[1:])))' fastapi uvicorn sse_starlette
    if ($LASTEXITCODE -eq 0) { $pythonExe = $venvPython }
}
$baseUrl = 'http://127.0.0.1:8000'

function Test-Workbench {
    try {
        $response = Invoke-WebRequest "$baseUrl/openapi.json" -UseBasicParsing -TimeoutSec 2
        return (($response.Content | ConvertFrom-Json).info.title -eq 'DCE-001 UI')
    } catch { return $false }
}

try {
    if (-not (Test-Workbench)) {
        if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
            throw 'Port 8000 is in use by another service.'
        }
        $env:PYTHONPATH = (Join-Path $projectRoot 'src') + [IO.Path]::PathSeparator + $env:PYTHONPATH
        $env:PYTHONIOENCODING = 'utf-8'
        $logDir = Join-Path $projectRoot 'logs'
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        $server = Start-Process -FilePath $pythonExe -ArgumentList '-m', 'web' -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'web-ui.stdout.log') -RedirectStandardError (Join-Path $logDir 'web-ui.stderr.log') -PassThru
        $ready = $false
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            if (Test-Workbench) { $ready = $true; break }
            if ($server.HasExited) { throw 'Web UI exited. See logs\web-ui.stderr.log.' }
            Start-Sleep -Milliseconds 500
        }
        if (-not $ready) { throw 'Web UI startup timed out. See logs\web-ui.stderr.log.' }
    }
    Start-Process "$baseUrl/app"
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Read-Host 'Press Enter to close'
    exit 1
}
