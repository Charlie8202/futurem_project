"""건조로 온도 시간별 테이블 독립 재현 검증.

원본 xlsx 를 파이프라인과 무관하게 다시 읽어 시간별 6개 존 온도를 재구성하고
dry_furnace_hourly.json 과 대조한다.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import db_raw as core_db_raw  # noqa: E402

C = {"date": 1, "equipment": 2, "time": 3, "ti": [4, 5, 6, 7, 8, 9]}
ZONES = ["TI01", "TI02", "TI03", "TI04", "TI05", "TI06"]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def pdt(d, t):
    d = str(d).strip()[:10]
    t = str(t).strip()
    if len(t) == 4:
        t = "0" + t
    try:
        return datetime.strptime(f"{d} {t[:5]}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def read_raw(cfg):
    by_time = {}
    bad = 0
    for fp in core_config.source_files(cfg, "dry_furnace"):
        for i, row in enumerate(core_db_raw.open_rows(fp)):   # B2 — DB 원본이면 독립 읽기(core/db_raw)
            if i < 1:
                continue
            when = pdt(row[C["date"]], row[C["time"]])
            if when is None:
                bad += 1
                continue
            by_time[when] = {ZONES[k]: num(row[C["ti"][k]]) for k in range(6)}
    return by_time, bad


def main():
    ap = argparse.ArgumentParser(description="건조로 온도 독립 재현 검증")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    hh = {name: i for i, name in enumerate(data["hourly_headers"])}
    pipe = {r[hh["일시"]]: r for r in data["hourly"]}

    by_time, bad = read_raw(cfg)
    checks = []

    ok = len(by_time) == len(pipe) == data["scope"]["rows"]
    checks.append(["시간표 행수 재현", "PASS" if ok else "FAIL",
                   f"원본 {len(by_time)}, 결과 {len(pipe)}"])

    mismatch = 0
    for when, zones in by_time.items():
        key = when.strftime("%Y-%m-%d %H:%M:%S")
        pr = pipe.get(key)
        if pr is None:
            mismatch += 1
            continue
        for z in ZONES:
            got, exp = pr[hh[z]], zones[z]
            if (got is None) != (exp is None) or (got is not None and abs(got - exp) > 1e-9):
                mismatch += 1
                break
    checks.append(["시간별 6개 존 온도 값 재현", "PASS" if mismatch == 0 else "FAIL",
                   f"불일치 {mismatch}"])

    # 갭 재계산
    ts = sorted(by_time)
    gaps = sum(1 for a, b in zip(ts, ts[1:]) if (b - a).total_seconds() != 3600)
    gap_h = sum(int((b - a).total_seconds() / 3600 - 1) for a, b in zip(ts, ts[1:])
                if (b - a).total_seconds() != 3600)
    ok = gaps == data["scope"]["gap_count"] and gap_h == data["scope"]["gap_hours"]
    checks.append(["로그 갭 재현", "PASS" if ok else "FAIL",
                   f"갭 {gaps}구간 {gap_h}시간 (결과 {data['scope']['gap_count']}/{data['scope']['gap_hours']})"])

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
