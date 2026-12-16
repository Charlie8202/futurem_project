# DRM(Fasoo) 원본을 해제하지 않고 Excel 읽기 전용으로 열어 첫 시트의 셀 값을 .json 으로 낸다.
#
# - xlsx : Workbooks.Open(ReadOnly) → UsedRange.Value2 (날짜는 MES 가 글자로 내보내므로 글자 그대로,
#          숫자는 double 로 나온다 — 2026-11-24 커밋본과 칸 단위 대조 불일치 0, LOG 49)
# - csv  : Workbooks.OpenText 로 **모든 열을 글자(xlTextFormat)** 로 연다 — 그냥 열면 Excel 이
#          날짜·숫자로 바꿔(예: '.5' → 0.5, '2026-09-01 01:00' → 일련번호) 원문이 사라진다.
# - 결과는 .json 으로만 둔다(.csv·.xlsx 로 저장하면 DRM 이 다시 감싼다).
# - 띄우기·끝내기는 drm-office-read 스킬 부품(사람이 연 Excel 은 건드리지 않는다).
# - 원본은 읽기만 한다. 저장하지 않는다.
#
# 사용: powershell -NoProfile -ExecutionPolicy Bypass -File drm_extract.ps1 -ListFile <목록.txt> -OutDir <폴더>
#   목록 한 줄 = 원본 절대경로. 출력 = <OutDir>\<파일이름>.json  {"file","kind","first_row","first_col","rows":[[...]]}
param([Parameter(Mandatory)][string]$ListFile, [Parameter(Mandatory)][string]$OutDir)
$ErrorActionPreference = 'Stop'
$SkillRoot = if ($env:FUTUREM_SKILLS) { $env:FUTUREM_SKILLS } else { Join-Path $env:USERPROFILE '.claude\skills' }
$S = Join-Path $SkillRoot 'drm-office-read\scripts'
. (Join-Path $S 'office-session.ps1')
. (Join-Path $S 'office-read.ps1')
$paths = Get-Content -LiteralPath $ListFile -Encoding UTF8 | Where-Object { $_.Trim() }
$spawned = @{}; $job = New-OfficeJob
$excel = New-OfficeApp -AppName 'Excel' -SpawnedPids ([ref]$spawned) -Job $job
$enc = New-Object Text.UTF8Encoding $false
$fail = 0
try {
  $k = 0
  foreach ($p in $paths) {
    $k++; $sess = $null; $tmpTxt = $null; $sw = [Diagnostics.Stopwatch]::StartNew()
    $name = [IO.Path]::GetFileName($p)
    $isCsv = $name.ToLower().EndsWith('.csv')
    try {
      if ($isCsv) {
        # 열 수를 모르므로 넉넉히 64열을 글자로 지정한다. 949 = cp949(기상청 CSV)
        # FieldInfo 는 [열번호, 형식] 쌍의 배열(2 = xlTextFormat). COM 에는 배열의 배열로 넘겨야 먹는다.
        $fi = @(); for ($c = 1; $c -le 64; $c++) { $fi += ,@($c, 2) }
        # Excel 은 확장자가 .csv 면 OpenText 의 열 형식을 무시하고 자체 CSV 해석(날짜·숫자 변환)을 한다.
        # 임시 폴더에 .txt 이름으로 복사해 연다(복사본도 DRM 그대로 — 해제하지 않는다). 읽은 뒤 지운다.
        $tmpTxt = Join-Path ([IO.Path]::GetTempPath()) ("drm_extract_" + [guid]::NewGuid().ToString('N') + '.txt')
        Copy-Item -LiteralPath $p -Destination $tmpTxt
        $sess = Open-OwnedDocument -Kind 'Excel' -Collection $excel.Workbooks -Open {
          # OpenText(Filename, Origin=949 cp949, StartRow, DataType=1 구분, TextQualifier=1 ", ConsecDelim, Tab, Semicolon, Comma, Space, Other, OtherChar, FieldInfo)
          $excel.Workbooks.OpenText($tmpTxt, 949, 1, 1, 1, $false, $false, $false, $true, $false, $false, [Type]::Missing, $fi)
          $excel.Workbooks.Item($excel.Workbooks.Count)
        }
      } else {
        $sess = Open-OwnedDocument -Kind 'Excel' -Collection $excel.Workbooks -Open { $excel.Workbooks.Open($p, 0, $true) }
      }
      $wb = $sess.Document
      $ws = $wb.Worksheets.Item(1)
      $u = $ws.UsedRange
      $vals = $u.Value2
      $sb = New-Object Text.StringBuilder
      [void]$sb.Append('{"file":').Append(($name | ConvertTo-Json)).Append(',"kind":"').Append($(if ($isCsv) { 'csv' } else { 'xlsx' }))
      [void]$sb.Append('","first_row":').Append($u.Row).Append(',"first_col":').Append($u.Column).Append(',"rows":[')
      if ($vals -is [array]) {
        $nr = $vals.GetLength(0); $nc = $vals.GetLength(1)
        for ($i = 1; $i -le $nr; $i++) {
          if ($i -gt 1) { [void]$sb.Append(',') }
          $row = New-Object object[] $nc
          for ($j = 1; $j -le $nc; $j++) { $row[$j - 1] = $vals[$i, $j] }
          [void]$sb.Append((ConvertTo-Json -InputObject $row -Compress))
        }
      } elseif ($null -ne $vals) { [void]$sb.Append((ConvertTo-Json -InputObject @($vals) -Compress)) }
      [void]$sb.Append(']}')
      [IO.File]::WriteAllText((Join-Path $OutDir ($name + '.json')), $sb.ToString(), $enc)
      "$k/$($paths.Count) OK $name $([int]$sw.Elapsed.TotalSeconds)s"
    } catch { $fail++; "$k/$($paths.Count) ERR $name $($_.Exception.Message)" }
    finally {
      Close-OwnedDocument $sess
      if ($isCsv -and $tmpTxt -and (Test-Path -LiteralPath $tmpTxt)) { Remove-Item -LiteralPath $tmpTxt -Force -ErrorAction SilentlyContinue }
      $tmpTxt = $null
    }
  }
} finally { Close-OfficeApps -AppByName @{ Excel = $excel } -SpawnedPids $spawned -Job $job }
if ($fail) { exit 1 }
