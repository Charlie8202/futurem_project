# Futurem 복원 — 복원.bat 이 부른다(2026-12-16). 원클릭: 가장 최근 백업으로 되돌린다(-Pick 이면 목록에서 고름).
# 순서: 매일 갱신 도는 중이면 멈춤 → 대시보드 끔 → 지금 데이터를 <백업 자리>\_복원전_<시각> 으로 옮겨 둠(같은 드라이브면 바로 · 되돌리기용) →
#   백업을 제자리로 복사 → config.json · current.txt 의 자리를 이 꾸러미로 맞춤 → 대시보드 다시 띄움.
param([switch]$Pick)
$ErrorActionPreference = 'Stop'
$Pkg = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Pkg 'app'
$U8 = New-Object Text.UTF8Encoding $false
function Say($m) { Write-Host $m }
$dirFile = Join-Path $Pkg 'backup_dir.txt'
$Root = if (Test-Path $dirFile) { (Get-Content $dirFile -Raw).Trim() } else { Join-Path $Pkg 'backup' }
$all = @(Get-ChildItem $Root -Directory -Filter 'Futurem_백업_*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending)
if (-not $all) { Say "백업이 없습니다($Root)."; exit 1 }
$B = $all[0]
if ($Pick) {
  for ($i = 0; $i -lt $all.Count; $i++) { Say ("  [{0}] {1}" -f ($i + 1), $all[$i].Name) }
  $n = Read-Host "몇 번으로 되돌릴까요(엔터 = 1)"
  if ($n) { $B = $all[[int]$n - 1] }
}
Say "== 복원: $($B.Name) → $App"

$lock = Join-Path $App 'outputs\daily\lock.json'
if (Test-Path $lock) {
  $pid0 = (Get-Content $lock -Raw | ConvertFrom-Json).pid
  if (Get-Process -Id $pid0 -ErrorAction SilentlyContinue) { Say "매일 갱신이 도는 중입니다(pid $pid0) — 끝난 뒤 다시 누르세요."; exit 2 }
  Remove-Item $lock -Force
}
# 대시보드 끔(감시 예약이 10분 안에 다시 띄우지 않게 잠깐 멈춤)
Disable-ScheduledTask -TaskName 'Futurem_Dashboard_Watch' -ErrorAction SilentlyContinue | Out-Null
foreach ($p in 8502, 8503) {
  foreach ($c in @(Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue)) { & taskkill.exe /PID $c.OwningProcess /T /F 2>&1 | Out-Null }
}
Start-Sleep -Seconds 2
try {
  # 지금 데이터를 옆으로(되돌리기용 — 직전 하나만 남김)
  $aside = Join-Path $Root ('_복원전_' + (Get-Date -Format 'yyyyMMdd_HHmm'))
  Get-ChildItem $Root -Directory -Filter '_복원전_*' | ForEach-Object { Remove-Item $_.FullName -Recurse -Force }
  New-Item -ItemType Directory -Force -Path (Join-Path $aside 'app\outputs') | Out-Null
  foreach ($d in 'data', 'raw') { if (Test-Path (Join-Path $App $d)) { Move-Item (Join-Path $App $d) (Join-Path $aside "app\$d") } }
  foreach ($d in @(Get-ChildItem (Join-Path $App 'outputs') -Directory | Where-Object { $_.Name -like 'run_*' -or $_.Name -in '_drm_extract', 'daily' })) {
    Move-Item $d.FullName (Join-Path $aside ('app\outputs\' + $d.Name))
  }
  Say "  지금 데이터 → $aside"
  # 백업 → 제자리
  & robocopy.exe (Join-Path $B.FullName 'app') $App /E /R:1 /W:1 /MT:8 /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "복사 실패(robocopy $LASTEXITCODE)" }
  $uf = Join-Path $B.FullName 'user_futurem'
  if (Test-Path $uf) { & robocopy.exe $uf (Join-Path $env:USERPROFILE '.futurem') /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null }
  # 자리 맞춤 — 다른 PC · 다른 폴더의 백업이어도 이 꾸러미를 가리키게
  $cfg = Join-Path $App 'analysis_pipeline\config.json'
  $t = [IO.File]::ReadAllText($cfg, [Text.Encoding]::UTF8)
  $t = [regex]::Replace($t, '"project_dir":\s*"[^"]*"', ('"project_dir": "' + ($App -replace '\\', '/') + '"'))
  [IO.File]::WriteAllText($cfg, $t, $U8)
  $curF = Join-Path $App 'outputs\current.txt'
  $runName = Split-Path ((Get-Content $curF -Raw -Encoding UTF8).Trim()) -Leaf
  [IO.File]::WriteAllText($curF, (Join-Path $App "outputs\$runName"), $U8)
  Say "  지금 run = $runName"
} finally {
  Enable-ScheduledTask -TaskName 'Futurem_Dashboard_Watch' -ErrorAction SilentlyContinue | Out-Null
  Start-ScheduledTask -TaskName 'Futurem_Dashboard' -ErrorAction SilentlyContinue
}
Say "== 복원 끝. 30초쯤 뒤 대시보드가 다시 뜹니다. 복원 전 데이터는 $aside 에 있습니다(필요 없으면 지워도 됩니다)."
