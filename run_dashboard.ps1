param([int]$Port = 8502)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
# 꾸러미(오프라인 설치 · 2026-12-16): 런타임 · 스킬 · node 를 프로젝트 안에서 쓴다
$Env = Join-Path $Root "futurem_env.ps1"
if (Test-Path $Env) { . $Env }
if ($env:FUTUREM_PYTHON) { $Python = $env:FUTUREM_PYTHON }
if (-not (Test-Path $Python)) {
  throw "가상환경이 없습니다. 먼저 실행: python -m venv .venv; .venv\Scripts\python.exe -m pip install -r dashboard\requirements.txt"
}
$env:PYTHONIOENCODING = "utf-8"

# 이미 대시보드가 떠 있으면 다시 띄우지 않는다 — 작업 스케줄러(로그온 시 자동 실행)와 손 실행이 겹칠 때(2026-11-25)
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
  Write-Output "포트 $Port 에 대시보드가 이미 떠 있다 — 새로 띄우지 않는다"
  exit 0
}

# SSO 중계 서버(8503) — 회사 SSO 가 로그인 결과를 POST 로 보내는 곳. 대시보드와 함께 떠 있어야 로그인이 된다(2026-11-25).
# 이미 떠 있으면 다시 띄우지 않는다. 숨김 창으로 띄우고, 대시보드가 끝나면 함께 끈다.
$RelayPort = 8503
$relay = $null
$listening = Get-NetTCPConnection -LocalPort $RelayPort -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
  $relay = Start-Process -FilePath $Python -ArgumentList @((Join-Path $Root "dashboard\sso_relay.py")) `
    -WorkingDirectory $Root -WindowStyle Hidden -PassThru
}

try {
  & $Python -m streamlit run (Join-Path $Root "dashboard\streamlit_app.py") `
    --server.port $Port --server.headless true --browser.gatherUsageStats false
} finally {
  if ($relay -and -not $relay.HasExited) { Stop-Process -Id $relay.Id -Force -ErrorAction SilentlyContinue }
}
