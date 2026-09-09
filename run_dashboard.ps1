param([int]$Port = 8502)
$ErrorActionPreference = "Stop"
$Python = "C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONIOENCODING = "utf-8"
& $Python -m streamlit run (Join-Path $Root "dashboard\streamlit_app.py") `
  --server.port $Port --server.headless true --browser.gatherUsageStats false
