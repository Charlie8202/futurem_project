#!/usr/bin/env bash
# 12-11 수집 갱신 이어서(성형 모니터링에서 MES 세션 끊김 → ep-login 뒤). 앞 4화면(제품검사 · 성형검사 · 입도 · 원료)은 끝남.
cd "D:/GitHub/futurem_project" || exit 9
L=raw/qm/update_1210.log
echo "RESUME $(date +%F_%T)" >> $L
for n in mes_molding_monitor mes_knead_usage mes_dry_furnace; do
  .venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_qm_screen "$n" --years 2026 --today 2026-12-10 >> "raw/qm/$n/run_stdout.log" 2>&1 || { echo "STOP $n rc=$?" >> $L; exit 1; }
  echo "DONE $n $(date +%F_%T)" >> $L
done
.venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_kma_weather --from 2026-12 --to 2026-12 --until 2026-12-10 >> raw/kma/run_stdout.log 2>&1 || { echo "STOP kma rc=$?" >> $L; exit 1; }
echo "DONE kma $(date +%F_%T)" >> $L
echo "ALL DONE $(date +%F_%T)" >> $L
