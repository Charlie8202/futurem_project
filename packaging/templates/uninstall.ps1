# 예약 작업 · 방화벽 규칙만 지운다(폴더 · 데이터는 그대로 — 다 지우려면 폴더를 지운다).
foreach ($t in 'Futurem_Daily', 'Futurem_Dashboard', 'Futurem_Dashboard_Watch') {
  Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction SilentlyContinue
}
foreach ($p in 8502, 8503) {
  $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
  foreach ($x in $c) { & taskkill.exe /PID $x.OwningProcess /T /F 2>&1 | Out-Null }
}
Remove-NetFirewallRule -DisplayName 'Futurem 8502' -ErrorAction SilentlyContinue
Write-Host "예약 작업 지움 · 대시보드 끔"
