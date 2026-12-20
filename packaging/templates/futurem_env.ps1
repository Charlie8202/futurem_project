# Futurem 꾸러미 환경(2026-12-16) — run_dashboard.ps1 · daily.ps1 이 불러 쓴다.
$AppRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PkgRoot = Split-Path -Parent $AppRoot
$env:FUTUREM_PYTHON = Join-Path $PkgRoot 'runtime\python\python.exe'
$env:FUTUREM_SKILL_PYTHON = $env:FUTUREM_PYTHON   # SAP(bi-matrix-data) 조회도 꾸러미 파이썬(cryptography 담음 · 12-16)
$env:FUTUREM_NODE   = Join-Path $PkgRoot 'runtime\node\node.exe'
$env:FUTUREM_SKILLS = Join-Path $AppRoot 'vendor\skills'
$env:PATH = (Join-Path $PkgRoot 'runtime\node') + ';' + (Join-Path $PkgRoot 'runtime\python') + ';' + $env:PATH
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$hostFile = Join-Path $AppRoot 'dash_host.txt'
if (Test-Path $hostFile) { $env:DASH_PUBLIC_HOST = (Get-Content $hostFile -Raw).Trim() }
