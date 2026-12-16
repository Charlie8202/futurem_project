# Futurem 백업 — 백업.bat 이 부른다(2026-12-16). 원클릭: 묻지 않고 바로 뜬다.
# 담는 것(사용자 데이터 · 상태): app\data(원본 DB) · app\raw(원본 응답) · app\outputs(지금 run · current.txt · daily 기록 · 추출본) ·
#   app\analysis_pipeline\config.json · app\dash_host.txt · %USERPROFILE%\.futurem(열쇠 · 메일 받는 사람 — EP 세션 파일은 뺌)
# 안 담는 것: runtime · 코드 · 스킬(꾸러미에 그대로 있다) · 지난 run(지금 run 만)
# 자리: 기본 <꾸러미>\backup\ · 다른 드라이브로 하려면 <꾸러미>\backup_dir.txt 에 폴더 한 줄. 최근 KEEP 개만 남긴다.
param([int]$Keep = 2)
$ErrorActionPreference = 'Stop'
$Pkg = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Pkg 'app'
function Say($m) { Write-Host $m }
$dirFile = Join-Path $Pkg 'backup_dir.txt'
$Root = if (Test-Path $dirFile) { (Get-Content $dirFile -Raw).Trim() } else { Join-Path $Pkg 'backup' }
New-Item -ItemType Directory -Force -Path $Root | Out-Null

# 매일 갱신이 도는 중이면 하지 않는다(반쯤 쓰인 DB 를 담지 않게)
$lock = Join-Path $App 'outputs\daily\lock.json'
if (Test-Path $lock) {
  $pid0 = (Get-Content $lock -Raw | ConvertFrom-Json).pid
  if (Get-Process -Id $pid0 -ErrorAction SilentlyContinue) { Say "매일 갱신이 도는 중입니다(pid $pid0) — 끝난 뒤 다시 누르세요."; exit 2 }
}
# 자리 확인(대략 data + raw + 지금 run 크기)
$cur = (Get-Content (Join-Path $App 'outputs\current.txt') -Raw -Encoding UTF8).Trim()
$need = 0
foreach ($p in @((Join-Path $App 'data'), (Join-Path $App 'raw'), $cur, (Join-Path $App 'outputs\_drm_extract'))) {
  if (Test-Path $p) { $need += (Get-ChildItem $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }
}
$drive = (Get-Item $Root).PSDrive
if ($drive.Free -lt $need * 1.1) {
  Say ("자리가 모자랍니다 — 필요 {0:N1}GB · 남음 {1:N1}GB ({2}). backup_dir.txt 로 다른 드라이브를 주세요." -f ($need / 1GB), ($drive.Free / 1GB), $Root); exit 1
}

$stamp = Get-Date -Format 'yyyyMMdd_HHmm'
$B = Join-Path $Root "Futurem_백업_$stamp"
Say ("== 백업 시작 → $B (약 {0:N1}GB)" -f ($need / 1GB))
function Copy-Dir($src, $dst) {
  if (-not (Test-Path $src)) { return }
  & robocopy.exe $src $dst /E /R:1 /W:1 /MT:8 /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "복사 실패: $src (robocopy $LASTEXITCODE)" }
}
Copy-Dir (Join-Path $App 'data') (Join-Path $B 'app\data')
Copy-Dir (Join-Path $App 'raw') (Join-Path $B 'app\raw')
Copy-Dir (Join-Path $App 'outputs\_drm_extract') (Join-Path $B 'app\outputs\_drm_extract')
Copy-Dir (Join-Path $App 'outputs\daily') (Join-Path $B 'app\outputs\daily')
if (Test-Path $cur) { Copy-Dir $cur (Join-Path $B ('app\outputs\' + (Split-Path $cur -Leaf))) }
foreach ($f in 'outputs\current.txt', 'outputs\daily_status.json', 'analysis_pipeline\config.json', 'dash_host.txt') {
  $s = Join-Path $App $f
  if (Test-Path $s) { $d = Join-Path $B "app\$f"; New-Item -ItemType Directory -Force -Path (Split-Path $d) | Out-Null; Copy-Item $s $d -Force }
}
$hf = Join-Path $env:USERPROFILE '.futurem'
if (Test-Path $hf) {
  & robocopy.exe $hf (Join-Path $B 'user_futurem') /E /XF 'ep_session*.json' /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
}
@{ 만든때 = (Get-Date -Format 's'); PC = $env:COMPUTERNAME; 사용자 = $env:USERNAME; 꾸러미 = $Pkg; 지금_run = (Split-Path $cur -Leaf) } |
  ConvertTo-Json | Out-File (Join-Path $B 'backup_info.json') -Encoding UTF8

# 오래된 백업 정리 — 최근 $Keep 개만
$all = Get-ChildItem $Root -Directory -Filter 'Futurem_백업_*' | Sort-Object Name -Descending
foreach ($o in ($all | Select-Object -Skip $Keep)) { Remove-Item $o.FullName -Recurse -Force; Say "  오래된 백업 지움: $($o.Name)" }
Say "== 백업 끝: $B"
