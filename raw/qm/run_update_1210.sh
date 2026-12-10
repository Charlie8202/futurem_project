#!/usr/bin/env bash
# 12-11 수집 사본 갱신 — 어제(2026-12-10)까지. 이미 받은 달은 건너뜀 · 12월은 12-01 ~ 12-10 다시. 앞 화면이 멈추면 다음을 시작하지 않는다.
cd "D:/GitHub/futurem_project" || exit 9
L=raw/qm/update_1210.log
echo "START $(date +%F_%T)" >> $L
.venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_product_inspect --years 2026 --today 2026-12-10 >> raw/qm/product_inspect_unfired/run_stdout.log 2>&1 || { echo "STOP product_inspect rc=$?" >> $L; exit 1; }
echo "DONE product_inspect $(date +%F_%T)" >> $L
for n in molding_inspect knead_psd material_inbound mes_molding_monitor mes_knead_usage mes_dry_furnace; do
  .venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_qm_screen "$n" --years 2026 --today 2026-12-10 >> "raw/qm/$n/run_stdout.log" 2>&1 || { echo "STOP $n rc=$?" >> $L; exit 1; }
  echo "DONE $n $(date +%F_%T)" >> $L
done
.venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_kma_weather --from 2026-12 --to 2026-12 --until 2026-12-10 >> raw/kma/run_stdout.log 2>&1 || { echo "STOP kma rc=$?" >> $L; exit 1; }
echo "DONE kma $(date +%F_%T)" >> $L
echo "ALL DONE $(date +%F_%T)" >> $L
