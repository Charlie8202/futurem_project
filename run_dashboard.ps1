param([int]$Port = 8502)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
  throw "가상환경이 없습니다. 먼저 실행: python -m venv .venv; .venv\Scripts\python.exe -m pip install -r dashboard\requirements.txt"
}
$env:PYTHONIOENCODING = "utf-8"
& $Python -m streamlit run (Join-Path $Root "dashboard\streamlit_app.py") `
  --server.port $Port --server.headless true --browser.gatherUsageStats false
