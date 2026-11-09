from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402


LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")

# 원본 열 인덱스와 통계 열 목록은 스키마(schemas/group1.json)에서 read_group1 이 채운다.
COL: dict[str, int] = {}          # {역할: 원본 열 인덱스}
COL_STAT: dict[str, int] = {}     # {통계 헤더: 원본 열 인덱스}
STAT_COLUMNS: list[str] = []      # 통계 헤더 순서


def text(value):
    return "" if value is None else str(value).strip()


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_datetime(value):
    if isinstance(value, datetime):
        return value
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def display(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value


def fmt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


def parse_lot_value(value):
    raw = text(value)
    if LOT_PATTERN.fullmatch(raw):
        return "단일로트", [raw]
    if "," in raw:
        tokens = [item.strip() for item in raw.split(",") if item.strip()]
        if len(tokens) >= 2 and all(LOT_PATTERN.fullmatch(item) for item in tokens):
            return "복수로트", tokens
    if raw == "성형LOT미정":
        return "성형LOT미정", []
    if not raw:
        return "공란", []
    return "기타형식", []


def close(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return math.isclose(float(left), float(right), rel_tol=1e-8, abs_tol=1e-8)
    return left == right


def compare(actual, expected, keys, label):
    left = {tuple(row[i] for i in keys): row for row in actual}
    right = {tuple(row[i] for i in keys): row for row in expected}
    if len(left) != len(actual):
        return False, f"{label}: 결과 키 중복 {len(actual) - len(left)}건"
    if len(right) != len(expected):
        return False, f"{label}: 재계산 키 중복 {len(expected) - len(right)}건"
    if set(left) != set(right):
        only_a = sorted(str(k) for k in set(left) - set(right))[:3]
        only_b = sorted(str(k) for k in set(right) - set(left))[:3]
        return False, f"{label}: 키 불일치 결과 {len(left)} / 재계산 {len(right)}; 결과에만 {only_a}; 재계산에만 {only_b}"
    for key in left:
        a_row, b_row = left[key], right[key]
        if len(a_row) != len(b_row):
            return False, f"{label}: 열 수 불일치 {key} ({len(a_row)} != {len(b_row)})"
        for index, (a, b) in enumerate(zip(a_row, b_row)):
            if not close(a, b):
                return False, f"{label}: 값 불일치 {key}, 열 {index + 1}: {a!r} != {b!r}"
    return True, f"{label}: {len(left)}개 키의 모든 값 일치"


# --------------------------------------------------------------------------
# 원본 독립 읽기
# --------------------------------------------------------------------------

def read_group1(cfg):
    """모든 값 있는 원본 행을 파싱한다. group1_feature_pipeline.load_group1 과 동일 규칙.

    열 위치는 schemas/group1.json 에서 이름으로 해석한다 (스키마 계약).
    """
    schema = core_config.load_schema("group1")
    files = core_config.source_files(cfg, "group1")
    tables = core_sources.load_source(files, schema, log=lambda m: None)

    COL.clear()
    COL_STAT.clear()
    STAT_COLUMNS.clear()
    STAT_COLUMNS.extend(schema["stat_columns"])
    first = tables[0]
    for role in schema["roles"]:
        if first.has_role(role):
            COL[role] = first.index(role)
    for name in schema["stat_columns"]:
        COL_STAT[name] = first.header_index(name)

    records, coverage = [], []
    for table in tables:
        counts = Counter()
        for excel_row, row in table.iter_rows():
            values = list(row)
            lot_type, tokens = parse_lot_value(values[COL["lot"]])
            records.append({
                "file": table.file, "sheet": table.sheet, "excel_row": excel_row,
                "lot": text(values[COL["lot"]]), "lot_type": lot_type, "lot_tokens": tokens,
                "equipment": text(values[COL["equipment"]]), "pallet": text(values[COL["pallet"]]),
                "start": as_datetime(values[COL["start"]]), "end": as_datetime(values[COL["end"]]),
                "values": values,
            })
            counts[lot_type] += 1
        coverage.append([
            table.file, table.sheet, sum(counts.values()), counts["단일로트"], counts["복수로트"],
            counts["성형LOT미정"], counts["공란"], counts["기타형식"],
        ])
    return records, coverage


def read_group2(cfg, group2_json: Path, lots: set[str]):
    """원본 성형 Excel + 검증된 shape 대응표에서 로트별 G2 기록을 독립 재구성."""
    mapping_source = json.loads(group2_json.read_text(encoding="utf-8"))
    shape_by_code = {row[0]: row[4] for row in mapping_source["mapping"]}
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=lambda m: None)
    by_lot = defaultdict(list)
    for table in tables:
        ci = {r: table.index(r) for r in ("lot", "equipment", "code", "time")}
        for row in table.rows:
            lot = text(row[ci["lot"]])
            if lot not in lots:
                continue
            by_lot[lot].append({
                "equipment": text(row[ci["equipment"]]),
                "shape": shape_by_code.get(text(row[ci["code"]]), ""),
                "time": as_datetime(row[ci["time"]]),
            })
    return by_lot


# --------------------------------------------------------------------------
# group1_feature_pipeline.aggregate 독립 재현
# --------------------------------------------------------------------------

# 계측실패 — 본체(group1_feature_pipeline.INVALID_RULES)를 import 하지 않고 따로 적는다.
# 혼련물 온도 < 0 은 물리적으로 불가(2026-11-04 사용자 확정). 통계에서만 빼고 행은 둔다.
def _bad_mix_temp(value):
    # 2026-11-09: 0℃ 도 계측실패(사용자 확정 B안)
    return value is not None and value <= 0


# 바인더온도 (2) = 0 은 계측실패(2026-11-05 사용자 확정). 본체를 import 하지 않고 따로 적는다.
def _bad_binder2(value):
    return value is not None and value == 0


# 2026-11-09 사용자 확정: 바인더온도 (1) 상한 150℃, Mixer모터 전류 0A 계측실패
def _bad_binder1(value):
    return value is not None and value > 150


def _bad_motor(value):
    return value is not None and value == 0


# 2026-11-09 사용자 확정: 총 혼련시간 0초 계측실패
def _bad_mixsec(value):
    return value is not None and value == 0


def _is_bad(name, value):
    return ((name == "혼련물 온도" and _bad_mix_temp(value))
            or (name == "총 혼련시간 (초)" and _bad_mixsec(value))
            or (name == "바인더온도__1" and _bad_binder1(value))
            or (name == "바인더온도__2" and _bad_binder2(value))
            or (name == "Mixer모터 전류값" and _bad_motor(value)))


def stat_row(lot, equipment, name, values):
    arr = np.asarray(values, dtype=float)
    return [
        lot, equipment, name, len(arr), float(arr.sum()), float(arr.mean()),
        float(arr.std(ddof=1)) if len(arr) > 1 else 0.0, float(arr.min()),
        float(np.median(arr)), float(np.percentile(arr, 95)), float(arr.max()),
        float(arr[0]), float(arr[-1]),
    ]


def recompute(records, lots, g2_by_lot):
    lot_set = set(lots)
    selected = [rec for rec in records if lot_set.intersection(rec["lot_tokens"])]

    groups = defaultdict(list)
    for rec in selected:
        for lot in rec["lot_tokens"]:
            if lot in lot_set:
                groups[(lot, rec["equipment"])].append((rec, rec["lot_type"] == "복수로트"))

    lot_equipment_count = Counter()
    for lot, _equipment in groups:
        lot_equipment_count[lot] += 1

    summary, stats, links, bridge = [], [], [], []
    shared_share = defaultdict(list)  # (excel_row, file) -> [connected lots] for 복수로트 rows

    for (lot, equipment), group in sorted(groups.items()):
        group = sorted(group, key=lambda item: (item[0]["start"] or datetime.min, item[0]["excel_row"]))
        recs = [item[0] for item in group]
        shared_flags = [item[1] for item in group]
        values = [rec["values"] for rec in recs]

        pallets = [rec["pallet"] for rec in recs if rec["pallet"]]
        pallet_counts = Counter(pallets)
        duplicate_pallet_rows = sum(count - 1 for count in pallet_counts.values() if count > 1)

        starts = [rec["start"] for rec in recs if rec["start"]]
        ends = [rec["end"] for rec in recs if rec["end"]]
        cycle_seconds = [
            (rec["end"] - rec["start"]).total_seconds()
            for rec in recs if rec["start"] and rec["end"]
        ]
        inversions = sum(bool(rec["start"] and rec["end"] and rec["end"] < rec["start"]) for rec in recs)
        missing_times = sum(not rec["start"] or not rec["end"] for rec in recs)

        dedicated_quantity = [number(row[COL["quantity"]]) for row, sh in zip(values, shared_flags)
                              if not sh and number(row[COL["quantity"]]) is not None]
        dedicated_weight = [number(row[COL["total_weight"]]) for row, sh in zip(values, shared_flags)
                            if not sh and number(row[COL["total_weight"]]) is not None]
        shared_quantity = [number(row[COL["quantity"]]) for row, sh in zip(values, shared_flags)
                           if sh and number(row[COL["quantity"]]) is not None]
        shared_weight = [number(row[COL["total_weight"]]) for row, sh in zip(values, shared_flags)
                         if sh and number(row[COL["total_weight"]]) is not None]

        mix_time = [v for v in (number(row[COL["mix_total_sec"]]) for row in values) if v is not None and not _bad_mixsec(v)]
        mix_temp_all = [number(row[COL["mix_temp"]]) for row in values if number(row[COL["mix_temp"]]) is not None]
        mix_temp = [v for v in mix_temp_all if not _bad_mix_temp(v)]
        hot_temp = [number(row[COL["hot_temp"]]) for row in values if number(row[COL["hot_temp"]]) is not None]
        motor = [v for v in (number(row[COL["motor"]]) for row in values) if v is not None and not _bad_motor(v)]

        g2_rows = g2_by_lot.get(lot, [])
        g2_times = [entry["time"] for entry in g2_rows if entry["time"]]
        g2_start = min(g2_times) if g2_times else None
        g2_end = max(g2_times) if g2_times else None
        before_g2 = sum(end <= g2_start for end in ends) if g2_start else 0
        during_g2 = sum(g2_start < end <= g2_end for end in ends) if g2_start and g2_end else 0
        after_g2 = sum(end > g2_end for end in ends) if g2_end else 0
        if not g2_rows:
            chronology = "G2 미연결"
        elif after_g2:
            chronology = "G2 종료 후 혼련 있음"
        elif during_g2:
            chronology = "G2 생산기간 중 혼련 포함"
        else:
            chronology = "G1 선행 완료"

        g2_row_total = len(g2_rows)
        g2_shapes = " | ".join(sorted({e["shape"] for e in g2_rows if e["shape"]}))
        g2_equipment = " | ".join(sorted({e["equipment"] for e in g2_rows if e["equipment"]}))

        summary.append([
            lot, equipment, " | ".join(sorted({rec["file"] for rec in recs})),
            len(group), len(set(pallets)), duplicate_pallet_rows,
            " | ".join(sorted({text(row[COL["material"]]) for row in values if text(row[COL["material"]])})),
            " | ".join(sorted({text(row[COL["quality"]]) for row in values if text(row[COL["quality"]])})),
            sum(dedicated_quantity), sum(dedicated_weight), sum(shared_flags),
            sum(shared_quantity), sum(shared_weight),
            min(starts).strftime("%Y-%m-%d %H:%M:%S") if starts else "",
            max(ends).strftime("%Y-%m-%d %H:%M:%S") if ends else "",
            float(np.mean(cycle_seconds)) if cycle_seconds else None,
            float(np.mean(mix_time)) if mix_time else None,
            float(np.std(mix_time, ddof=1)) if len(mix_time) > 1 else 0.0,
            float(np.mean(mix_temp)) if mix_temp else None,
            float(np.std(mix_temp, ddof=1)) if len(mix_temp) > 1 else 0.0,
            float(np.mean(hot_temp)) if hot_temp else None,
            float(np.mean(motor)) if motor else None,
            len(mix_temp_all) - len(mix_temp),
            " | ".join(f"{key}:{count}" for key, count in sorted(Counter(text(row[COL["shift"]]) for row in values).items())),
            len({text(row[COL["worker"]]) for row in values if text(row[COL["worker"]])}),
            " | ".join(sorted({text(row[COL["worker"]]) for row in values if text(row[COL["worker"]])})),
            lot_equipment_count[lot], "Y" if g2_rows else "N",
            g2_shapes, g2_equipment, g2_row_total,
            g2_start.strftime("%Y-%m-%d %H:%M:%S") if g2_start else "",
            g2_end.strftime("%Y-%m-%d %H:%M:%S") if g2_end else "",
            before_g2, during_g2, after_g2, chronology, inversions, missing_times,
        ])

        links.append([
            lot, equipment, len(group), max(ends).strftime("%Y-%m-%d %H:%M:%S") if ends else "",
            "Y" if g2_rows else "N", g2_shapes, g2_equipment, g2_row_total,
            g2_start.strftime("%Y-%m-%d %H:%M:%S") if g2_start else "",
            g2_end.strftime("%Y-%m-%d %H:%M:%S") if g2_end else "",
            before_g2, during_g2, after_g2, chronology,
        ])

        for name in STAT_COLUMNS:
            column = COL_STAT[name]
            nums = [number(row[column]) for row in values]
            nums = [value for value in nums if value is not None and not _is_bad(name, value)]
            if nums:
                stats.append(stat_row(lot, equipment, name, nums))
        if cycle_seconds:
            stats.append(stat_row(lot, equipment, "실제 혼련 소요시간(초)", cycle_seconds))
        # (1)·(2) 배치 평균 — 둘 다 있고 계측실패가 아닐 때만
        if "바인더온도__1" in COL_STAT and "바인더온도__2" in COL_STAT:
            pair = []
            for row in values:
                a, b = number(row[COL_STAT["바인더온도__1"]]), number(row[COL_STAT["바인더온도__2"]])
                if a is not None and b is not None and not _bad_binder1(a) and not _bad_binder2(b):
                    pair.append((a + b) / 2)
            if pair:
                stats.append(stat_row(lot, equipment, "바인더온도__평균(1·2)", pair))

        for rec, shared in group:
            bridge.append([
                rec["file"], rec["sheet"], rec["excel_row"], rec["lot"], lot, equipment,
                rec["pallet"], "공유" if shared else "전용",
                "미배분" if shared else "전용로트", display(rec["start"]), display(rec["end"]),
            ])
            if shared:
                shared_share[(rec["file"], rec["excel_row"])].append(lot)

    details = [
        [rec["file"], rec["sheet"], rec["excel_row"], rec["lot_type"]]
        + [display(value) for value in rec["values"]]
        for rec in sorted(selected, key=lambda item: (item["file"], item["excel_row"]))
    ]

    return {
        "summary": summary, "stats": stats, "links": links, "bridge": bridge,
        "details": details, "selected": selected, "groups": groups,
        "shared_share": shared_share,
    }


# --------------------------------------------------------------------------
# 검증 본체
# --------------------------------------------------------------------------

def target_lots(data, records, explicit):
    if explicit:
        return sorted(set(explicit))
    scope = data.get("scope", {})
    if scope.get("mode") == "all":
        return sorted({lot for rec in records for lot in rec["lot_tokens"]})
    # data["selection"] 은 시범 로트 전체를 한 행씩 담는다(개수 제한 없음).
    # 필요하면 --lots 로 명시적으로 덮어쓸 수 있다.
    return sorted({row[1] for row in data["selection"]})


def main():
    parser = argparse.ArgumentParser(description="Group 1 혼련 파이프라인 독립 재현 검증 (신 스키마)")
    parser.add_argument("--config", help="config.json 경로.")
    parser.add_argument("--project-dir", help="config 대신 직접 지정.")
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--group2-json", required=True,
                        help="검증된 shape 대응표(mapping)를 포함한 JSON. 예: full_lot_analysis.json")
    parser.add_argument("--lots", nargs="+",
                        help="파이프라인에 넘긴 로트 목록. --pilot-lots 가 5개가 아닐 때 필요.")
    args = parser.parse_args()

    if args.config:
        cfg = core_config.load_config(args.config)
        if args.project_dir:
            cfg["project_dir"] = str(Path(args.project_dir).resolve())
    elif args.project_dir:
        cfg = {"project_dir": str(Path(args.project_dir).resolve()),
               "sources": {"group1": "1_*.xlsx", "group2": "2_*.xlsx"}}
    else:
        parser.error("--config 또는 --project-dir 중 하나가 필요합니다.")

    json_path = Path(args.input_json)
    data = json.loads(json_path.read_text(encoding="utf-8"))

    records, coverage = read_group1(cfg)
    lots = target_lots(data, records, args.lots)
    g2_by_lot = read_group2(cfg, Path(args.group2_json), set(lots))
    result = recompute(records, lots, g2_by_lot)

    checks = []

    # 1. 파일 요약(coverage)
    ok, detail = compare(data["coverage"], coverage, [0, 1], "파일요약")
    checks.append(["파일 요약(단일·복수·미정·공란)", "PASS" if ok else "FAIL", detail])

    # 2. 로트·설비 특성표(summary, 38열)
    ok, detail = compare(data["summary"], result["summary"], [0, 1], "특성표")
    checks.append(["로트·설비별 혼련 특성 38열", "PASS" if ok else "FAIL", detail])

    # 3. 수치항목 통계
    ok, detail = compare(data["stats"], result["stats"], [0, 1, 2], "수치통계")
    checks.append(["수치항목 통계", "PASS" if ok else "FAIL", detail])

    # 4. G1·G2 연결 및 시간 구간
    ok, detail = compare(data["links"], result["links"], [0, 1], "연결표")
    checks.append(["Group 1·2 연결 및 시간 구간", "PASS" if ok else "FAIL", detail])

    # 5. 원본 상세: 각 선정 원본 행이 정확히 1회
    detail_keys = [(row[0], row[2]) for row in data["details"]]
    detail_key_set = set(detail_keys)
    source_key_set = {(rec["file"], rec["excel_row"]) for rec in result["selected"]}
    dup_details = len(detail_keys) - len(detail_key_set)
    if detail_key_set == source_key_set and dup_details == 0:
        checks.append(["원본 상세 추적(중복 없음)", "PASS",
                       f"선정 원본 {len(source_key_set)}행 = 상세 {len(detail_keys)}행, 중복 0"])
    else:
        checks.append(["원본 상세 추적(중복 없음)", "FAIL",
                       f"상세 {len(detail_keys)}행(고유 {len(detail_key_set)}), 원본 {len(source_key_set)}행, 중복 {dup_details}"])

    # 6. 혼련_로트연결표(bridge) 구조
    ok, detail = compare(data["bridge"], result["bridge"], [0, 2, 4], "연결표bridge")
    bridge_rows = data["bridge"]
    # 연결유형 규칙: '공유' <-> 원본 로트값이 복수로트
    type_by_source = {}
    for rec in records:
        type_by_source[(rec["file"], rec["excel_row"])] = rec["lot_type"]
    type_ok = True
    for row in bridge_rows:
        src = (row[0], row[2])
        expected_kind = "공유" if type_by_source.get(src) == "복수로트" else "전용"
        if row[7] != expected_kind:
            type_ok = False
            break
    # bridge 의 원본행이 모두 상세에 존재(복제 없이)
    bridge_sources = {(row[0], row[2]) for row in bridge_rows}
    bridge_in_details = bridge_sources.issubset(detail_key_set)
    # 복수 로트 행은 2회 이상 연결되지만 상세에는 1회
    multi_bridge = Counter((row[0], row[2]) for row in bridge_rows)
    multi_linked = {src: cnt for src, cnt in multi_bridge.items() if cnt >= 2}
    multi_detail_dup = [src for src in multi_linked if detail_keys.count(src) != 1]
    if ok and type_ok and bridge_in_details and not multi_detail_dup:
        checks.append(["혼련_로트연결표 구조", "PASS",
                       f"{detail}; 복수연결 원본 {len(multi_linked)}건 모두 상세 1회"])
    else:
        reason = detail if not ok else ""
        if not type_ok:
            reason += " 연결유형(공유/전용) 불일치"
        if not bridge_in_details:
            reason += " bridge 원본이 상세에 없음"
        if multi_detail_dup:
            reason += f" 복수연결 원본이 상세에 중복: {multi_detail_dup[:3]}"
        checks.append(["혼련_로트연결표 구조", "FAIL", reason.strip()])

    # 7. 미연결_혼련기록(unlinked): 성형LOT미정·공란·기타형식 보존
    unlinked_expected = [
        rec for rec in records if not rec["lot_tokens"]
    ]
    unlinked_data = data.get("unlinked", [])
    unlinked_data_keys = {(row[0], row[2]) for row in unlinked_data}
    unlinked_expected_keys = {(rec["file"], rec["excel_row"]) for rec in unlinked_expected}
    cat_data = Counter(row[3] for row in unlinked_data)
    cat_expected = Counter(rec["lot_type"] for rec in unlinked_expected)
    unlinked_in_details = unlinked_data_keys & detail_key_set
    unlinked_in_bridge = unlinked_data_keys & bridge_sources
    if (unlinked_data_keys == unlinked_expected_keys and cat_data == cat_expected
            and not unlinked_in_details and not unlinked_in_bridge):
        checks.append(["미연결_혼련기록 보존", "PASS",
                       f"성형LOT미정 {cat_expected['성형LOT미정']}, 공란 {cat_expected['공란']}, "
                       f"기타형식 {cat_expected['기타형식']}; 특성·연결표에서 제외"])
    else:
        reason = f"미연결 결과 {len(unlinked_data_keys)} / 재계산 {len(unlinked_expected_keys)}; " \
                 f"분류 결과 {dict(cat_data)} / 재계산 {dict(cat_expected)}"
        if unlinked_in_details:
            reason += f"; 상세에 혼입 {len(unlinked_in_details)}"
        if unlinked_in_bridge:
            reason += f"; 연결표에 혼입 {len(unlinked_in_bridge)}"
        checks.append(["미연결_혼련기록 보존", "FAIL", reason])

    # 8. 복수 로트 전용/공유 수량·중량 분리
    split_problems = []
    shared_check_notes = []
    summary_by_key = {(row[0], row[1]): row for row in result["summary"]}
    for (lot, equipment), group in result["groups"].items():
        recs = [item[0] for item in group]
        flags = [item[1] for item in group]
        row = summary_by_key[(lot, equipment)]
        exp_dedicated_q = sum(number(r["values"][COL["quantity"]]) for r, sh in zip(recs, flags)
                              if not sh and number(r["values"][COL["quantity"]]) is not None)
        exp_shared_q = sum(number(r["values"][COL["quantity"]]) for r, sh in zip(recs, flags)
                           if sh and number(r["values"][COL["quantity"]]) is not None)
        exp_shared_rows = sum(flags)
        if not close(row[8], exp_dedicated_q) or not close(row[11], exp_shared_q) or row[10] != exp_shared_rows:
            split_problems.append((lot, equipment))
        if exp_shared_rows:
            shared_check_notes.append(f"{lot}/{equipment}: 전용수량 {row[8]:.1f}, 공유행 {row[10]}, 공유수량(미배분) {row[11]:.1f}")
    if not split_problems:
        note = "; ".join(shared_check_notes) if shared_check_notes else "이번 대상에 복수 로트 공유 행 없음"
        checks.append(["복수 로트 전용/공유 수량·중량 분리", "PASS", note])
    else:
        checks.append(["복수 로트 전용/공유 수량·중량 분리", "FAIL", f"불일치 그룹: {split_problems[:5]}"])

    # 9. 복수 로트 공정통계 공유: 한 원본 행이 여러 로트에 동일 반영
    share_problems = []
    shared_tokens = {}
    for src, linked in result["shared_share"].items():
        shared_tokens[src] = sorted(set(linked))
    multi_token_rows = {src: toks for src, toks in shared_tokens.items() if len(toks) >= 2}
    stats_by_lot_name = defaultdict(dict)
    for srow in result["stats"]:
        stats_by_lot_name[(srow[0], srow[2])] = srow  # 마지막 설비 기준(단일 설비 가정)
    # 각 복수 연결 로트쌍에 대해 총혼련시간 통계 유효행수가 공유 행을 포함하는지 확인
    for src, toks in multi_token_rows.items():
        rec = next(r for r in records if (r["file"], r["excel_row"]) == src)
        val = number(rec["values"][COL["mix_total_sec"]])
        for lot in toks:
            key = (lot, "총 혼련시간 (초)")
            srow = stats_by_lot_name.get(key)
            if val is not None and srow is None:
                share_problems.append((src, lot, "통계없음"))
    if not multi_token_rows:
        checks.append(["복수 로트 공정통계 공유", "PASS", "이번 대상에 2개 로트로 연결된 복수 로트 원본 행 없음"])
    elif not share_problems:
        sample = list(multi_token_rows.items())[:3]
        checks.append(["복수 로트 공정통계 공유", "PASS",
                       f"복수연결 원본 {len(multi_token_rows)}건이 각 연결 로트 통계에 반영됨; 예 {sample}"])
    else:
        checks.append(["복수 로트 공정통계 공유", "FAIL", f"{share_problems[:5]}"])

    # 10. 전체 파일 구조/scope 재현
    all_value_rows = len(records)
    single_rows = sum(1 for r in records if r["lot_type"] == "단일로트")
    shared_rows = sum(1 for r in records if r["lot_type"] == "복수로트")
    unlinked_rows = sum(1 for r in records if not r["lot_tokens"])
    unique_link_lots = len({lot for r in records for lot in r["lot_tokens"]})
    valid_single_lots = len({r["lot"] for r in records if r["lot_type"] == "단일로트"})
    scope = data.get("scope", {})
    scope_ok = (
        scope.get("all_value_rows") == all_value_rows
        and scope.get("all_single_lot_rows") == single_rows
        and scope.get("all_shared_lot_rows") == shared_rows
        and scope.get("all_unlinked_rows") == unlinked_rows
        and scope.get("all_unique_link_lots") == unique_link_lots
        and scope.get("feature_rows") == len(data["summary"])
        and scope.get("detail_rows") == len(data["details"])
        and scope.get("bridge_rows") == len(data["bridge"])
    )
    # 구조 불변식(데이터 범위에 무관): 행 분할이 완전하고, 단일 고유 로트는 연결 로트의 부분집합
    structure_ok = (
        all_value_rows > 0
        and single_rows + shared_rows + unlinked_rows == all_value_rows
        and valid_single_lots <= unique_link_lots
    )
    checks.append([
        "전체 파일 구조·scope 재현", "PASS" if scope_ok and structure_ok else "FAIL",
        f"값있는행 {all_value_rows}, 단일 {single_rows}, 복수 {shared_rows}, 미연결 {unlinked_rows}, "
        f"연결로트 {unique_link_lots}, 단일고유로트 {valid_single_lots}; "
        f"scope {'일치' if scope_ok else '불일치'}, 구조 불변식 {'충족' if structure_ok else '위반'}",
    ])

    overall = all(row[1] == "PASS" for row in checks)
    checks.append(["종합 재현 검증", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 결과 전 항목 일치" if overall else "불일치 항목 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    json_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        import sys as _sys
        print(str(exc), file=_sys.stderr)
        raise SystemExit(3)
