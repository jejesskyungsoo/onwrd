[CmdletBinding()]
param([string]$Python312 = '', [switch]$ImportSources, [switch]$Sqlite)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$venv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venv)) {
    if ($Python312) {
        & $Python312 -c 'import sys; assert sys.version_info[:2] == (3, 12)'
        if ($LASTEXITCODE) { throw 'Gunakan interpreter Python 3.12.' }
        & $Python312 -m venv .venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
    } else {
        & python -c 'import sys; assert sys.version_info[:2] == (3, 12)'
        if ($LASTEXITCODE) { throw 'Pasang Python 3.12 atau atur -Python312.' }
        & python -m venv .venv
    }
    if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $venv)) { throw 'Pembuatan .venv gagal. Gunakan -Python312 dengan path interpreter.' }
}
& $venv -c 'import sys; assert sys.version_info[:2] == (3, 12); print(sys.version.split()[0])'
if ($LASTEXITCODE) { throw 'Virtual environment yang ada harus menggunakan Python 3.12.' }
try { & (Join-Path $PSScriptRoot '.venv\Scripts\Activate.ps1') } catch { Write-Host 'Menjalankan interpreter .venv secara langsung.' }
& $venv -m pip install --upgrade pip
if ($LASTEXITCODE) { throw 'Pembaruan pip gagal.' }
& $venv -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'Instalasi dependencies Python gagal.' }
& $venv -m pip check
if ($LASTEXITCODE) { throw 'Dependensi Python tidak konsisten.' }
npm.cmd ci --no-audit --no-fund
if ($LASTEXITCODE) { throw 'Instalasi dependencies npm gagal.' }
& (Join-Path $PSScriptRoot 'start.ps1') -PrepareOnly -ImportSources:$ImportSources -Sqlite:$Sqlite
Write-Host 'Setup ONWRD selesai. Jalankan .\start.ps1 untuk membuka aplikasi.'
