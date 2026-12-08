#!/usr/bin/env bash
# MES 세 화면을 정한 순서대로 하나씩(사용자 결정 12-07). 앞 화면이 멈추면(종료 값 0 아님) 다음을 시작하지 않는다.
cd "c:/Users/POSCOFUTUREM/Documents/GitHub/futurem_project" || exit 9
for n in mes_molding_monitor mes_knead_usage mes_dry_furnace; do
  .venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_qm_screen "$n" --years 2026 2025 2024 2023 >> "raw/qm/$n/run_stdout.log" 2>&1 || { echo "CHAIN STOP at $n" >> raw/qm/mes_chain.log; exit 1; }
  echo "CHAIN DONE $n $(date +%F_%T)" >> raw/qm/mes_chain.log
done
echo "CHAIN ALL DONE $(date +%F_%T)" >> raw/qm/mes_chain.log
