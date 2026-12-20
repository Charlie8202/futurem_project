<#
C3 매일 갱신 띄우기 — 작업 스케줄러 Futurem_Daily(월 ~ 금 05:30)가 부른다(2026-12-15 사용자 승인 · LOG 86).
analysis_pipeline/daily/daily_update.py 를 숨김 창으로 돌리고 기록을 outputs/daily/<날짜>/daily.log 에 남긴다.

2026-12-17 보완(사용자 승인): 12-17 05:30 에 이 파일 줄 끝이 CR CR LF 로 깨져 줄 잇기(`)가 듣지 않아 파이썬을 못 띄우고
1초 만에 「정상 0」으로 끝났다. 그래서 ① 줄 잇기 없이 인자를 표(splat)로 넘기고 ② 끝난 뒤 오늘 상태 파일이 이 실행에서
새로 쓰였는지 본다. 안 쓰였거나 띄우기 자체가 실패하면 → outputs/daily/<날짜>/launch_fail.json · daily_status.json 에
「띄우기 실패」 · PC 알림창(msg) · (파이썬이 서면) 관리자 메일(admin.txt) · 종료 값 1(작업 스케줄러 「마지막 실행 결과」에 드러남).
#>
$ErrorActionPreference = 'Stop'
$Proj = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
$Today = Get-Date -Format 'yyyyMMdd'
$Day = Join-Path $Proj ("outputs\daily\" + $Today)
$Status = Join-Path $Proj 'outputs\daily_status.json'
$U8 = New-Object Text.UTF8Encoding $false
$Started = Get-Date
$why = $null; $rc = $null; $py = $null

try {
  New-Item -ItemType Directory -Force -Path $Day | Out-Null
  # 2026-12-15 사용자 결정: 예약 실행에서 평소 Edge EP 로그인이 안 서면 ep-login 사람 없는 문으로 직접 세운다(collect/ep_guard).
  $env:FUTUREM_EP_AUTOLOGIN = '1'
  $env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUNBUFFERED = '1'
  $py = Join-Path $Proj '.venv\Scripts\python.exe'
  $EnvFile = Join-Path $Proj 'futurem_env.ps1'   # 꾸러미(오프라인 설치)
  if (Test-Path $EnvFile) { . $EnvFile }
  if ($env:FUTUREM_PYTHON) { $py = $env:FUTUREM_PYTHON }
  if (-not (Test-Path $py)) { throw "파이썬이 없다: $py" }
  $sp = @{
    FilePath               = $py
    ArgumentList           = @('-X', 'utf8', '-u', '-m', 'analysis_pipeline.daily.daily_update')
    WorkingDirectory       = $Proj
    WindowStyle            = 'Hidden'
    PassThru               = $true
    RedirectStandardOutput = (Join-Path $Day 'daily.log')
    RedirectStandardError  = (Join-Path $Day 'daily.err')
  }
  # 12-21: Start-Process -Wait 는 자식이 띄운 프로세스(평소 Edge 로그인 창 등)까지 기다려, 파이썬이 끝나도 이 스크립트가 안 끝나
  # 다음 예약이 「이미 실행 중」으로 거절됐다 — 파이썬 하나만 기다린다
  $p = Start-Process @sp
  $p.WaitForExit()
  $rc = $p.ExitCode
  # 오늘 상태 파일이 이 실행에서 새로 쓰였나(날짜 = 오늘 · 쓴 때 ≥ 시작)
  $fresh = $false
  if (Test-Path $Status) {
    $st = [IO.File]::ReadAllText($Status, [Text.Encoding]::UTF8) | ConvertFrom-Json
    $fresh = ($st.'날짜' -eq (Get-Date -Format 'yyyy-MM-dd')) -and ((Get-Item $Status).LastWriteTime -ge $Started.AddSeconds(-5))
  }
  if (-not $fresh) {
    $err = ''
    $ef = Join-Path $Day 'daily.err'
    if (Test-Path $ef) { $err = ((Get-Content $ef -Encoding UTF8 -ErrorAction SilentlyContinue) | Select-Object -Last 3) -join ' / ' }
    $why = "daily_update 가 오늘 상태를 남기지 않았다(종료 $rc) $err"
  } elseif ($st.'결과' -eq '진행') {   # 파이썬이 중간에 죽어 끝 상태를 못 쓴 경우
    $why = "daily_update 가 「$($st.'단계')」 단계에서 끝 상태 없이 멈췄다(종료 $rc)"
  }
} catch {
  $why = "띄우기 실패: $($_.Exception.Message)"
}

if ($why) {
  $now = Get-Date -Format 's'
  $fail = [ordered]@{ '날짜' = (Get-Date -Format 'yyyy-MM-dd'); '시작' = $Started.ToString('s'); '단계' = '띄우기'; '결과' = '띄우기 실패';
                      '까닭' = $why.Trim(); '끝' = $now; '교체' = $false; '시험' = $false }
  $json = $fail | ConvertTo-Json -Depth 3
  try {
    New-Item -ItemType Directory -Force -Path $Day | Out-Null
    [IO.File]::WriteAllText((Join-Path $Day 'launch_fail.json'), $json, $U8)
    [IO.File]::WriteAllText($Status, $json, $U8)
  } catch {}
  $m = "[Futurem 매일 갱신 $(Get-Date -Format 'MM-dd')] 띄우기 실패 — 대시보드는 이전 run 그대로. $why"
  try { & msg.exe * /TIME:3600 $m.Substring(0, [Math]::Min(250, $m.Length)) } catch {}
  # 관리자 메일(admin.txt) — 파이썬이 서는 경우만. 실패 메일은 daily_mail 이 받는 사람을 admin.txt 로 좁힌다.
  if ($py -and (Test-Path $py)) {
    try {
      $mp = @{ FilePath = $py; ArgumentList = @('-X', 'utf8', '-m', 'analysis_pipeline.daily.daily_mail', '--status', $Status)
               WorkingDirectory = $Proj; WindowStyle = 'Hidden'; PassThru = $true
               RedirectStandardOutput = (Join-Path $Day 'launch_fail_mail.log'); RedirectStandardError = (Join-Path $Day 'launch_fail_mail.err') }
      $mq = Start-Process @mp; $mq.WaitForExit()
    } catch {}
  }
  exit 1
}
exit 0
