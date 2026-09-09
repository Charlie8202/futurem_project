"""CFMG 원료 로트 성적 독립 재현 검증.

원본 xlsx 를 파이프라인과 무관하게 다시 읽어 (원료 Lot No + 등급) 별 검사번호 평균을
재계산하고 material_cfmg_lot_quality.json 과 대조한다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402

GRADE_MAP = {"TCFMG_5-3": "5-3", "TCFMG_3-1": "3-1", "TCFMG_1-": "1-", "TCFMG_M": "M"}
# 원본 열 인덱스 (schemas/material_cfmg.json 과 동일)
C = {"date": 1, "lot": 2, "grade": 3, "supplier": 5,
     "부피비중": 34, "기공율": 33, "흡수율": 35,
     "Al2O3": 37, "CaO": 38, "Fe2O3": 39, "IgLoss": 40, "MgO": 41, "SiO2": 42}
ATTRS = ["MgO", "SiO2", "CaO", "Fe2O3", "Al2O3", "IgLoss", "부피비중", "기공율", "흡수율"]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def txt(v):
    return "" if v is None else str(v).strip()


def read_raw(cfg):
    files = core_config.source_files(cfg, "material_cfmg")
    groups = defaultdict(list)
    invalid = 0
    for fp in files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        ws = wb.active
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue
            lot, grade = txt(row[C["lot"]]), txt(row[C["grade"]])
            if not lot or grade not in GRADE_MAP:
                invalid += 1
                continue
            rec = {a: num(row[C[a]]) for a in ATTRS}
            rec["date"] = str(row[C["date"]])[:10]
            groups[(lot, grade)].append(rec)
    return groups, invalid


def main():
    ap = argparse.ArgumentParser(description="CFMG 원료 성적 독립 재현 검증")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    h = {name: i for i, name in enumerate(data["lot_quality_headers"])}
    pipe = {(r[h["원료LotNo"]], r[h["자재코드"]]): r for r in data["lot_quality"]}

    groups, invalid = read_raw(cfg)
    checks = []

    sc = data["scope"]
    ok = (sc["raw_rows"] == sum(len(v) for v in groups.values())
          and sc["lot_grade_keys"] == len(groups) == len(pipe))
    checks.append(["scope 재현", "PASS" if ok else "FAIL",
                   f"원본행 {sum(len(v) for v in groups.values())}, 로트+등급 {len(groups)}"])

    bad = []
    for key, recs in groups.items():
        pr = pipe.get(key)
        if pr is None:
            bad.append((key, "결과 없음"))
            continue
        if pr[h["검사행수"]] != len(recs):
            bad.append((key, f"검사행수 {pr[h['검사행수']]} != {len(recs)}"))
        for a in ATTRS:
            vals = [r[a] for r in recs if r[a] is not None]
            exp = float(np.mean(vals)) if vals else None
            got = pr[h[a]]
            if exp is None:
                if got is not None:
                    bad.append((key, f"{a} {got} != None"))
            elif got is None or abs(got - exp) > 1e-6:
                bad.append((key, f"{a} {got} != {exp}"))
        if len(bad) > 20:
            break
    checks.append(["로트+등급별 검사번호 평균 재현", "PASS" if not bad else "FAIL",
                   "전체 일치" if not bad else f"불일치 {bad[:5]}"])

    # 등급별 채취일 범위
    grange = defaultdict(list)
    for (lot, grade), recs in groups.items():
        for r in recs:
            if r["date"]:
                grange[GRADE_MAP[grade]].append(r["date"])
    cov_ok = all(
        data["scope"]["grade_coverage"][g]["채취일_범위"] == [min(v), max(v)]
        for g, v in grange.items() if g in data["scope"]["grade_coverage"]
    )
    checks.append(["등급별 채취일 범위 재현", "PASS" if cov_ok else "FAIL",
                   "; ".join(f"{g}:{min(v)}~{max(v)}" for g, v in sorted(grange.items()))])

    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 일치" if overall else "불일치 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    Path(args.input_json).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    main()
