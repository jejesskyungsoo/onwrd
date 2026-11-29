[CmdletBinding()]
param(
    [switch]$Dev, [switch]$Demo, [switch]$PrepareOnly, [switch]$ImportSources, [switch]$Sqlite,
    [ValidateRange(1024, 65535)][int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Virtual environment belum dibuat. Jalankan setup.ps1.' }

function Invoke-Python {
    & $python -X utf8 @args
    if ($LASTEXITCODE) { throw "Perintah Python ONWRD gagal ($LASTEXITCODE)." }
}
function Test-LoopbackPort([int]$CheckPort) {
    $probe = [Net.Sockets.TcpClient]::new()
    try { return $probe.ConnectAsync('127.0.0.1', $CheckPort).Wait(400) -and $probe.Connected }
    catch { return $false }
    finally { $probe.Dispose() }
}

$oldDatabase = $env:DATABASE_URL
$oldDemoDatabase = $env:DEMO_DATABASE_URL
$oldDataset = $env:ONWRD_DATASET
$oldOrigin = $env:ONWRD_API_ORIGIN
$postgresProcess = $null
$apiProcess = $null
$stopFile = $null
try {
    if ($Demo) { $env:ONWRD_DATASET = 'demo' }
    $hasDatabase = Invoke-Python -c 'import os, sys; from onwrd.config import settings; print(bool(os.getenv(sys.argv[1 if settings().demo else 2])))' DEMO_DATABASE_URL DATABASE_URL
    if ($hasDatabase -eq 'False' -and -not $Sqlite) {
        $localDir = Join-Path $PSScriptRoot '.local'
        [void][IO.Directory]::CreateDirectory($localDir)
        $ready = Join-Path $localDir 'postgres-ready.json'
        $info = Join-Path $localDir 'postgres.json'
        $readyAlready = $false
        if ((Test-Path -LiteralPath $info) -and (Test-Path -LiteralPath $ready)) {
            $pgPort = (Get-Content -LiteralPath $info -Raw | ConvertFrom-Json).port
            $readyAlready = Test-LoopbackPort $pgPort
        }
        if (-not $readyAlready) {
            $stopFile = Join-Path $localDir ("pg-stop-" + [Guid]::NewGuid().ToString('N'))
            $pgScript = Join-Path $PSScriptRoot 'scripts\local-postgres.mjs'
            $startedAt = [DateTime]::UtcNow
            $params = @{
                FilePath = 'node.exe'
                ArgumentList = @(('"' + $pgScript + '"'), ('"' + $stopFile + '"'))
                WorkingDirectory = $PSScriptRoot
                WindowStyle = 'Hidden'
                PassThru = $true
                RedirectStandardOutput = (Join-Path $localDir 'postgres.log')
                RedirectStandardError = (Join-Path $localDir 'postgres-error.log')
            }
            $postgresProcess = Start-Process @params
            $online = $false
            for ($attempt = 0; $attempt -lt 120; $attempt++) {
                if ($postgresProcess.HasExited) { break }
                if ((Test-Path -LiteralPath $ready) -and (Get-Item -LiteralPath $ready).LastWriteTimeUtc -ge $startedAt) {
                    $online = $true
                    break
                }
                Start-Sleep -Milliseconds 350
            }
            if (-not $online) { throw 'PostgreSQL lokal gagal mulai. Periksa .local\postgres-error.log atau konfigurasikan DATABASE_URL.' }
        }
        $local = Get-Content -LiteralPath $ready -Raw | ConvertFrom-Json
        if (-not $env:DATABASE_URL) { $env:DATABASE_URL = $local.databaseUrl }
        if (-not $env:DEMO_DATABASE_URL) { $env:DEMO_DATABASE_URL = $local.demoDatabaseUrl }
    }
    Invoke-Python -m alembic upgrade head
    $isLocal = Invoke-Python -c 'from onwrd.config import settings; s=settings(); print(s.local_database and not s.production)'
    if ($isLocal -eq 'True') { Invoke-Python -m onwrd.cli bootstrap --local-auto }
    if ($ImportSources) { Invoke-Python -m onwrd.cli import-sources }
    if ($PrepareOnly) { return }

    if ($Dev) {
        $env:ONWRD_API_ORIGIN = "http://127.0.0.1:$Port"
        $apiProcess = Start-Process -FilePath $python -ArgumentList @(
            '-X', 'utf8', '-m', 'uvicorn', 'onwrd.app:app', '--host', '127.0.0.1',
            '--port', "$Port", '--reload', '--reload-dir', 'onwrd'
        ) -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
        npm.cmd run dev
        if ($LASTEXITCODE) { throw 'Frontend Vite berhenti dengan error.' }
    } else {
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Build React gagal.' }
        Write-Host "Buka ONWRD di http://127.0.0.1:$Port."
        Invoke-Python -m uvicorn onwrd.app:app --host '127.0.0.1' --port $Port
    }
} finally {
    if ($apiProcess -and -not $apiProcess.HasExited) { Stop-Process -Id $apiProcess.Id -ErrorAction SilentlyContinue }
    if ($postgresProcess -and -not $postgresProcess.HasExited -and $stopFile) {
        [IO.File]::WriteAllText($stopFile, 'stop')
        [void]$postgresProcess.WaitForExit(10000)
    }
    if ($stopFile -and (Test-Path -LiteralPath $stopFile)) { Remove-Item -LiteralPath $stopFile }
    $env:DATABASE_URL = $oldDatabase
    $env:DEMO_DATABASE_URL = $oldDemoDatabase
    $env:ONWRD_DATASET = $oldDataset
    $env:ONWRD_API_ORIGIN = $oldOrigin
}
