from __future__ import annotations

import argparse
import json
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


def load_group1(cfg):
    """스키마 계약(core.sources) 기반으로 혼련 원본을 읽는다.

    반환: (records, original_headers, coverage, columns)
      columns: 통계용 헤더 → 원본 열 인덱스
    """
    schema = core_config.load_schema("group1")
    files = core_config.source_files(cfg, "group1")
    tables = core_sources.load_source(files, schema, log=lambda m: None)

    records, coverage = [], []
    headers = None
    columns = None
    for table in tables:
        if headers is None:
            headers = table.headers
        elif headers != table.headers:
            raise ValueError(f"Group 1 머리글 구조가 다릅니다: {table.file}")
        if columns is None:
            columns = {}
            for role in schema["roles"]:
                if table.has_role(role):
                    columns[role] = table.index(role)
            for name in schema["stat_columns"]:
                columns[name] = table.header_index(name)
        col = {role: table.index(role) for role in
               ("lot", "equipment", "pallet", "start", "end")}
        type_counts = Counter()
        for excel_row, row in table.iter_rows():
            values = list(row)
            lot = text(values[col["lot"]])
            lot_type, lot_tokens = parse_lot_value(lot)
            records.append({
                "file": table.file, "sheet": table.sheet, "excel_row": excel_row,
                "lot": lot, "lot_type": lot_type, "lot_tokens": lot_tokens,
                "equipment": text(values[col["equipment"]]), "pallet": text(values[col["pallet"]]),
                "start": as_datetime(values[col["start"]]), "end": as_datetime(values[col["end"]]),
                "values": values,
            })
            type_counts[lot_type] += 1
        coverage.append([
            table.file, table.sheet, sum(type_counts.values()), type_counts["단일로트"],
            type_counts["복수로트"], type_counts["성형LOT미정"],
            type_counts["공란"], type_counts["기타형식"],
        ])
    return records, headers or [], coverage, columns or {}


def load_group2_summary(path: Path):
    if not path.exists():
        return {}, []
    data = json.loads(path.read_text(encoding="utf-8"))
    headers = data["summary_headers"]
    index = {name: i for i, name in enumerate(headers)}
    by_lot = defaultdict(list)
    for row in data["summary"]:
        by_lot[row[index["로트번호"]]].append({
            "equipment": text(row[index["설비코드"]]), "shape": text(row[index["표준shape"]]),
            "rows": int(row[index["G2_전체행수"]]), "start": as_datetime(row[index["생산시작"]]),
            "end": as_datetime(row[index["생산종료"]]),
        })
    return by_lot, headers


# 계측실패 — 물리적으로 나올 수 없는 값 (2026-11-04 사용자 확정)
# 혼련물 온도는 음수가 될 수 없다. 실측 1,575건(10.47%)이 전부 #1 혼련기이고
# -31~-35 에 99.3% 가 몰렸으며 2025-08 이후 0건이다 — 센서·기록 결함이다.
# CLAUDE.md '이상값 삭제 금지' 는 유효한 극단값을 막는 규칙이고 이것은 무효 측정이다.
# 행은 그대로 둔다. 수치 통계(평균·표준편차·stats)에서만 빼고 건수를 센다.
# 열풍로 온도 0 은 여기 넣지 않는다 — #1·#2 혼련기는 계측 자체가 없어(전 기간 100% 0)
# 결함이 아니라 설비 구성이다. Dataset 에서 '미수집' 으로 다룬다.
#
# 바인더온도 (2) = 0 (2026-11-05 사용자 확정): 실측 12배치, 전부 #4 · 2025-11-14 · 로트 251104P0049
# 하나이고 같은 배치의 (1)은 28~90℃ 다. 평균에서만 빼고 원본 상세(details)에는 0 그대로 남긴다 —
# 대시보드 혼련 배치 점 그래프에서 이상치를 직접 볼 수 있게.
#
# 2026-11-09 사용자 확정(B안 + 상한):
# - 혼련물 온도 0℃ (9배치) — 음수와 같은 계측실패로 본다. 규칙을 '< 0' → '<= 0' 으로.
# - Mixer모터 전류값 0A (2배치) — 혼련 중 전류 0 은 불가 → 계측실패.
# - 바인더온도 (1) > 150℃ — 상한. 실측 1배치(#4 · 2025-05 · 260.9℃). 100~150℃ 49배치는 남긴다.
INVALID_RULES = {
    "혼련물 온도": lambda v: v <= 0,
    "바인더온도__1": lambda v: v > 150,
    "바인더온도__2": lambda v: v == 0,
    "Mixer모터 전류값": lambda v: v == 0,
    # 총 혼련시간 0초 (2026-11-09 사용자 확정 "측정오류·계측실패") — 실측 1배치(#1 · 2025-10-29 · 251020P0040,
    # 시작→배출 5분 46초인데 구간 시간도 전부 0). 혼련 없이 배출은 불가.
    "총 혼련시간 (초)": lambda v: v == 0,
}

# 바인더온도 (1)·(2) 배치 평균 — 같은 배치에 둘 다 유효할 때만 (1+2)/2. 하나라도 없거나
# 계측실패면 그 배치는 평균에서 뺀다(메우지 않는다). stats 블록에 이 이름으로 낸다.
BINDER_MEAN_STAT = "바인더온도__평균(1·2)"


def binder_pair_mean(v1, v2):
    if v1 is None or v2 is None or is_invalid("바인더온도__1", v1) or is_invalid("바인더온도__2", v2):
        return None
    return (v1 + v2) / 2


def is_invalid(name, value):
    rule = INVALID_RULES.get(name)
    return value is not None and rule is not None and rule(value)


def stat_row(lot, equipment, name, values):
    arr = np.asarray(values, dtype=float)
    return [
        lot, equipment, name, len(arr), float(arr.sum()), float(arr.mean()),
        float(arr.std(ddof=1)) if len(arr) > 1 else 0.0, float(arr.min()),
        float(np.median(arr)), float(np.percentile(arr, 95)), float(arr.max()),
        float(arr[0]), float(arr[-1]),
    ]


def aggregate(records, lots, g2_by_lot, columns, stat_columns):
    c_qty = columns["quantity"]
    c_weight = columns["total_weight"]
    c_mixsec = columns["mix_total_sec"]
    c_mixtemp = columns["mix_temp"]
    c_hottemp = columns["hot_temp"]
    c_motor = columns["motor"]
    c_material = columns["material"]
    c_quality = columns["quality"]
    c_shift = columns["shift"]
    c_worker = columns["worker"]
    lot_set = set(lots)
    selected = [record for record in records if lot_set.intersection(record["lot_tokens"])]
    groups = defaultdict(list)
    for record in selected:
        for lot in record["lot_tokens"]:
            if lot in lot_set:
                groups[(lot, record["equipment"])].append((record, record["lot_type"] == "복수로트"))
    lot_equipment_count = Counter()
    for lot, _equipment in groups:
        lot_equipment_count[lot] += 1

    summary, numeric_stats, links, issues, bridge = [], [], [], [], []
    for (lot, equipment), group in sorted(groups.items()):
        group.sort(key=lambda item: (item[0]["start"] or datetime.min, item[0]["excel_row"]))
        records_in_group = [item[0] for item in group]
        shared_flags = [item[1] for item in group]
        values = [record["values"] for record in records_in_group]
        pallets = [record["pallet"] for record in records_in_group if record["pallet"]]
        pallet_counts = Counter(pallets)
        duplicate_pallet_rows = sum(count - 1 for count in pallet_counts.values() if count > 1)
        starts = [record["start"] for record in records_in_group if record["start"]]
        ends = [record["end"] for record in records_in_group if record["end"]]
        cycle_seconds = [(record["end"] - record["start"]).total_seconds() for record in records_in_group if record["start"] and record["end"]]
        inversions = sum(
            1 for record in records_in_group
            if record["start"] and record["end"] and record["end"] < record["start"]
        )
        missing_times = sum(not record["start"] or not record["end"] for record in records_in_group)
        dedicated_quantity = [number(row[c_qty]) for row, shared in zip(values, shared_flags) if not shared and number(row[c_qty]) is not None]
        dedicated_weight = [number(row[c_weight]) for row, shared in zip(values, shared_flags) if not shared and number(row[c_weight]) is not None]
        shared_quantity = [number(row[c_qty]) for row, shared in zip(values, shared_flags) if shared and number(row[c_qty]) is not None]
        shared_weight = [number(row[c_weight]) for row, shared in zip(values, shared_flags) if shared and number(row[c_weight]) is not None]
        mix_time = [v for v in (number(row[c_mixsec]) for row in values)
                    if v is not None and not is_invalid("총 혼련시간 (초)", v)]
        mix_temp_raw = [number(row[c_mixtemp]) for row in values if number(row[c_mixtemp]) is not None]
        mix_temp = [v for v in mix_temp_raw if not is_invalid("혼련물 온도", v)]
        mix_temp_invalid = len(mix_temp_raw) - len(mix_temp)
        hot_temp = [number(row[c_hottemp]) for row in values if number(row[c_hottemp]) is not None]
        motor = [v for v in (number(row[c_motor]) for row in values)
                 if v is not None and not is_invalid("Mixer모터 전류값", v)]
        g2_rows = g2_by_lot.get(lot, [])
        g2_start = min((row["start"] for row in g2_rows if row["start"]), default=None)
        g2_end = max((row["end"] for row in g2_rows if row["end"]), default=None)
        last_discharge = max(ends) if ends else None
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
        summary.append([
            lot, equipment, " | ".join(sorted({record["file"] for record in records_in_group})),
            len(group), len(set(pallets)), duplicate_pallet_rows,
            " | ".join(sorted({text(row[c_material]) for row in values if text(row[c_material])})),
            " | ".join(sorted({text(row[c_quality]) for row in values if text(row[c_quality])})),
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
            mix_temp_invalid,
            " | ".join(f"{key}:{count}" for key, count in sorted(Counter(text(row[c_shift]) for row in values).items())),
            len({text(row[c_worker]) for row in values if text(row[c_worker])}),
            " | ".join(sorted({text(row[c_worker]) for row in values if text(row[c_worker])})),
            lot_equipment_count[lot], "Y" if g2_rows else "N",
            " | ".join(sorted({row["shape"] for row in g2_rows if row["shape"]})),
            " | ".join(sorted({row["equipment"] for row in g2_rows if row["equipment"]})),
            sum(row["rows"] for row in g2_rows),
            g2_start.strftime("%Y-%m-%d %H:%M:%S") if g2_start else "",
            g2_end.strftime("%Y-%m-%d %H:%M:%S") if g2_end else "",
            before_g2, during_g2, after_g2, chronology, inversions, missing_times,
        ])
        links.append([
            lot, equipment, len(group), max(ends).strftime("%Y-%m-%d %H:%M:%S") if ends else "",
            "Y" if g2_rows else "N", " | ".join(sorted({row["shape"] for row in g2_rows if row["shape"]})),
            " | ".join(sorted({row["equipment"] for row in g2_rows if row["equipment"]})),
            sum(row["rows"] for row in g2_rows), g2_start.strftime("%Y-%m-%d %H:%M:%S") if g2_start else "",
            g2_end.strftime("%Y-%m-%d %H:%M:%S") if g2_end else "",
            before_g2, during_g2, after_g2, chronology,
        ])
        for name in stat_columns:
            column = columns[name]
            nums = [number(row[column]) for row in values]
            nums = [value for value in nums if value is not None and not is_invalid(name, value)]
            if nums:
                numeric_stats.append(stat_row(lot, equipment, name, nums))
        if cycle_seconds:
            numeric_stats.append(stat_row(lot, equipment, "실제 혼련 소요시간(초)", cycle_seconds))
        if "바인더온도__1" in columns and "바인더온도__2" in columns:
            pair = [binder_pair_mean(number(row[columns["바인더온도__1"]]), number(row[columns["바인더온도__2"]]))
                    for row in values]
            pair = [v for v in pair if v is not None]
            if pair:
                numeric_stats.append(stat_row(lot, equipment, BINDER_MEAN_STAT, pair))
            b2_invalid = sum(1 for row in values if is_invalid("바인더온도__2", number(row[columns["바인더온도__2"]])))
            if b2_invalid:
                issues.append([lot, equipment, "바인더온도(2) 계측실패", b2_invalid,
                               "0℃ — 행과 원본 값은 보존하고 바인더온도(2)·(1·2)평균 통계에서만 제외"])
            b1_invalid = sum(1 for row in values if is_invalid("바인더온도__1", number(row[columns["바인더온도__1"]])))
            if b1_invalid:
                issues.append([lot, equipment, "바인더온도(1) 상한 초과", b1_invalid,
                               "150℃ 초과 — 행과 원본 값은 보존하고 바인더온도(1)·(1·2)평균 통계에서만 제외"])
        mixsec_invalid = sum(1 for row in values if is_invalid("총 혼련시간 (초)", number(row[c_mixsec])))
        if mixsec_invalid:
            issues.append([lot, equipment, "총 혼련시간 계측실패", mixsec_invalid,
                           "0초 — 행과 원본 값은 보존하고 총 혼련시간 통계에서만 제외"])
        motor_invalid = sum(1 for row in values if is_invalid("Mixer모터 전류값", number(row[c_motor])))
        if motor_invalid:
            issues.append([lot, equipment, "Mixer모터 전류값 계측실패", motor_invalid,
                           "0A — 행과 원본 값은 보존하고 전류 통계에서만 제외"])
        if duplicate_pallet_rows:
            issues.append([lot, equipment, "Pallet No 반복 사용", duplicate_pallet_rows, "서로 다른 작업시각의 기록이므로 중복 제거하지 않고 반복 사용 행 수를 표시"])
        if not g2_rows:
            issues.append([lot, equipment, "Group 2 미연결", len(group), "Group 1에는 존재하지만 Group 2 전체 303개 로트에는 없음"])
        if inversions or missing_times:
            issues.append([lot, equipment, "시간 확인", inversions + missing_times, "시작·배출 시각의 역전 또는 공란 확인"])
        if mix_temp_invalid:
            issues.append([lot, equipment, "혼련물 온도 계측실패", mix_temp_invalid, "0℃ 이하(물리적으로 불가) — 행은 보존하고 혼련물 온도 통계에서만 제외"])
        if any(shared_flags):
            issues.append([lot, equipment, "복수 로트 공유 혼련", sum(shared_flags), "공정조건은 연결하되 공유 수량·총중량은 전용 합계와 분리하고 임의 배분하지 않음"])
        for record, shared in group:
            bridge.append([
                record["file"], record["sheet"], record["excel_row"], record["lot"], lot,
                equipment, record["pallet"], "공유" if shared else "전용",
                "미배분" if shared else "전용로트", display(record["start"]), display(record["end"]),
            ])
    details = [
        [record["file"], record["sheet"], record["excel_row"], record["lot_type"]]
        + [display(value) for value in record["values"]]
        for record in sorted(selected, key=lambda item: (item["file"], item["excel_row"]))
    ]
    return summary, numeric_stats, details, links, issues, bridge


def main():
    parser = argparse.ArgumentParser(description="Group 1 혼련 로트 특성 생성")
    parser.add_argument("--config", help="config.json 경로. --project-dir 미지정 시 여기서 sources를 읽는다.")
    parser.add_argument("--project-dir", help="config 대신 직접 지정 (원본 폴더).")
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--group2-json", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pilot-lots", nargs="+")
    mode.add_argument("--all-lots", action="store_true")
    args = parser.parse_args()

    if args.config:
        cfg = core_config.load_config(args.config)
        if args.project_dir:
            cfg["project_dir"] = str(Path(args.project_dir).resolve())
    elif args.project_dir:
        cfg = {"project_dir": str(Path(args.project_dir).resolve()),
               "sources": {"group1": "1_*.xlsx"}}
    else:
        parser.error("--config 또는 --project-dir 중 하나가 필요합니다.")

    schema = core_config.load_schema("group1")
    stat_columns = schema["stat_columns"]
    records, original_headers, coverage, columns = load_group1(cfg)
    g2_by_lot, _ = load_group2_summary(Path(args.group2_json))
    all_lots = sorted({lot for record in records for lot in record["lot_tokens"]})
    lots = all_lots if args.all_lots else list(dict.fromkeys(args.pilot_lots))
    summary, stats, details, links, issues, bridge = aggregate(records, lots, g2_by_lot, columns, stat_columns)
    single_records = [record for record in records if record["lot_type"] == "단일로트"]
    shared_records = [record for record in records if record["lot_type"] == "복수로트"]
    unlinked_records = [record for record in records if not record["lot_tokens"]]
    unlinked = [
        [record["file"], record["sheet"], record["excel_row"], record["lot_type"], record["lot"],
         record["pallet"], display(record["start"]), display(record["end"]), "로트 특성 집계에서 제외하고 원본 보존"]
        for record in unlinked_records
    ]
    # 기본 시범 5개 로트는 아래 근거로 선정했다. 다른 로트를 넘기면 근거는 "사용자 지정"으로 둔다.
    pilot_default_notes = {
        "251208P0020": "Group 2 연결 로트 중 Group 1 행 수 최소",
        "260106P0042": "Group 1 전체 로트의 중앙 규모",
        "251126P0023": "Group 1 전체 로트 중 행 수 최대",
        "260316P0015": "혼련 3호와 4호 기록이 모두 존재하고 Group 2 연결 가능",
        "251126P0013": "Group 1에는 존재하지만 Group 2에는 없는 로트",
    }
    if args.all_lots:
        selection = [["전체 분석", f"{len(lots)}개 로트", "단일 로트와 복수 로트 연결 대상 전체"]]
    else:
        selection = [
            [f"시범 로트 {index}", lot, pilot_default_notes.get(lot, "사용자 지정 시범 로트")]
            for index, lot in enumerate(lots, 1)
        ]
    data = {
        "coverage_headers": ["파일명", "시트명", "값있는행", "단일로트행", "복수로트행", "성형LOT미정", "공란", "기타형식"],
        "coverage": coverage,
        "selection_headers": ["선정유형", "로트번호", "선정근거"],
        "selection": selection,
        "summary_headers": [
            "로트번호", "혼련설비", "원본파일", "원본행수", "고유Pallet수", "반복Pallet행수",
            "자재코드", "재질", "전용수량합계", "전용총중량합계", "공유혼련행수",
            "공유수량합계_미배분", "공유총중량합계_미배분", "최초혼련시작", "최종배출",
            "실제소요시간_평균초", "총혼련시간_평균초", "총혼련시간_표준편차", "혼련물온도_평균",
            "혼련물온도_표준편차", "열풍로온도_평균", "Mixer모터전류_평균", "혼련물온도_계측실패행수", "근무조_건수",
            "작업자수", "작업자", "로트내혼련설비수", "G2연결", "G2표준shape", "G2성형설비코드",
            "G2원본행수", "G2생산시작", "G2생산종료", "G2시작이전_G1행", "G2생산중_G1행",
            "G2종료후_G1행", "공정시간순서", "시간역전행", "시간공란행",
        ],
        "summary": summary,
        "stat_headers": ["로트번호", "혼련설비", "수치항목", "유효행수", "합계", "평균", "표준편차", "최소", "중앙값", "P95", "최대", "최초값", "최종값"],
        "stats": stats,
        "detail_headers": ["원본파일", "원본시트", "Excel행", "로트기록유형"] + original_headers,
        "details": details,
        "bridge_headers": ["원본파일", "원본시트", "Excel행", "원본로트값", "연결로트번호", "혼련설비", "혼련Pallet No", "연결유형", "수량배분상태", "혼련시작", "배출시각"],
        "bridge": bridge,
        "unlinked_headers": ["원본파일", "원본시트", "Excel행", "분류", "원본로트값", "혼련Pallet No", "혼련시작", "배출시각", "처리기준"],
        "unlinked": unlinked,
        "link_headers": ["로트번호", "혼련설비", "G1행수", "G1최종배출", "G2연결", "G2표준shape", "G2성형설비코드", "G2행수", "G2생산시작", "G2생산종료", "G2시작이전_G1행", "G2생산중_G1행", "G2종료후_G1행", "공정시간순서"],
        "links": links,
        "issue_headers": ["로트번호", "혼련설비", "확인항목", "건수", "처리기준"],
        "issues": issues,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["기본 제품명", "M-25FR"], ["Group 1 shape", "혼련 공정에는 shape을 생성하거나 추정하지 않음"],
            ["집계 키", "성형 Lot No + 혼련 설비"], ["배치 기록", "원본 행과 혼련 Pallet No를 모두 보존"],
            ["Pallet 반복", "동일 Pallet No라도 작업시각이 다른 행은 별도 혼련 기록으로 보존"],
            ["복수 로트", "한 원본 행을 연결표에서 각 로트에 연결하되 원본 상세에는 한 번만 보존"],
            ["수량·총중량", "전용 로트 합계와 공유 미배분 합계를 분리하며 복수 로트에 임의 배분하지 않음"],
            ["공정조건", "복수 로트 공유 행의 온도·시간·전류를 각 연결 로트의 특성에 반영"],
            ["미정·공란", "로트 특성 집계에서 제외하고 미연결 기록에 원본 위치와 함께 보존"],
            ["수치 특성", "평균·표준편차·최소·중앙값·P95·최대·최초·최종"],
            ["Group 2 연결", "Group 1 성형 Lot No와 Group 2 주간계획번호를 연결"],
            ["shape 출처", "연결된 Group 2의 표준 shape을 참조하며 Group 1에서 추정하지 않음"],
            ["행 증가 방지", "Group 1과 Group 2 원본 반복 행을 직접 결합하지 않음"],
        ],
        "scope": {
            "all_value_rows": len(records), "all_single_lot_rows": len(single_records),
            "all_shared_lot_rows": len(shared_records), "all_unlinked_rows": len(unlinked_records),
            "all_unique_link_lots": len(all_lots), "selected_lots": len(lots),
            "feature_rows": len(summary), "detail_rows": len(details), "bridge_rows": len(bridge),
            "mode": "all" if args.all_lots else "pilot",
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
        import sys as _sys
        print(str(exc), file=_sys.stderr)
        raise SystemExit(3)
