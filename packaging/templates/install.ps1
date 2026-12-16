# Futurem 꾸러미 설치 — 설치.bat 이 부른다. 관리자 권한 필요 없음(예약은 이 사용자로).
$ErrorActionPreference = 'Stop'
$Pkg = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Pkg 'app'
$Py  = Join-Path $Pkg 'runtime\python\python.exe'
$U8  = New-Object Text.UTF8Encoding $false
function Say($m) { Write-Host $m }
Say "== Futurem 설치: $Pkg"

# 1. 자리 바꾸기 — config.json project_dir · current.txt
$cfg = Join-Path $App 'analysis_pipeline\config.json'
$t = [IO.File]::ReadAllText($cfg, [Text.Encoding]::UTF8)
$t = $t.Replace('"__APP__"', ('"' + ($App -replace '\\', '/') + '"'))
[IO.File]::WriteAllText($cfg, $t, $U8)
$cur = Join-Path $App 'outputs\current.txt'
if (Test-Path $cur) {
  $c = ([IO.File]::ReadAllText($cur, [Text.Encoding]::UTF8)).Trim().Replace('__APP__', $App)
  [IO.File]::WriteAllText($cur, $c, $U8)
}
$own = Join-Path $App 'outputs\daily\own_runs.json'
if (-not (Test-Path $own)) { [IO.File]::WriteAllText($own, '[]', $U8) }

# 2. .venv 자리(코드가 .venv\Scripts\python.exe 를 부르는 곳) — runtime 파이썬을 가리키는 junction
$venv = Join-Path $App '.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
  New-Item -ItemType Directory -Force -Path $venv | Out-Null
  cmd /c mklink /J "$venv\Scripts" "$Pkg\runtime\python" | Out-Null
}

# 3. 열쇠(keys\) → ~/.futurem
$hf = Join-Path $env:USERPROFILE '.futurem'
New-Item -ItemType Directory -Force -Path $hf | Out-Null
$keys = Join-Path $Pkg 'keys'
if (Test-Path $keys) { Copy-Item -Path "$keys\*" -Destination $hf -Recurse -Force; Say "  열쇠 → $hf" }
if (-not (Test-Path (Join-Path $hf 'daily_mail\to.txt'))) {
  Say "  ⚠ 메일 받는 사람 없음 — $hf\daily_mail\to.txt 에 메일 주소 한 줄을 넣으세요(없으면 메일만 건너뜀)"
}

# 4. 이 PC 주소(메일 링크 · SSO 에 쓰는 대시보드 주소)
$ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
       Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254*' } | Select-Object -First 1).IPAddress
if ($ip) { [IO.File]::WriteAllText((Join-Path $App 'dash_host.txt'), $ip, $U8); Say "  대시보드 주소 http://${ip}:8502/" }

# 5. 파이썬 확인(가볍게)
& $Py -c "import streamlit, pandas, sklearn, openpyxl; print('  파이썬 패키지 OK')"
if ($LASTEXITCODE -ne 0) { throw "파이썬 패키지를 못 실음" }

# 6. 예약 작업 — 대시보드(로그온 때) · 감시(10분) · 매일 갱신(월~금 05:30)
$u = "$env:USERDOMAIN\$env:USERNAME"
$ps = 'powershell.exe'
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 3650) -MultipleInstances IgnoreNew
$dash = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$App\run_dashboard.ps1`"" -WorkingDirectory $App
$tr = New-ScheduledTaskTrigger -AtLogOn -User $u
$tr.Delay = 'PT30S'
Register-ScheduledTask -TaskName 'Futurem_Dashboard' -Action $dash -Trigger $tr -Settings $set -User $u -RunLevel Limited -Force | Out-Null
$watch = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Pkg\dash_watch.ps1`""
$wt = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10)
$wset = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Futurem_Dashboard_Watch' -Action $watch -Trigger $wt -Settings $wset -User $u -RunLevel Limited -Force | Out-Null
$daily = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$App\analysis_pipeline\daily\daily.ps1`""
$dt = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At 05:30
$dset = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Futurem_Daily' -Action $daily -Trigger $dt -Settings $dset -User $u -RunLevel Limited -Force | Out-Null
Say "  예약: Futurem_Dashboard(로그온) · Futurem_Dashboard_Watch(10분) · Futurem_Daily(월~금 05:30)"

# 7. 방화벽(동료 접속) — 관리자가 아니면 건너뜀
try {
  New-NetFirewallRule -DisplayName 'Futurem 8502' -Direction Inbound -Protocol TCP -LocalPort 8502, 8503 -Action Allow -ErrorAction Stop | Out-Null
  Say "  방화벽 8502 · 8503 열림"
} catch { Say "  (방화벽은 관리자 권한이 없어 건너뜀 — 이 PC 에서만 보면 상관없음)" }

# 8. 대시보드 띄우기
Start-ScheduledTask -TaskName 'Futurem_Dashboard'
Say "== 설치 끝. 30초쯤 뒤 http://localhost:8502/ 를 여세요(대시보드_열기.bat)."
