"""혼련물 입도(PSD) 검사실적 → 생산 LotNo 단위 특성.

- 5개 관리점(누적 %): 3.35mm+, 2.80mm+, 1.00mm+, 0.300mm-, 0.075mm- → 유효행수·평균·표준편차
- 평가(합격/불합격): 검사 기록 건수·비율 (불량률 아님)
- 검사유형(일반검사/TEST): 건수·대표·혼재
- 배합코드: 대표(최빈)·혼재 / 설비: B6·B7·혼재
- 채취일자: 최초·최종
집계 키: 생산 LotNo. + 제품 (혼련물 검사이므로 shape 없음. 통합 단계에서 같은 제품 로트의 각 표준shape 행에 복제.)
같은 로트번호를 다른 제품이 쓸 수 있어 제품을 키에 포함한다.
생산 LotNo. 가 없는 행(입력 누락)은 '미연결_입도기록' 으로 보존하되 집계·조인에서 제외한다.
재질코드가 config.products 의 psd 접두어(MM-25FR·MMY-H53 등)와 맞지 않는 행
(시트 하단 SPC 요약행 등) 은 무효로 버린다.
"""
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
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")

# role → 출력 컬럼 접두어
PSD_POINTS = [
    ("psd_335p", "혼련입도_3.35mm이상"),
    ("psd_280p", "혼련입도_2.80mm이상"),
    ("psd_100p", "혼련입도_1.00mm이상"),
    ("psd_0300m", "혼련입도_0.300mm이하"),
    ("psd_0075m", "혼련입도_0.075mm이하"),
]


def text(v):
    return "" if v is None else str(v).strip()


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_dt(v):
    if isinstance(v, datetime):
        return v
    if v in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def fmt(v):
    return v.strftime("%Y-%m-%d %H:%M:%S") if v else ""


def stat3(values):
    """[유효행수, 평균, 표준편차]"""
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    if arr.size == 0:
        return [0, None, None]
    return [int(arr.size), float(arr.mean()), float(arr.std(ddof=1)) if arr.size > 1 else 0.0]


def _line(equipment: str) -> str:
    e = str(equipment)
    if "B6" in e:
        return "B6"
    if "B7" in e:
        return "B7"
    return "기타"


def load_records(cfg):
    schema = core_config.load_schema("knead_psd")
    tables = core_sources.load_source(core_config.source_files(cfg, "knead_psd"), schema, log=lambda m: None)
    col = {}
    linked, unlinked = [], []
    invalid = Counter()
    for table in tables:
        if not col:
            for role in schema["roles"]:
                if table.has_role(role):
                    col[role] = table.index(role)
        for excel_row, row in table.iter_rows():
            product = core_products.product_of_psd(cfg, text(row[col["material"]]))
            if not product:
                invalid["재질코드"] += 1  # 시트 하단 SPC 요약행 등
                continue
            rec = {
                "file": table.file, "excel_row": excel_row,
                "product": product,
                "lot": text(row[col["lot"]]),
                "recipe_code": text(row[col["recipe_code"]]),
                "equipment": text(row[col["equipment"]]),
                "inspect_type": text(row[col["inspect_type"]]),
                "evaluation": text(row[col["evaluation"]]),
                "round": number(row[col["round"]]),
                "sample_date": as_dt(row[col["sample_date"]]),
                "req_time": as_dt(row[col["req_time"]]),
            }
            for role, _ in PSD_POINTS:
                rec[role] = number(row[col[role]])
            if LOT_PATTERN.fullmatch(rec["lot"]):
                linked.append(rec)
            else:
                unlinked.append(rec)
    return linked, unlinked, invalid


def aggregate(linked):
    groups = defaultdict(list)
    for rec in linked:
        groups[(rec["lot"], rec["product"])].append(rec)

    summary, measures = [], []
    for (lot, product), group in sorted(groups.items()):
        group.sort(key=lambda r: (r["sample_date"] or datetime.min, r["excel_row"]))
        evals = Counter(r["evaluation"] for r in group)
        pass_n = evals.get("합격", 0)
        fail_n = evals.get("불합격", 0)
        types = Counter(r["inspect_type"] for r in group if r["inspect_type"])
        gen_n = types.get("일반검사", 0)
        test_n = types.get("TEST", 0)
        type_tag = "혼재" if gen_n and test_n else ("일반검사" if gen_n else ("TEST" if test_n else ""))
        recipes = Counter(r["recipe_code"] for r in group if r["recipe_code"])
        rep_recipe = recipes.most_common(1)[0][0] if recipes else ""
        recipe_mix = "Y" if len(recipes) > 1 else "N"
        lines = {_line(r["equipment"]) for r in group}
        line_tag = "혼재" if len(lines) > 1 else (next(iter(lines)) if lines else "")
        samples = [r["sample_date"] for r in group if r["sample_date"]]

        blocks = {}
        row = [lot, product, len(group), pass_n, fail_n,
               round(fail_n / len(group), 6) if group else None,
               " | ".join(f"{k}:{c}" for k, c in sorted(evals.items())),
               gen_n, test_n, type_tag,
               rep_recipe, recipe_mix,
               " | ".join(sorted({r["recipe_code"] for r in group if r["recipe_code"]})),
               line_tag,
               " | ".join(sorted({r["equipment"] for r in group if r["equipment"]}))]
        for role, prefix in PSD_POINTS:
            b = stat3([r[role] for r in group])
            blocks[prefix] = b
            row += b  # 유효행수, 평균, 표준편차
        row += [fmt(min(samples)) if samples else "", fmt(max(samples)) if samples else ""]
        summary.append(row)

        for role, prefix in PSD_POINTS:
            b = blocks[prefix]
            measures.append([lot, product, prefix, b[0], b[1], b[2]])
    return summary, measures


def _summary_headers():
    h = ["로트번호", "제품", "혼련입도_검사행수", "합격건수", "불합격건수", "불합격비율", "평가_건수",
         "일반검사건수", "TEST건수", "혼련입도_검사유형",
         "혼련입도_대표배합", "혼련입도_배합혼재", "혼련입도_배합코드전체",
         "혼련입도_설비라인", "혼련입도_설비전체"]
    for _, prefix in PSD_POINTS:
        h += [f"{prefix}_유효행수", f"{prefix}_평균", f"{prefix}_표준편차"]
    h += ["혼련입도_최초채취", "혼련입도_최종채취"]
    return h


def mes_specs_by_lot(cfg):
    """입도 All 추출본의 위 행(검사마다 MES 규격) → 로트 · 제품 · 관리점별 (하한, 상한) 집합 (2026-12-01 사용자 결정 — 입도 판정 MES 규격 행 일원화).

    변환된 1b 사본에는 규격 행이 없으므로 DRM 추출본(outputs/_drm_extract)에서 직접 읽는다. 생산 LotNo 가 로트 꼴인 검사만.
    반환: (rows [[로트, 제품, 관리점(Dataset 접두어), 하한, 상한, 검사수]], 건수표)
    """
    from analysis_pipeline.core import drm_extract as core_dx, psd_all as core_psd_all
    project = Path(cfg["project_dir"])
    acc = defaultdict(Counter)
    count = Counter()
    from analysis_pipeline.core import db_source as core_db
    for fp in core_config.source_files(cfg, "knead_psd"):
        if isinstance(fp, core_db.DbSource):          # B2 — 직접 조회 DB 의 규격 칸(R3P5N…_LOW/_UPR)
            spec_iter = core_db.psd_spec_rows(fp)
        else:
            if "_All_" not in fp.name:
                continue
            ext = project / "outputs" / "_drm_extract" / (fp.name + ".json")
            if not ext.exists():
                count["추출본없음"] += 1
                continue
            spec_iter = core_psd_all.spec_rows(core_dx.load_extract(ext)["rows"], fp.name)
        for mat, _req, _eq, _rnd, lot, _day, point, lo, hi, _v, _f in spec_iter:
            product = core_products.product_of_psd(cfg, mat)
            if not product or not LOT_PATTERN.fullmatch(lot):
                count["로트없음_또는_재질미상"] += 1
                continue
            acc[(lot, product, core_psd_all.SPEC_POINTS[point])][(lo, hi)] += 1
            count["규격"] += 1
    rows = []
    for (lot, product, prefix), c in sorted(acc.items()):
        for (lo, hi), n in sorted(c.items(), key=lambda x: (-x[1], str(x[0]))):
            rows.append([lot, product, prefix, lo, hi, n])
    count["로트관리점"] = len(acc)
    count["규격혼재_로트관리점"] = sum(1 for c in acc.values() if len(c) > 1)
    return rows, count


def main():
    parser = argparse.ArgumentParser(description="혼련물 입도(PSD) 로트 특성")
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
               "sources": {"knead_psd": "1b_혼련_입도.xlsx"}}

    linked, unlinked, invalid = load_records(cfg)
    summary, measures = aggregate(linked)
    spec_rows, spec_count = mes_specs_by_lot(cfg)

    unlinked_rows = [
        [r["recipe_code"], r["equipment"], r["inspect_type"], r["evaluation"],
         fmt(r["sample_date"]),
         r["psd_335p"], r["psd_280p"], r["psd_100p"], r["psd_0300m"], r["psd_0075m"]]
        for r in sorted(unlinked, key=lambda x: (x["sample_date"] or datetime.min, x["excel_row"]))
    ]

    data = {
        "summary_headers": _summary_headers(),
        "summary": summary,
        "measure_headers": ["로트번호", "제품", "관리점", "유효행수", "평균", "표준편차"],
        "measures": measures,
        "unlinked_headers": ["배합코드", "설비명", "검사유형", "평가", "채취일자",
                             "3.35mm+", "2.80mm+", "1.00mm+", "0.300mm-", "0.075mm-"],
        "unlinked": unlinked_rows,
        "mes_spec_headers": ["로트번호", "제품", "관리점", "하한", "상한", "검사수"],
        "mes_specs": spec_rows,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 키", "생산 LotNo. + 제품 (혼련물 검사, shape 없음 → 통합 시 같은 제품 로트의 각 표준shape 행에 복제)"],
            ["관리점", "5개 누적 체분석(3.35mm+·2.80mm+·1.00mm+·0.300mm-·0.075mm-). 원본 값 보존, 평균·표준편차"],
            ["검사유형", "일반검사·TEST 모두 집계, 검사유형 컬럼으로 구분(일반검사/TEST/혼재)"],
            ["평가", "불량률 아님. 검사 기록 건수·비율(합격/불합격)"],
            ["배합·설비", "로트당 다중이면 대표(최빈)+혼재 플래그, 전체 목록도 보존"],
            ["생산 LotNo. 없는 행", "미연결_입도기록 으로 보존, 집계·조인 제외 (입력 누락. MES 복구 시 재실행으로 편입)"],
            ["재질코드", "config.products 의 입도 재질코드(MM-25FR · MMY-H53 …)에 없는 행(시트 하단 SPC 요약행 · MTEST 등) → 무효, 버림"],
            ["원본", "커밋본 1b(M-25FR · MY-H53) + 입도 All(B6 · B7 전 재질, 2023~ — core/psd_all.py 로 1b 양식). 겹치는 검사는 새 파일(All) 값(2026-12-01 사용자 결정)"],
            ["MES 규격", "입도 All 위 행 = 검사마다 MES 규격(하한 · 상한) → mes_specs(로트 · 제품 · 관리점). 로트 판정은 이 규격(core/lot_specs, 2026-12-01 일원화)"],
        ],
        "scope": {
            "linked_rows": len(linked),
            "unlinked_rows": len(unlinked),
            "invalid": dict(invalid),
            "lot_keys": len(summary),
            "unique_lots": len({r["lot"] for r in linked}),
            "mes_specs": dict(spec_count),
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
