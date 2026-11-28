[CmdletBinding()]
param([switch]$SkipBrowser, [switch]$Postgres, [switch]$ReconcileSources)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$old = $env:ONWRD_TEST_PG_URL
try {
    & $python -m pip check
    if ($LASTEXITCODE) { throw 'Pemeriksaan dependencies gagal.' }
    $env:ONWRD_TEST_PG_URL = $null
    & $python -X utf8 -m pytest -q
    if ($LASTEXITCODE) { throw 'Pengujian Python (SQLite) gagal.' }
    if ($Postgres) {
        $local = Get-Content -LiteralPath '.local/postgres-ready.json' -Raw | ConvertFrom-Json
        $env:ONWRD_TEST_PG_URL = $local.databaseUrl
        & $python -X utf8 -m pytest -q
        if ($LASTEXITCODE) { throw 'Pengujian Python (PostgreSQL) gagal.' }
    }
    if ($ReconcileSources) {
        & $python -X utf8 -m scripts.reconcile_sources
        if ($LASTEXITCODE) { throw 'Rekonsiliasi workbook dan database lokal gagal.' }
    }
    npm.cmd run build
    if ($LASTEXITCODE) { throw 'Build React gagal.' }
    if (-not $SkipBrowser) {
        npm.cmd run test:e2e
        if ($LASTEXITCODE) { throw 'Pengujian browser gagal.' }
    }
} finally {
    $env:ONWRD_TEST_PG_URL = $old
}
