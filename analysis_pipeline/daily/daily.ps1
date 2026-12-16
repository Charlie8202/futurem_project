<#
C3 매일 갱신 띄우기 — 작업 스케줄러 Futurem_Daily(월 ~ 금 05:30)가 부른다(2026-12-15 사용자 승인 · LOG 86).
analysis_pipeline/daily/daily_update.py 를 숨김 창으로 돌리고 기록을 outputs/daily/<날짜>/daily.log 에 남긴다.
#>
$Proj = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
$Day = Join-Path $Proj ("outputs\daily\" + (Get-Date -Format 'yyyyMMdd'))
New-Item -ItemType Directory -Force -Path $Day | Out-Null
# 2026-12-15 사용자 결정: 예약 실행에서 평소 Edge EP 로그인이 안 서면 ep-login 사람 없는 문으로 직접 세운다(collect/ep_guard).
$env:FUTUREM_EP_AUTOLOGIN = '1'
$env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUNBUFFERED = '1'
$py = Join-Path $Proj '.venv\Scripts\python.exe'
$EnvFile = Join-Path $Proj 'futurem_env.ps1'   # 꾸러미(오프라인 설치)
if (Test-Path $EnvFile) { . $EnvFile }
if ($env:FUTUREM_PYTHON) { $py = $env:FUTUREM_PYTHON }
Start-Process -FilePath $py -ArgumentList @('-X', 'utf8', '-u', '-m', 'analysis_pipeline.daily.daily_update') `
  -WorkingDirectory $Proj -WindowStyle Hidden -Wait `
  -RedirectStandardOutput (Join-Path $Day 'daily.log') -RedirectStandardError (Join-Path $Day 'daily.err')
