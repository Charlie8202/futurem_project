"""Group 4 후공정 검사 → 로트 + 표준shape 단위 특성.

- 최종 물성: 부피비중, 기공률, 압축강도(CCS), 열간곡강도
- 소지비중(Max), 건조시간, 성형조건
- 화학성분(MgO, SiO2 등): 보조지표
- 평가(합격/불합격), 재검사: 검사 기록 건수·비율
- 채취일자: 최초·최종
집계 키: 생산 LotNo. + 제품 + 표준shape (자재코드 <제품>_<shape>).
주의: 이 데이터에는 성형 시점 공장 온도·습도가 기록돼 있지 않다(전 행 결측). 통합 단계에서 기상청 값 사용.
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
from analysis_pipeline.core import lot_infer as core_lot_infer  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")
# 비고에서 로트번호를 찾는 패턴 (문장 중간에 있어도 잡는다)
LOT_IN_MEMO = re.compile(r"\d{6}P\d{4}")
# 비고의 '230731-011' = 의뢰번호 230731011 의 하이픈 표기 (2026-10-21 사용자 확인)
REQ_IN_MEMO = re.compile(r"\b(\d{6})-(\d{3})\b")


def recover_lot(memo, req_to_lot):
    """생산 LotNo 공백 행의 로트를 비고에서 복구 → (로트, 출처).

    같은 로트의 추가 항목 검사(열간곡강도·성분)가 LotNo 없이 기록되는 경우가 있다.
    비고에 로트번호가 직접 적히거나, 하이픈 표기 의뢰번호가 적힌다.
    복구 못 하면 ("", "확인필요") — 원본을 고치지 않고 출처를 남긴다.
    """
    memo = text(memo)
    if not memo:
        return "", "확인필요"
    m = LOT_IN_MEMO.search(memo)
    if m:
        return m.group(0), "비고_로트번호"
    d = REQ_IN_MEMO.search(memo)
    if d:
        cand = req_to_lot.get(d.group(1) + d.group(2))
        if cand and len(cand) == 1:
            return next(iter(cand)), "비고_의뢰번호"
        if cand:
            return "", "의뢰번호_모호"
    return "", "확인필요"

MEASURE_ROLES = {
    "부피비중": "bulk_density",
    "기공률": "porosity",
    "압축강도": "ccs",
    "열간곡강도": "hmor",
    "소지비중Max": "green_density_max",
    "건조시간": "dry_time",
    "성형조건": "mold_condition",
}
CHEM_ROLES = {
    "MgO": "chem_MgO", "F.C": "chem_FC", "T.C": "chem_TC", "Cr2O3": "chem_Cr2O3",
    "Al2O3": "chem_Al2O3", "SiO2": "chem_SiO2", "CaO": "chem_CaO",
    "Fe2O3": "chem_Fe2O3", "Ig-loss": "chem_IgLoss",
}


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


def stat_block(values):
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    if arr.size == 0:
        return [0, None, None, None, None, None, None]
    return [
        int(arr.size), float(arr.mean()),
        float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
        float(arr.min()), float(np.median(arr)),
        float(np.percentile(arr, 95)), float(arr.max()),
    ]


def load_group4(cfg):
    schema = core_config.load_schema("group4")
    tables = core_sources.load_source(core_config.source_files(cfg, "group4"), schema, log=lambda m: None)
    col = {}
    records = []
    invalid = Counter()
    recovered = Counter()

    # 1패스: 의뢰번호 → 로트 매핑. LotNo 가 적힌 행과 G3 '제품검사 의뢰번호' 에서 모은다.
    # 비고의 하이픈 의뢰번호(230731-011)를 로트로 되돌리는 데 쓴다.
    req_to_lot = defaultdict(set)
    for table in tables:
        tcol = {role: table.index(role) for role in schema["roles"] if table.has_role(role)}
        if "req_no" not in tcol:
            continue
        for _excel_row, row in table.iter_rows():
            lot = text(row[tcol["lot"]])
            req = text(row[tcol["req_no"]])
            if req and LOT_PATTERN.fullmatch(lot):
                req_to_lot[req].add(lot)
    try:
        g3_schema = core_config.load_schema("group3")
        for table in core_sources.load_source(core_config.source_files(cfg, "group3"),
                                              g3_schema, log=lambda m: None):
            if not table.has_role("final_req_no"):
                continue
            i_f, i_l = table.index("final_req_no"), table.index("lot")
            for _excel_row, row in table.iter_rows():
                f, l = text(row[i_f]), text(row[i_l])
                if f and LOT_PATTERN.fullmatch(l):
                    req_to_lot[f].add(l)
    except Exception:   # G3 를 못 읽어도 G4 집계는 계속한다
        invalid["G3_매핑_실패"] += 1

    # 2패스: 로트 결정. LotNo 공백이면 비고에서 복구한다.
    # LotNo 칸에 값이 있는데 로트 꼴(P형)이 아니면(S형 260722S0013 등) 로트에서 제외한다 — 비고로도 잇지 않는다(사용자 결정 2026-11-30).
    staged = []
    for table in tables:
        tcol = {role: table.index(role) for role in schema["roles"] if table.has_role(role)}
        if not col:
            col = dict(tcol)
        for excel_row, row in table.iter_rows():
            raw_lot = text(row[tcol["lot"]])
            lot, lot_source = raw_lot, "원본"
            if not LOT_PATTERN.fullmatch(raw_lot):
                if raw_lot:
                    lot, lot_source = "", "LotNo비정형"
                else:
                    memo = row[tcol["memo"]] if "memo" in tcol else ""
                    lot, lot_source = recover_lot(memo, req_to_lot)
                if not LOT_PATTERN.fullmatch(lot):
                    lot = ""
            staged.append({"table": table, "tcol": tcol, "excel_row": excel_row, "row": row,
                           "lot": lot, "lot_source": lot_source, "raw_lot": raw_lot})
    # 3패스: 연속추정(core/lot_infer — 같은 파일 · 같은 자재코드 연속 묶음, 알려진 로트 1개, 같은 날). 사내 참고 통계에만 쓴다.
    inferred = core_lot_infer.infer_same_day([
        {"file": s["table"].file, "row": s["excel_row"], "material": text(s["row"][s["tcol"]["material"]]),
         "lot": s["lot"], "lotno_raw": s["raw_lot"],
         "day": as_dt(s["row"][s["tcol"]["sample_date"]]) if "sample_date" in s["tcol"] else None}
        for s in staged])
    for i, s in enumerate(staged):
        if s["lot_source"] != "원본":
            if not s["lot"] and i in inferred:
                s["lot"], s["lot_source"] = inferred[i], core_lot_infer.SOURCE
            recovered[s["lot_source"]] += 1
            if not s["lot"]:
                invalid["로트형식"] += 1
                continue
        table, tcol, excel_row, row, lot, lot_source = (s["table"], s["tcol"], s["excel_row"], s["row"],
                                                         s["lot"], s["lot_source"])
        material = text(row[tcol["material"]])
        product, shape = core_products.split_material(cfg, material)
        if not shape:
            invalid["shape없음"] += 1
        rec = {
            "file": table.file, "excel_row": excel_row, "lot": lot,
            "lot_source": lot_source,
            "material": material, "product": product, "shape": shape,
            "evaluation": text(row[tcol["evaluation"]]),
            "retest": text(row[tcol["retest"]]),
            "round": number(row[tcol.get("round", -1)]) if "round" in tcol else None,
            "recipe_name": text(row[tcol["recipe_name"]]) if "recipe_name" in tcol else "",
            "sample_date": as_dt(row[tcol["sample_date"]]) if "sample_date" in tcol else None,
            "req_time": as_dt(row[tcol["req_time"]]) if "req_time" in tcol else None,
            "temp": number(row[tcol["temp"]]) if "temp" in tcol else None,
            "humidity": number(row[tcol["humidity"]]) if "humidity" in tcol else None,
            "mix_temp": number(row[tcol["mix_temp"]]) if "mix_temp" in tcol else None,
        }
        for role in list(MEASURE_ROLES.values()) + list(CHEM_ROLES.values()):
            rec[role] = number(row[tcol[role]]) if role in tcol else None
        records.append(rec)
    for k, v in recovered.items():
        invalid[f"로트복구_{k}"] = v
    return records, invalid


def aggregate(records):
    groups = defaultdict(list)
    for rec in records:
        groups[(rec["lot"], rec["product"], rec["shape"])].append(rec)

    summary, measures, chem = [], [], []
    env_recorded = 0
    for (lot, product, shape), group in sorted(groups.items()):
        group.sort(key=lambda r: (r["sample_date"] or datetime.min, r["excel_row"]))
        evals = Counter(r["evaluation"] for r in group)
        pass_n, fail_n = evals.get("합격", 0), evals.get("불합격", 0)
        retest_n = sum(1 for r in group if r["retest"])
        env_recorded += sum(1 for r in group if r["temp"] is not None or r["humidity"] is not None)
        bd = stat_block([r["bulk_density"] for r in group])
        po = stat_block([r["porosity"] for r in group])
        cc = stat_block([r["ccs"] for r in group])
        hm = stat_block([r["hmor"] for r in group])
        gdm = stat_block([r["green_density_max"] for r in group])
        dt = stat_block([r["dry_time"] for r in group])
        mc = stat_block([r["mold_condition"] for r in group])
        samples = [r["sample_date"] for r in group if r["sample_date"]]
        rounds = [r["round"] for r in group if r["round"] is not None]
        summary.append([
            lot, product, shape,
            " | ".join(sorted({r["material"] for r in group})),
            " | ".join(sorted({r["recipe_name"] for r in group if r["recipe_name"]})),
            len(group), pass_n, fail_n,
            round(fail_n / len(group), 6) if group else None, retest_n,
            " | ".join(f"{k}:{c}" for k, c in sorted(evals.items())),
            int(max(rounds)) if rounds else 0,
            # 로트 복구 건수 — 비고에서 되살린 행이 몇 개 섞였는지 남긴다
            sum(1 for r in group if r.get("lot_source", "원본") != "원본"),
            bd[0], bd[1], bd[2], bd[3], bd[6],
            po[0], po[1], po[2], po[3], po[6],
            cc[0], cc[1], cc[2], cc[3], cc[6],
            hm[1], gdm[1], dt[1], mc[1],
            fmt(min(samples)) if samples else "", fmt(max(samples)) if samples else "",
        ])
        for label, role in MEASURE_ROLES.items():
            measures.append([lot, product, shape, label] + stat_block([r[role] for r in group]))
        for label, role in CHEM_ROLES.items():
            block = stat_block([r[role] for r in group])
            if block[0]:
                chem.append([lot, product, shape, label] + block)
    return summary, measures, chem, env_recorded


def main():
    parser = argparse.ArgumentParser(description="Group 4 후공정 검사 로트·shape 특성")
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
               "sources": {"group4": "4_*.xlsx"}}

    records, invalid = load_group4(cfg)
    summary, measures, chem, env_recorded = aggregate(records)

    data = {
        "summary_headers": [
            "로트번호", "제품", "표준shape", "G4자재코드", "G4배합명",
            "G4검사행수", "합격건수", "불합격건수", "불합격비율", "재검사건수", "평가_건수", "최대차수",
            "로트복구행수",
            "부피비중_유효행수", "부피비중_평균", "부피비중_표준편차", "부피비중_최소", "부피비중_최대",
            "기공률_유효행수", "기공률_평균", "기공률_표준편차", "기공률_최소", "기공률_최대",
            "압축강도_유효행수", "압축강도_평균", "압축강도_표준편차", "압축강도_최소", "압축강도_최대",
            "열간곡강도_평균", "소지비중Max_평균", "건조시간_평균", "성형조건_평균",
            "G4최초채취", "G4최종채취",
        ],
        "summary": summary,
        "measure_headers": ["로트번호", "제품", "표준shape", "측정항목", "유효행수", "평균", "표준편차", "최소", "중앙값", "P95", "최대"],
        "measures": measures,
        "chem_headers": ["로트번호", "제품", "표준shape", "성분", "유효행수", "평균", "표준편차", "최소", "중앙값", "P95", "최대"],
        "chem": chem,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 키", "생산 LotNo. + 제품 + 표준shape (자재코드 <제품>_<shape>)"],
            ["최종 Target", "부피비중·기공률·압축강도. 원본 값 보존"],
            ["화학성분", "보조지표. 값이 있는 로트만 별도 시트에 기록"],
            ["공장 온도·습도", "이 데이터에는 기록 없음(전 행 결측). 통합 단계에서 기상청 값 사용"],
            ["평가·재검사", "불량률로 해석하지 않고 검사 기록 건수·비율로 표시"],
        ],
        "scope": {
            "valid_rows": len(records),
            "lot_shape_keys": len(summary),
            "unique_lots": len({r["lot"] for r in records}),
            "env_recorded_rows": env_recorded,
            "chem_keys": len(chem),
            "invalid": dict(invalid),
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
