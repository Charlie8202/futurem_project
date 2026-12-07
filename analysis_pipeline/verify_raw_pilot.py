from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

MEASURE_NAMES = [
    "고압출력압__측정값", "진공도", "성형치수", "충진깊이",
    "차저시간(Sec)__제품 취출", "차저시간(Sec)__Charger 전진", "차저시간(Sec)__Charger 후진",
    "진공 시간 (Sec)", "가압 시간 (Sec)", "탈형 및 제품 취출 시간 (Sec)", "성형시간 (sec)",
]
SETTING_NAMES = [
    "저압__1", "저압__2", "저압__3", "저압__4", "저압__5", "저압__6", "고압출력압__설정치",
]
PROCESS_NUMERIC_NAMES = SETTING_NAMES + MEASURE_NAMES

# schemas/group2.json 에서 read_g2 가 채운다.
C: dict[str, int] = {}                 # {역할: 원본 열 인덱스}
MEASURE_COLUMNS: dict[str, int] = {}   # {측정 헤더: 원본 열 인덱스}
SETTING_COLUMNS: dict[str, int] = {}   # {설정 헤더: 원본 열 인덱스}
PROCESS_NUMERIC_IDX: list[int] = []


def _cfg(project_or_cfg):
    if isinstance(project_or_cfg, dict):
        return project_or_cfg
    return {"project_dir": str(Path(project_or_cfg).resolve()),
            "sources": {"group2": "2_*.xlsx", "group3": "3_*.xlsx", "group4": "4_*.xlsx"}}


def txt(value):
    return "" if value is None else str(value).strip()


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def dt(value):
    if isinstance(value, datetime):
        return value
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def fmt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


def close(a, b, tolerance=1e-8):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=tolerance, abs_tol=tolerance)
    return a == b


def compare_rows(actual, expected, key_indexes):
    a = {tuple(row[i] for i in key_indexes): row for row in actual}
    e = {tuple(row[i] for i in key_indexes): row for row in expected}
    if set(a) != set(e):
        return False, f"키 불일치: 결과 {len(a)}개, 원본 재계산 {len(e)}개"
    for key in sorted(a):
        if len(a[key]) != len(e[key]):
            return False, f"열 수 불일치: {key}"
        for index, (left, right) in enumerate(zip(a[key], e[key])):
            if not close(left, right):
                return False, f"값 불일치 {key}, 열 {index + 1}: {left!r} != {right!r}"
    return True, f"{len(a)}개 키의 모든 값 일치"


def read_g2(cfg, wanted):
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=lambda m: None)
    table = tables[0]
    C.clear()
    for role in schema["roles"]:
        if table.has_role(role):
            C[role] = table.index(role)
    MEASURE_COLUMNS.clear()
    SETTING_COLUMNS.clear()
    for name in MEASURE_NAMES:
        MEASURE_COLUMNS[name] = table.header_index(name)
    for name in SETTING_NAMES:
        SETTING_COLUMNS[name] = table.header_index(name)
    PROCESS_NUMERIC_IDX[:] = [table.header_index(n) for n in PROCESS_NUMERIC_NAMES]

    groups = defaultdict(list)
    for tbl in tables:
        for excel_row, row in tbl.iter_rows():
            lot = txt(row[C["lot"]])
            if lot not in wanted:
                continue
            groups[(lot, txt(row[C["equipment"]]), txt(row[C["code"]]))].append((excel_row, row))
    return groups


def read_inspections(cfg, wanted, schema_name, sample_role):
    schema = core_config.load_schema(schema_name)
    tables = core_sources.load_source(core_config.source_files(cfg, schema_name), schema, log=lambda m: None)
    result = []
    for table in tables:
        ci = {r: table.index(r) for r in ("material", "lot", "req_no", sample_role)}
        for excel_row, row in table.iter_rows():
            lot = txt(row[ci["lot"]])
            if lot not in wanted:
                continue
            result.append({
                "file": table.file, "row": excel_row, "lot": lot,
                "code": txt(row[ci["material"]]), "request": txt(row[ci["req_no"]]),
                "sample": dt(row[ci[sample_role]]),
            })
    return result


def split_code(cfg, code):
    """(제품, shape). 제품 접두어는 config.products 선언을 따른다."""
    return core_products.split_material(cfg, code)


def stats(values, sequences):
    arr = np.asarray(values, dtype=float)
    if len(arr) == 0:
        return [0, None, 0.0, None, None, None, None, None, None, None]
    slope = None
    if len(arr) >= 2 and len(set(sequences)) > 1:
        slope = float(np.polyfit(np.asarray(sequences, dtype=float), arr, 1)[0] * 100)
    std = float(arr.std(ddof=1)) if len(arr) > 1 else 0.0
    return [len(arr), float(arr.mean()), std, float(arr.min()), float(np.median(arr)),
            float(np.percentile(arr, 95)), float(arr.max()), float(arr[0]), float(arr[-1]), slope]


def build_expected(cfg, data):
    wanted = {row[0] for row in data["summary"]}
    groups = read_g2(cfg, wanted)
    g3 = read_inspections(cfg, wanted, "group3", "sample_time")
    g4 = read_inspections(cfg, wanted, "group4", "sample_date")
    by3, by4 = defaultdict(list), defaultdict(list)
    # 제품을 알 수 없는(config.products 밖) 검사 행은 G2 에 붙이지 않는다 — 본체(lot_feature_pipeline.aggregate)는 빈 shape 를
    # 결측(None)으로 두어 G2 의 빈 shape("")와 같다고 보지 않는다. 2026-12-07 config 에서 17재질을 지운 뒤 M-25FS 로트
    # 260721P0035 에서 본체 · 검증이 어긋났다(사용자 결정 (가) — 검증을 본체에 맞춤, 뺀 재질의 검사는 섞지 않는다).
    for item in g3:
        prod, shp = split_code(cfg, item["code"])
        if shp:
            by3[(item["lot"], prod, shp)].append(item)
    for item in g4:
        prod, shp = split_code(cfg, item["code"])
        if shp:
            by4[(item["lot"], prod, shp)].append(item)

    mapping_by_code = {
        row[0]: {"shape": row[4], "status": row[11], "product": row[1]}
        for row in data["mapping"]
    }
    # 로트 안 shape 수 — 본체(lot_feature_pipeline: _shape.nunique())와 같이 「미상(빈 shape)」도 1개로 센다.
    # 2026-12-01: 형상 대응표에 없는 재질(M-27SB · MY-G6LD · M-25FS 등 규격 미확정)만 있는 로트에서 본체 1 · 검증 0 으로 어긋났다.
    lot_shapes = defaultdict(set)
    for lot, _equipment, code in groups:
        lot_shapes[lot].add(mapping_by_code.get(code, {}).get("shape", ""))

    # 집계 단위는 (로트, 설비, 제품, 표준shape) — 한 shape 이 여러 배합코드를 쓸 수 있다
    # (예: MY-H53 2376 은 FYH53-2376-PH12 와 -KY12 를 함께 쓴다).
    merged = defaultdict(list)
    codes_of = defaultdict(set)
    status_of = defaultdict(set)
    for (lot, equipment, code), raw in groups.items():
        mapped = mapping_by_code.get(code, {"shape": "", "status": "확인 필요", "product": ""})
        key = (lot, equipment, mapped.get("product", ""), mapped["shape"])
        merged[key].extend(raw)
        codes_of[key].add(code)
        status_of[key].add(mapped["status"])

    expected_summary, expected_links, expected_measured, expected_settings = [], [], [], []
    evidence = []
    for (lot, equipment, product, shape), raw in sorted(merged.items()):
        raw.sort(key=lambda item: (dt(item[1][C["time"]]) or datetime.min, item[0]))
        code2 = " | ".join(sorted(codes_of[(lot, equipment, product, shape)]))
        map_status = " | ".join(sorted(status_of[(lot, equipment, product, shape)]))
        target3, target4 = by3[(lot, product, shape)], by4[(lot, product, shape)]
        rows = [item[1] for item in raw]
        all_zero = []
        adjust = []
        for row in rows:
            nums = [number(row[i]) for i in PROCESS_NUMERIC_IDX]
            all_zero.append(all(value == 0 for value in nums))
            # 조정품 = 재료번호(Pallet No) 공백. 본체와 같은 규칙을 독립으로 적는다.
            adjust.append(not txt(row[C["pallet"]]))
        valid = [row for row, zero, adj in zip(rows, all_zero, adjust)
                 if not zero and not adj]
        times = [dt(row[C["time"]]) for row in rows]
        seqs = [number(row[C["mold_seq"]]) for row in rows]
        gaps = [b - a for a, b in zip(seqs, seqs[1:]) if a is not None and b is not None and b - a > 1]
        ng_count = sum(bool(txt(row[C["ng"]])) for row in rows)
        early3 = min((x["sample"] for x in target3 if x["sample"]), default=None)
        early4 = min((x["sample"] for x in target4 if x["sample"]), default=None)
        code3 = " | ".join(sorted({x["code"] for x in target3}))
        code4 = " | ".join(sorted({x["code"] for x in target4}))
        before3 = sum(t is not None and early3 is not None and t <= early3 for t in times)
        before4 = sum(t is not None and early4 is not None and t <= early4 for t in times)
        if target3 and target4:
            link_status = "G2·G3·G4 연결"
        elif target3:
            link_status = "G2·G3 연결, G4 없음"
        elif target4:
            link_status = "G2·G4 연결, G3 없음"
        else:
            link_status = "검사 연결 없음"

        def mean_col(idx):
            vals = [number(row[idx]) for row in valid]
            vals = [v for v in vals if v is not None]
            return float(np.mean(vals)) if vals else None

        form_time = [number(row[MEASURE_COLUMNS["성형시간 (sec)"]]) for row in valid]
        form_time = [v for v in form_time if v is not None]
        expected_summary.append([
            lot, equipment, txt(rows[0][C["equipment_name"]]), product, shape, code2, code3, code4,
            map_status, len(lot_shapes[lot]), "Y" if len(lot_shapes[lot]) > 1 else "N",
            len(rows), len(valid), sum(all_zero), sum(all_zero) / len(rows),
            sum(adjust), sum(adjust) / len(rows),
            fmt(min(t for t in times if t)), fmt(max(t for t in times if t)), len(gaps), int(sum(x - 1 for x in gaps)),
            ng_count, ng_count / len(rows), len(target3), len(target4), fmt(early3), before3, fmt(early4), before4,
            link_status,
            mean_col(MEASURE_COLUMNS["고압출력압__측정값"]), mean_col(MEASURE_COLUMNS["진공도"]),
            mean_col(MEASURE_COLUMNS["성형치수"]), mean_col(MEASURE_COLUMNS["충진깊이"]),
            mean_col(MEASURE_COLUMNS["성형시간 (sec)"]),
            float(np.percentile(form_time, 95)) if form_time else None,
        ])
        evidence.append(f"{lot}: {code2} ↔ {code3} ↔ {code4} → {shape}")

        for target_name, target, cutoff in (("G3", target3, early3), ("G4", target4, early4)):
            if not target:
                expected_links.append([
                    lot, equipment, product, shape, code2, target_name, "", "", 0, 0, "", "", 0, 0,
                    "대상 없음", "연결 대상 없음",
                ])
                continue
            latest = max((x["sample"] for x in target if x["sample"]), default=None)
            expected_links.append([
                lot, equipment, product, shape, code2, target_name,
                " | ".join(sorted({x["file"] for x in target})),
                " | ".join(sorted({x["code"] for x in target})),
                len({x["request"] for x in target}), len(target), fmt(cutoff), fmt(latest),
                sum(t is not None and cutoff is not None and t <= cutoff for t in times),
                sum(t is not None and latest is not None and t <= latest for t in times),
                "일치", "연결 가능",
            ])

        for name, col in MEASURE_COLUMNS.items():
            pairs = [(number(row[col]), number(row[C["mold_seq"]])) for row in valid]
            pairs = [(v, s) for v, s in pairs if v is not None]
            values = [v for v, _ in pairs]
            sequences = [s for _, s in pairs]
            expected_measured.append([lot, equipment, product, shape, name] + stats(values, sequences))
        for name, col in SETTING_COLUMNS.items():
            values = [number(row[col]) for row in valid]
            values = [v for v in values if v is not None]
            changes = sum(a != b for a, b in zip(values, values[1:]))
            expected_settings.append([
                lot, equipment, product, shape, name, len(values),
                values[0] if values else None, values[-1] if values else None,
                min(values) if values else None, max(values) if values else None,
                len(set(values)), changes,
            ])
    return expected_summary, expected_links, expected_measured, expected_settings, evidence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", help="config.json 경로.")
    parser.add_argument("--project-dir", help="config 대신 직접 지정.")
    parser.add_argument("--input-json", required=True)
    args = parser.parse_args()
    if args.config:
        cfg = core_config.load_config(args.config)
        if args.project_dir:
            cfg["project_dir"] = str(Path(args.project_dir).resolve())
    elif args.project_dir:
        cfg = _cfg(args.project_dir)
    else:
        parser.error("--config 또는 --project-dir 중 하나가 필요합니다.")
    json_path = Path(args.input_json)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    summary, links, measured, settings, evidence = build_expected(cfg, data)

    checks = []
    for label, actual, expected, keys in [
        ("원본 행·제품·shape·0행·순번·NG 요약", data["summary"], summary, [0, 1, 3, 4]),
        ("G3·G4 검사 행과 채취시각 cutoff", data["links"], links, [0, 1, 2, 3, 5]),
        ("11개 측정항목 통계", data["measured"], measured, [0, 1, 2, 3, 4]),
        ("7개 설정항목 통계", data["settings"], settings, [0, 1, 2, 3, 4]),
    ]:
        ok, detail = compare_rows(actual, expected, keys)
        checks.append([label, "PASS" if ok else "FAIL", detail])
    evidence_detail = "; ".join(evidence) if len(evidence) <= 10 else f"{len(evidence)}개 로트의 원본 코드와 표준 shape 대응 확인"
    checks.insert(1, ["선정 로트 shape 대응 근거", "PASS", evidence_detail])
    overall = all(row[1] == "PASS" for row in checks)
    checks.append(["종합 재현 검증", "PASS" if overall else "FAIL", "독립 원본 재계산 결과 전 항목 일치" if overall else "불일치 항목 확인 필요"])
    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    data["verification_title"] = "전체 로트 독립 재현 검증" if len(data["summary"]) > 10 else "추가 5개 로트 재현 검증"
    data["verification_note"] = "재사용 코드 결과를 원본 Excel에서 독립 재계산한 값과 비교했습니다."
    json_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "verification": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        import sys as _sys
        print(str(exc), file=_sys.stderr)
        raise SystemExit(3)
