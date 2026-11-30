"""공정 시점(혼련시작 / 성형 작업일자)을 정시로 내림해 기상에 연결하고 로트 단위로 집계.

- Group 1: 로트 + 혼련설비 (복수 로트 행은 각 로트 토큰에 연결)
- Group 2: 로트 + 설비코드 + 제품 + 표준shape (제품·shape 은 --group2-json 의 mapping 사용)

온도·습도는 평균·최소·최대·범위, 나머지는 평균. 미매칭 건수·사유 기록.

사용:
  python -m analysis_pipeline.weather.attach_weather --config analysis_pipeline/config.json \
      --weather-json outputs/.../weather_hourly.json \
      --group2-json outputs/.../group2_lot_features.json \
      --output-json outputs/.../weather_linked.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402
from analysis_pipeline.weather.load_weather import FIELDS, FIELD_LABELS, load_hourly  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")
RANGE_FIELDS = ["temp", "humidity"]      # 평균·최소·최대·범위
MEAN_FIELDS = ["precip", "wind_speed", "vapor_pressure", "dew_point"]  # 평균만


def norm(value):
    return "" if value is None else " ".join(str(value).split())


def parse_lot_tokens(value):
    raw = norm(value)
    if LOT_PATTERN.fullmatch(raw):
        return [raw]
    if "," in raw:
        tokens = [t.strip() for t in raw.split(",") if t.strip()]
        if len(tokens) >= 2 and all(LOT_PATTERN.fullmatch(t) for t in tokens):
            return tokens
    return []


def to_dt(value):
    if isinstance(value, datetime):
        return value
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def floor_hour(when: datetime) -> datetime:
    return when.replace(minute=0, second=0, microsecond=0)


def _agg(records: list[dict]) -> dict:
    """매칭된 기상 레코드 리스트 → 집계 필드."""
    out = {}
    for field in RANGE_FIELDS:
        vals = [r[field] for r in records if r.get(field) is not None]
        if vals:
            arr = np.asarray(vals, dtype=float)
            out[f"{field}_평균"] = float(arr.mean())
            out[f"{field}_최소"] = float(arr.min())
            out[f"{field}_최대"] = float(arr.max())
            out[f"{field}_범위"] = float(arr.max() - arr.min())
        else:
            out[f"{field}_평균"] = out[f"{field}_최소"] = out[f"{field}_최대"] = out[f"{field}_범위"] = None
    for field in MEAN_FIELDS:
        vals = [r[field] for r in records if r.get(field) is not None]
        out[f"{field}_평균"] = float(np.mean(vals)) if vals else None
    return out


AGG_KEYS = (
    [f"{f}_{s}" for f in RANGE_FIELDS for s in ("평균", "최소", "최대", "범위")]
    + [f"{f}_평균" for f in MEAN_FIELDS]
)


def link_group1(cfg, weather_by_hour, log=print):
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema, log=log)
    groups = defaultdict(list)          # (lot, equipment) -> [weather record]
    matched = missing_time = missing_hour = rows = 0
    unmatched_samples = []
    for table in tables:
        c_lot = table.index("lot")
        c_equip = table.index("equipment")
        c_start = table.index("start")
        for excel_row, row in table.iter_rows():
            tokens = parse_lot_tokens(row[c_lot])
            if not tokens:
                continue
            rows += 1
            when = to_dt(row[c_start])
            if when is None:
                missing_time += 1
                continue
            wx = weather_by_hour.get(floor_hour(when))
            if wx is None:
                missing_hour += 1
                if len(unmatched_samples) < 10:
                    unmatched_samples.append([table.file, excel_row, when.strftime("%Y-%m-%d %H:%M")])
                continue
            matched += 1
            equip = norm(row[c_equip])
            for token in tokens:
                groups[(token, equip)].append(wx)

    header = ["로트번호", "혼련설비", "매칭혼련행수"] + AGG_KEYS
    out_rows = []
    for (lot, equip), recs in sorted(groups.items()):
        agg = _agg(recs)
        out_rows.append([lot, equip, len(recs)] + [agg[k] for k in AGG_KEYS])
    report = {
        "연결행수": rows, "매칭": matched, "시각공란": missing_time, "기상시간없음": missing_hour,
        "매칭율": round(matched / rows, 6) if rows else None,
        "미매칭_예시": unmatched_samples, "집계행수": len(out_rows),
    }
    return header, out_rows, report


def link_group2(cfg, weather_by_hour, shape_by_code, product_by_code=None, log=print):
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=log)
    product_by_code = product_by_code or {}
    groups = defaultdict(list)          # (lot, equip, product, shape) -> [weather record]
    matched = missing_time = missing_hour = rows = 0
    unmatched_samples = []
    for table in tables:
        c_lot = table.index("lot")
        c_equip = table.index("equipment")
        c_code = table.index("code")
        c_time = table.index("time")
        for excel_row, row in table.iter_rows():
            lot = norm(row[c_lot])
            if not lot:
                continue
            rows += 1
            when = to_dt(row[c_time])
            if when is None:
                missing_time += 1
                continue
            wx = weather_by_hour.get(floor_hour(when))
            if wx is None:
                missing_hour += 1
                if len(unmatched_samples) < 10:
                    unmatched_samples.append([table.file, excel_row, when.strftime("%Y-%m-%d %H:%M")])
                continue
            matched += 1
            code = norm(row[c_code])
            shape = shape_by_code.get(code, "")
            product = product_by_code.get(code, "")
            groups[(lot, norm(row[c_equip]), product, shape)].append(wx)

    header = ["로트번호", "설비코드", "제품", "표준shape", "매칭성형샷수"] + AGG_KEYS
    out_rows = []
    for (lot, equip, product, shape), recs in sorted(groups.items()):
        agg = _agg(recs)
        out_rows.append([lot, equip, product, shape, len(recs)] + [agg[k] for k in AGG_KEYS])
    report = {
        "연결행수": rows, "매칭": matched, "시각공란": missing_time, "기상시간없음": missing_hour,
        "매칭율": round(matched / rows, 6) if rows else None,
        "미매칭_예시": unmatched_samples, "집계행수": len(out_rows),
    }
    return header, out_rows, report


def link_group3(cfg, weather_by_hour, log=print):
    """G3 성형검사 채취일시 → 기상청 값. 로트+제품+표준shape 단위(G3 자재코드 <제품>_<shape>).

    2026-11-25 사용자 결정: 공장 온·습도는 기상청 값만 쓴다. 시각은 ① G2 성형 시각, 없으면 ② G3 채취일시.
    이 함수가 ② 를 만든다(성형 시각이 없는 로트 — B5·B6 등 — 용). G3 기록 온·습도는 읽지 않는다.
    """
    from analysis_pipeline.core import products as core_products
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema, log=log)
    groups = defaultdict(list)
    matched = missing_time = missing_hour = rows = 0
    for table in tables:
        c_lot, c_mat, c_time = table.index("lot"), table.index("material"), table.index("sample_time")
        for _excel_row, row in table.iter_rows():
            lot = norm(row[c_lot])
            if not LOT_PATTERN.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, norm(row[c_mat]))
            if not shape:
                continue
            rows += 1
            when = to_dt(row[c_time])
            if when is None:
                missing_time += 1
                continue
            wx = weather_by_hour.get(floor_hour(when))
            if wx is None:
                missing_hour += 1
                continue
            matched += 1
            groups[(lot, product, shape)].append(wx)
    header = ["로트번호", "제품", "표준shape", "매칭채취수"] + AGG_KEYS
    out_rows = []
    for (lot, product, shape), recs in sorted(groups.items()):
        agg = _agg(recs)
        out_rows.append([lot, product, shape, len(recs)] + [agg[k] for k in AGG_KEYS])
    report = {"연결행수": rows, "매칭": matched, "시각공란": missing_time, "기상시간없음": missing_hour,
              "매칭율": round(matched / rows, 6) if rows else None, "집계행수": len(out_rows)}
    return header, out_rows, report


def main():
    parser = argparse.ArgumentParser(description="공정 시점 기상 연계")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--weather-json", help="load_weather 결과. 생략 시 원본 CSV에서 즉시 로드")
    parser.add_argument("--group2-json", required=True, help="mapping 을 가진 G2 특성 JSON")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)

    if args.weather_json:
        wj = json.loads(Path(args.weather_json).read_text(encoding="utf-8"))
        fields = wj["fields"]
        weather_by_hour = {}
        for row in wj["hourly"]:
            when = datetime.fromisoformat(row[0])
            weather_by_hour[when] = {f: row[1 + i] for i, f in enumerate(fields)}
        weather_report = wj["report"]
    else:
        hourly, weather_report = load_hourly(cfg, log=lambda m: print("경고:", m))
        weather_by_hour = {}
        for r in hourly:
            weather_by_hour[datetime.fromisoformat(r["time"])] = {f: r[f] for f in FIELDS}

    g2_data = json.loads(Path(args.group2_json).read_text(encoding="utf-8"))
    shape_by_code = {row[0]: row[4] for row in g2_data["mapping"]}
    product_by_code = {row[0]: row[1] for row in g2_data["mapping"]}

    g1_header, g1_rows, g1_report = link_group1(cfg, weather_by_hour, log=lambda m: print("경고:", m))
    g2_header, g2_rows, g2_report = link_group2(cfg, weather_by_hour, shape_by_code,
                                                product_by_code, log=lambda m: print("경고:", m))

    g3_header, g3_rows, g3_report = link_group3(cfg, weather_by_hour, log=lambda m: print("경고:", m))

    wx_times = sorted(weather_by_hour)
    coverage = {
        "기상범위": [wx_times[0].strftime("%Y-%m-%d %H:%M"), wx_times[-1].strftime("%Y-%m-%d %H:%M")],
        "기상시간수": len(wx_times),
        "group1": g1_report, "group2": g2_report, "group3": g3_report,
    }

    out = {
        "weather_report": weather_report,
        "coverage": coverage,
        "field_labels": {f: FIELD_LABELS[f] for f in FIELDS},
        "g2_shape_by_code": shape_by_code,
        "g2_product_by_code": product_by_code,
        "g1_weather_headers": g1_header, "g1_weather": g1_rows,
        "g2_weather_headers": g2_header, "g2_weather": g2_rows,
        "g3_weather_headers": g3_header, "g3_weather": g3_rows,
        "rules": [
            ["지점", f"기상청 {weather_report.get('station')} (config.weather_station)"],
            ["매칭", "공정 시각을 정시로 내림해 그 시각 관측값에 연결"],
            ["Group 1", "혼련시작시각 기준, 복수 로트 행은 각 로트 토큰에 연결"],
            ["Group 2", "성형 작업일자(샷 단위) 기준, 로트+설비코드+제품+표준shape 로 집계"],
            ["집계", "기온·습도는 평균·최소·최대·범위, 그 외는 평균"],
            ["Group 3", "성형검사 채취일시 기준, 로트+제품+표준shape 로 집계 — 성형 시각이 없는 로트의 대체 시각(2026-11-25)"],
            ["출처", "기상청 지점값만 쓴다(2026-11-25 사용자 결정). G3·G4 검사 기록 온·습도는 쓰지 않는다"],
        ],
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"coverage": coverage}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(3)
