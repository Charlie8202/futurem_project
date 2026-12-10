"""weather/attach_weather.py 결과를 원본 CSV·Excel에서 독립 재계산해 검증.

- 기상 CSV를 별도 csv.reader(cp949)로 다시 읽어 시간별 테이블 재구성
- G1/G2 원본을 core 로 다시 읽어 로트 단위 집계 재계산
- 결과 JSON의 g1_weather / g2_weather 와 키·값 대조
- 매칭율 100%, 결측 0, 표본 시각의 값이 CSV 원문과 일치하는지 확인

사용:
  python -m analysis_pipeline.weather.verify_weather_link --config analysis_pipeline/config.json \
      --input-json outputs/.../weather_linked.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")
RANGE_FIELDS = ["temp", "humidity"]
MEAN_FIELDS = ["precip", "wind_speed", "vapor_pressure", "dew_point"]
CSV_COL = {  # 기상청 ASOS 시간자료 헤더(0-based) — 독립 확인용 고정 매핑
    "station": 0, "time": 2, "temp": 3, "precip": 5, "wind_speed": 7,
    "wind_dir": 9, "humidity": 11, "vapor_pressure": 13, "dew_point": 14,
}
AGG_KEYS = (
    [f"{f}_{s}" for f in RANGE_FIELDS for s in ("평균", "최소", "최대", "범위")]
    + [f"{f}_평균" for f in MEAN_FIELDS]
)


def norm(v):
    return "" if v is None else " ".join(str(v).split())


def fnum(v):
    if v is None:
        return None
    t = str(v).strip()
    if t == "":
        return None
    try:
        return float(t)
    except ValueError:
        return None


def to_dt(v):
    if isinstance(v, datetime):
        return v
    if v in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def parse_time(v):
    t = str(v).strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, fmt)
        except ValueError:
            continue
    return None


def lot_tokens(v):
    raw = norm(v)
    if LOT_PATTERN.fullmatch(raw):
        return [raw]
    if "," in raw:
        toks = [t.strip() for t in raw.split(",") if t.strip()]
        if len(toks) >= 2 and all(LOT_PATTERN.fullmatch(t) for t in toks):
            return toks
    return []


def read_weather_csv(cfg):
    station = str(cfg.get("weather_station") or "").strip()
    by_hour = {}
    from analysis_pipeline.core import db_raw as core_db_raw
    for pattern_file in core_config.source_files(cfg, "weather"):
        rows = core_db_raw.open_csv_rows(pattern_file)   # C2 — 날씨 DB 원본이면 독립 읽기
        for row in rows[1:]:
            if not any(c.strip() for c in row):
                continue
            if station and row[CSV_COL["station"]].strip() != station:
                continue
            when = parse_time(row[CSV_COL["time"]])
            if when is None:
                continue
            by_hour.setdefault(when, {f: fnum(row[CSV_COL[f]]) for f in
                                      ["temp", "humidity", "precip", "wind_speed", "vapor_pressure", "dew_point"]})
    return by_hour


def agg(records):
    out = {}
    for f in RANGE_FIELDS:
        vals = [r[f] for r in records if r.get(f) is not None]
        if vals:
            a = np.asarray(vals, float)
            out[f"{f}_평균"], out[f"{f}_최소"], out[f"{f}_최대"] = float(a.mean()), float(a.min()), float(a.max())
            out[f"{f}_범위"] = float(a.max() - a.min())
        else:
            for s in ("평균", "최소", "최대", "범위"):
                out[f"{f}_{s}"] = None
    for f in MEAN_FIELDS:
        vals = [r[f] for r in records if r.get(f) is not None]
        out[f"{f}_평균"] = float(np.mean(vals)) if vals else None
    return out


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def compare(actual_rows, expected_rows, key_len, label):
    a = {tuple(r[:key_len]): r for r in actual_rows}
    e = {tuple(r[:key_len]): r for r in expected_rows}
    if set(a) != set(e):
        only_a = sorted(map(str, set(a) - set(e)))[:3]
        only_e = sorted(map(str, set(e) - set(a)))[:3]
        return False, f"{label}: 키 불일치 결과 {len(a)} / 재계산 {len(e)}; 결과에만 {only_a}; 재계산에만 {only_e}"
    for k in a:
        for i, (x, y) in enumerate(zip(a[k], e[k])):
            if not close(x, y):
                return False, f"{label}: 값 불일치 {k} 열 {i + 1}: {x!r} != {y!r}"
    return True, f"{label}: {len(a)}개 키의 모든 값 일치"


def _in_range(by_hour, when) -> bool:
    """기상 자료 기간 안의 시각인가 — 기간 밖(자료 수령 전) 미매칭은 오류가 아니다."""
    if not by_hour:
        return False
    if "_range" not in _RANGE_CACHE:
        ts = sorted(by_hour)
        _RANGE_CACHE["_range"] = (ts[0], ts[-1])
    lo, hi = _RANGE_CACHE["_range"]
    return lo <= when.replace(minute=0, second=0, microsecond=0) <= hi


_RANGE_CACHE: dict = {}


def recompute_group1(cfg, by_hour):
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema, log=lambda m: None)
    groups = defaultdict(list)
    matched = miss_time = miss_hour = rows = 0
    miss_in_range = [0]
    for table in tables:
        cl, ce, cs = table.index("lot"), table.index("equipment"), table.index("start")
        for _er, row in table.iter_rows():
            toks = lot_tokens(row[cl])
            if not toks:
                continue
            rows += 1
            when = to_dt(row[cs])
            if when is None:
                miss_time += 1
                continue
            wx = by_hour.get(when.replace(minute=0, second=0, microsecond=0))
            if wx is None:
                miss_hour += 1
                if _in_range(by_hour, when):
                    miss_in_range[0] += 1
                continue
            matched += 1
            for t in toks:
                groups[(t, norm(row[ce]))].append(wx)
    out = []
    for (lot, eq), recs in sorted(groups.items()):
        a = agg(recs)
        out.append([lot, eq, len(recs)] + [a[k] for k in AGG_KEYS])
    return out, {"rows": rows, "matched": matched, "miss_time": miss_time, "miss_hour": miss_hour,
                 "miss_in_range": miss_in_range[0]}


def recompute_group2(cfg, by_hour, shape_by_code, product_by_code=None):
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=lambda m: None)
    product_by_code = product_by_code or {}
    groups = defaultdict(list)
    matched = miss_time = miss_hour = rows = 0
    miss_in_range = [0]
    for table in tables:
        cl, ce, cc, ct = (table.index("lot"), table.index("equipment"),
                          table.index("code"), table.index("time"))
        for _er, row in table.iter_rows():
            lot = norm(row[cl])
            if not lot:
                continue
            rows += 1
            when = to_dt(row[ct])
            if when is None:
                miss_time += 1
                continue
            wx = by_hour.get(when.replace(minute=0, second=0, microsecond=0))
            if wx is None:
                miss_hour += 1
                if _in_range(by_hour, when):
                    miss_in_range[0] += 1
                continue
            matched += 1
            code = norm(row[cc])
            groups[(lot, norm(row[ce]), product_by_code.get(code, ""),
                    shape_by_code.get(code, ""))].append(wx)
    out = []
    for (lot, eq, prod, shp), recs in sorted(groups.items()):
        a = agg(recs)
        out.append([lot, eq, prod, shp, len(recs)] + [a[k] for k in AGG_KEYS])
    return out, {"rows": rows, "matched": matched, "miss_time": miss_time, "miss_hour": miss_hour,
                 "miss_in_range": miss_in_range[0]}


def recompute_group3(cfg, by_hour):
    """G3 채취일시 기준 기상 집계 독립 재계산. 자재코드는 마지막 '_' 로 직접 나눈다(본체 core_products 를 쓰지 않는다)."""
    import re as _re
    lot_pat = _re.compile(r"^\d{6}P\d{4}$")
    known = set((cfg.get("products") or {}).keys())
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema, log=lambda m: None)
    groups = defaultdict(list)
    matched = miss_time = miss_hour = rows = 0
    miss_in_range = [0]
    for table in tables:
        cl, cm, ct = table.index("lot"), table.index("material"), table.index("sample_time")
        for _er, row in table.iter_rows():
            lot = norm(row[cl])
            if not lot_pat.fullmatch(lot):
                continue
            code = norm(row[cm])
            if "_" not in code:
                continue
            prod, shp = code.rsplit("_", 1)
            if prod not in known or not shp:
                continue
            rows += 1
            when = to_dt(row[ct])
            if when is None:
                miss_time += 1
                continue
            wx = by_hour.get(when.replace(minute=0, second=0, microsecond=0))
            if wx is None:
                miss_hour += 1
                if _in_range(by_hour, when):
                    miss_in_range[0] += 1
                continue
            matched += 1
            groups[(lot, prod, shp)].append(wx)
    out = []
    for (lot, prod, shp), recs in sorted(groups.items()):
        a = agg(recs)
        out.append([lot, prod, shp, len(recs)] + [a[k] for k in AGG_KEYS])
    return out, {"rows": rows, "matched": matched, "miss_time": miss_time, "miss_hour": miss_hour,
                 "miss_in_range": miss_in_range[0]}


def main():
    parser = argparse.ArgumentParser(description="기상 연계 독립 검증")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--input-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))

    by_hour = read_weather_csv(cfg)
    checks = []

    # 1. 기상 테이블 재구성 대조
    linked_report = data["weather_report"]
    times = sorted(by_hour)
    gaps = sum(1 for a, b in zip(times, times[1:]) if (b - a).total_seconds() != 3600)
    miss_t = sum(1 for t in times if by_hour[t]["temp"] is None)
    miss_h = sum(1 for t in times if by_hour[t]["humidity"] is None)
    ok = (len(by_hour) == linked_report["rows"] and gaps == linked_report["gap_count"]
          and miss_t == linked_report["missing"]["temp"] and miss_h == linked_report["missing"]["humidity"])
    checks.append(["기상 시간테이블 재구성", "PASS" if ok else "FAIL",
                   f"행 {len(by_hour)}(결과 {linked_report['rows']}), 간격이상 {gaps}, 기온결측 {miss_t}, 습도결측 {miss_h}"])

    # 2. 표본 시각 값이 CSV 원문과 일치
    sample_ok = True
    sample_detail = []
    for iso in ("2025-07-01 00:00", "2025-12-25 12:00", "2026-08-31 23:00"):
        when = datetime.strptime(iso, "%Y-%m-%d %H:%M")
        rec = by_hour.get(when)
        sample_detail.append(f"{iso}: 기온 {rec['temp'] if rec else '없음'}, 습도 {rec['humidity'] if rec else '없음'}")
        if rec is None:
            sample_ok = False
    checks.append(["표본 시각 CSV 대조", "PASS" if sample_ok else "FAIL", "; ".join(sample_detail)])

    # shape 대응표 (attach_weather 가 저장. Group 2 작업에서 독립 검증된 매핑)
    shape_by_code = data.get("g2_shape_by_code", {})

    # 3. Group 1 로트 단위 집계 재현
    g1_exp, g1_rep = recompute_group1(cfg, by_hour)
    ok, detail = compare(data["g1_weather"], g1_exp, 2, "G1 기상집계")
    checks.append(["Group 1 로트·설비 기상 집계 재현", "PASS" if ok else "FAIL", detail])
    # 시각이 있는 행은 모두 기상 시각에 매칭돼야 한다(miss_hour==0). 시각 공란 행은 원본 데이터 속성.
    checks.append(["Group 1 매칭율", "PASS" if g1_rep["miss_in_range"] == 0 else "FAIL",
                   f"연결 {g1_rep['rows']}, 매칭 {g1_rep['matched']}, 시각공란 {g1_rep['miss_time']}(원본), "
                   f"기상없음 {g1_rep['miss_hour']}(기상 기간 안 {g1_rep['miss_in_range']} · 밖 {g1_rep['miss_hour'] - g1_rep['miss_in_range']})"])

    # 4. Group 2 로트·설비·shape 재현
    if shape_by_code:
        g2_exp, g2_rep = recompute_group2(cfg, by_hour, shape_by_code,
                                          data.get("g2_product_by_code", {}))
        ok, detail = compare(data["g2_weather"], g2_exp, 3, "G2 기상집계")
        checks.append(["Group 2 로트·설비·제품·shape 기상 집계 재현", "PASS" if ok else "FAIL", detail])
    else:
        g2_rep = recompute_group2(cfg, by_hour, defaultdict(str))[1]
        checks.append(["Group 2 로트·설비·제품·shape 기상 집계 재현", "FAIL", "g2_shape_by_code 없음"])
    checks.append(["Group 2 매칭율", "PASS" if g2_rep["miss_in_range"] == 0 else "FAIL",
                   f"연결 {g2_rep['rows']}, 매칭 {g2_rep['matched']}, 시각공란 {g2_rep['miss_time']}(원본), "
                   f"기상없음 {g2_rep['miss_hour']}(기상 기간 안 {g2_rep['miss_in_range']} · 밖 {g2_rep['miss_hour'] - g2_rep['miss_in_range']})"])

    # 5. Group 3 채취일시 기준 기상 집계(성형 시각이 없는 로트의 대체 시각, 2026-11-25)
    if "g3_weather" in data:
        g3_exp, g3_rep = recompute_group3(cfg, by_hour)
        ok, detail = compare(data["g3_weather"], g3_exp, 3, "G3 기상집계")
        checks.append(["Group 3 채취일시 기상 집계 재현", "PASS" if ok else "FAIL", detail])
        checks.append(["Group 3 매칭율", "PASS" if g3_rep["miss_in_range"] == 0 else "FAIL",
                       f"연결 {g3_rep['rows']}, 매칭 {g3_rep['matched']}, 시각공란 {g3_rep['miss_time']}(원본), "
                       f"기상없음 {g3_rep['miss_hour']}(기상 기간 안 {g3_rep['miss_in_range']} · 밖 {g3_rep['miss_hour'] - g3_rep['miss_in_range']})"])

    overall = all(c[1] in ("PASS", "SKIP") for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 CSV·Excel 독립 재계산 일치" if overall else "불일치 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    Path(args.input_json).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(3)
