#!/usr/bin/env bash
# 이어서: 1c 사용자재(1월은 이미 받음 · 열쇠 교정 뒤) → 건조로. 앞 화면이 멈추면 다음을 시작하지 않는다.
cd "c:/Users/POSCOFUTUREM/Documents/GitHub/futurem_project" || exit 9
for n in mes_knead_usage mes_dry_furnace; do
  .venv/Scripts/python.exe -X utf8 -u -m analysis_pipeline.collect.collect_qm_screen "$n" --years 2026 2025 2024 2023 >> "raw/qm/$n/run_stdout.log" 2>&1 || { echo "CHAIN STOP at $n" >> raw/qm/mes_chain.log; exit 1; }
  echo "CHAIN DONE $n $(date +%F_%T)" >> raw/qm/mes_chain.log
done
echo "CHAIN ALL DONE $(date +%F_%T)" >> raw/qm/mes_chain.log
