"""건조로 온도 로그 → 시간별 테이블 (Layer-1 환경 테이블, 날씨와 동형).

- 일자 + 시간 → datetime, 6개 존(TI-01~06) 온도
- 연속성(1시간 간격 갭), 존별 결측 리포트
로트 연결은 build_lot_dataset 에서: 로트의 건조 창 [생산종료, 생산종료+24h] 에서
  존별 평균 6개 + 피크 + 전체평균 (연속 터널로 → 여러 로트가 시각 공유, 행 안 곱함).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

ZONES = ["ti01", "ti02", "ti03", "ti04", "ti05", "ti06"]
ZONE_LABEL = {"ti01": "TI01", "ti02": "TI02", "ti03": "TI03",
              "ti04": "TI04", "ti05": "TI05", "ti06": "TI06"}


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_dt(date_v, time_v):
    d = str(date_v).strip()[:10]
    t = str(time_v).strip()
    if len(t) == 4:  # "9:00"
        t = "0" + t
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(f"{d} {t[:5]}", fmt)
        except ValueError:
            continue
    return None


def load_hourly(cfg, log=lambda m: None):
    schema = core_config.load_schema("dry_furnace")
    tables = core_sources.load_source(core_config.source_files(cfg, "dry_furnace"), schema, log=log)
    by_time: dict[datetime, dict] = {}
    bad_time = conflicts = 0
    equipment = set()
    for table in tables:
        idx = {z: table.index(z) for z in ZONES}
        i_date, i_time, i_eq = table.index("date"), table.index("time"), table.index("equipment")
        for _er, row in table.iter_rows():
            when = parse_dt(row[i_date], row[i_time])
            if when is None:
                bad_time += 1
                continue
            equipment.add(str(row[i_eq]).strip())
            rec = {z: number(row[idx[z]]) for z in ZONES}
            if when in by_time:
                if any(by_time[when][z] != rec[z] for z in ZONES):
                    conflicts += 1
                continue
            by_time[when] = rec

    times = sorted(by_time)
    ordered = [{"time": t.strftime("%Y-%m-%d %H:%M:%S"), **by_time[t]} for t in times]

    gaps = []
    for a, b in zip(times, times[1:]):
        step = (b - a).total_seconds() / 3600
        if step != 1:
            gaps.append([a.strftime("%Y-%m-%d %H:%M"), b.strftime("%Y-%m-%d %H:%M"), int(step - 1)])
    missing = {ZONE_LABEL[z]: sum(1 for r in ordered if r[z] is None) for z in ZONES}

    report = {
        "files": [t.file for t in tables],
        "equipment": sorted(equipment),
        "rows": len(ordered),
        "first": times[0].strftime("%Y-%m-%d %H:%M") if times else None,
        "last": times[-1].strftime("%Y-%m-%d %H:%M") if times else None,
        "gap_count": len(gaps),
        "gap_hours": sum(g[2] for g in gaps),
        "gaps": gaps[:50],
        "missing": missing,
        "conflicts": conflicts,
        "bad_time_rows": bad_time,
    }
    return ordered, report


def main():
    parser = argparse.ArgumentParser(description="건조로 온도 로그 → 시간별 테이블")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--project-dir")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    if args.config and Path(args.config).exists():
        cfg = core_config.load_config(args.config)
        if args.project_dir:
            cfg["project_dir"] = str(Path(args.project_dir).resolve())
    else:
        cfg = {"project_dir": str(Path(args.project_dir).resolve()),
               "sources": {"dry_furnace": "3b_건조_*.xlsx"}}

    ordered, report = load_hourly(cfg)
    data = {
        "hourly_headers": ["일시"] + [ZONE_LABEL[z] for z in ZONES],
        "hourly": [[r["time"]] + [r[z] for z in ZONES] for r in ordered],
        "zones": [ZONE_LABEL[z] for z in ZONES],
        "report": report,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["구조", "건조로 1대(B7 건조 건조로), 6개 존(TI-01~06), 1시간 간격. 로트번호 없음"],
            ["로트 연결", "로트+shape 의 건조 창 [생산종료(없으면 G3최초채취), +24h] 에서 존별 평균 6개 + 피크 + 전체평균"],
            ["운전", "연속(터널)식 → 여러 로트가 동일 시각의 로 온도를 공유. 검사행 곱 아님"],
            ["갭", f"로그 갭 {report['gap_count']}구간 {report['gap_hours']}시간. 창에 겹치는 로트는 있는 시간만 집계, 건조로_창시간수 에 기록"],
        ],
        "scope": {
            "rows": report["rows"],
            "range": [report["first"], report["last"]],
            "gap_count": report["gap_count"],
            "gap_hours": report["gap_hours"],
            "missing": report["missing"],
            "equipment": report["equipment"],
        },
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(data["scope"], ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(3)
