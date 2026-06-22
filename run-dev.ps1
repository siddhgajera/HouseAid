param(
    [int]$Port = 8000,
    [string]$BindHost = "0.0.0.0",
    [switch]$Public,
    [switch]$SkipChecks
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

$pythonExe = Join-Path $projectRoot "venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    $pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
}
if (-not (Test-Path $pythonExe)) {
    $pythonExe = "python"
}

if (-not $SkipChecks) {
    Write-Host "Running Django system check..." -ForegroundColor Cyan
    & $pythonExe manage.py check
}

if ($Public) {
    $ngrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
    if (-not $ngrokCmd) {
        Write-Host "ngrok is not installed or not on PATH. Install ngrok to use -Public." -ForegroundColor Yellow
    } else {
        Write-Host "Starting ngrok tunnel in a new window..." -ForegroundColor Cyan
        Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$projectRoot'; ngrok http $Port"
    }
}

Write-Host "Starting Django server at http://${BindHost}:${Port}" -ForegroundColor Green
Write-Host "Use your PC IPv4 on the same Wi-Fi, e.g. http://192.168.x.x:${Port}" -ForegroundColor Green
& $pythonExe manage.py runserver "${BindHost}:${Port}"
