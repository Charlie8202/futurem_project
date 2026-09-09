"""기상청 ASOS 시간자료 CSV(사용자 직접 다운로드) → 병합 시간별 기상 테이블.

- 여러 CSV를 (지점, 일시) 기준으로 병합, 중복은 첫 값 유지(값 다르면 경고).
- config.weather_station 으로 지점 필터.
- 시간 연속성·결측 리포트.

사용:
  python -m analysis_pipeline.weather.load_weather --config analysis_pipeline/config.json \
      --output-json outputs/.../weather_hourly.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

FIELDS = ["temp", "humidity", "precip", "wind_speed", "wind_dir", "vapor_pressure", "dew_point"]
FIELD_LABELS = {
    "temp": "기온(°C)", "humidity": "습도(%)", "precip": "강수량(mm)",
    "wind_speed": "풍속(m/s)", "wind_dir": "풍향(16방위)",
    "vapor_pressure": "증기압(hPa)", "dew_point": "이슬점온도(°C)",
}


def _num(value):
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_time(value):
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def load_hourly(cfg: dict, log=print):
    schema = core_config.load_schema("weather")
    files = core_config.source_files(cfg, "weather")
    tables = core_sources.load_source(files, schema, log=log)
    station = str(cfg.get("weather_station") or "").strip()

    by_time: dict[datetime, dict] = {}
    conflicts = 0
    skipped_station = 0
    bad_time = 0
    for table in tables:
        has = {f: table.has_role(f) for f in FIELDS}
        i_station = table.index("station")
        i_time = table.index("time")
        for row in table.rows:
            if station and str(row[i_station]).strip() != station:
                skipped_station += 1
                continue
            when = _parse_time(row[i_time])
            if when is None:
                bad_time += 1
                continue
            record = {"time": when.strftime("%Y-%m-%d %H:%M:%S")}
            for f in FIELDS:
                record[f] = _num(row[table.index(f)]) if has[f] else None
            if when in by_time:
                if any(by_time[when].get(f) != record.get(f) for f in FIELDS):
                    conflicts += 1
                continue
            by_time[when] = record

    ordered = [by_time[t] for t in sorted(by_time)]
    times = sorted(by_time)

    # 연속성: 1시간 간격 아닌 구간
    gaps = []
    for a, b in zip(times, times[1:]):
        step = (b - a).total_seconds() / 3600
        if step != 1:
            gaps.append([a.strftime("%Y-%m-%d %H:%M"), b.strftime("%Y-%m-%d %H:%M"), step])

    missing = {f: sum(1 for r in ordered if r[f] is None) for f in FIELDS}

    report = {
        "files": [t.file for t in tables],
        "station": station,
        "rows": len(ordered),
        "first": times[0].strftime("%Y-%m-%d %H:%M") if times else None,
        "last": times[-1].strftime("%Y-%m-%d %H:%M") if times else None,
        "gap_count": len(gaps),
        "gaps": gaps[:50],
        "missing": missing,
        "conflicts": conflicts,
        "skipped_other_station": skipped_station,
        "bad_time_rows": bad_time,
    }
    return ordered, report


def main():
    parser = argparse.ArgumentParser(description="기상청 시간자료 병합")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    hourly, report = load_hourly(cfg, log=lambda m: print("경고:", m))

    out = {
        "hourly_headers": ["일시"] + [FIELD_LABELS[f] for f in FIELDS],
        "hourly": [[r["time"]] + [r[f] for f in FIELDS] for r in hourly],
        "fields": FIELDS,
        "report": report,
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(3)
