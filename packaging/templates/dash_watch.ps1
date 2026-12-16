# 대시보드(8502) 감시 — 10분마다. 응답 없으면 Futurem_Dashboard 를 다시 띄운다.
try {
  if ((Invoke-WebRequest -Uri 'http://127.0.0.1:8502/_stcore/health' -UseBasicParsing -TimeoutSec 15).StatusCode -eq 200) { exit 0 }
} catch {}
$l = Get-NetTCPConnection -LocalPort 8502 -State Listen -ErrorAction SilentlyContinue
foreach ($c in $l) { & taskkill.exe /PID $c.OwningProcess /T /F 2>&1 | Out-Null }
Start-Sleep -Seconds 3
Start-ScheduledTask -TaskName 'Futurem_Dashboard'
