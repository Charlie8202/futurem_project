"""전융마그네시아(CFMG) 입고검사 → 원료 로트별 성적 + 입도별 시계열.

- 원료 로트(Lot No) + 자재코드(입도) 단위로 검사번호 서브샘플을 평균
- 화학: MgO, SiO2, CaO, Fe2O3, Al2O3, Ig-Loss  (약 94% 채워짐)
- 물리: 부피비중, 기공율, 흡수율  (약 52% 채워짐)
- 채취일(로트 최소), 공급사명, 합부
집계 키: 원료 Lot No + 입도. (생산 로트와의 연결은 build_lot_dataset 에서
  원료 Lot No 실연결(2025-11~) 또는 혼련 시각 이전 시간창 [t-45일, t-0) 입도별
  평균 → BOM 가중 대표값으로 근사.)

자재코드 접미는 **입도 구분**이다 — 품질 등급이 아니다. 입고검사 체분석이 이를
증명한다: TCFMG_5-3 은 4.75~2.80mm 에 90.5%, _3-1 은 2.80~1.00mm 에 91.2%,
_1- 은 1.00~0.300mm 에 58.6%, _M 은 0.075mm- 에 80.1% 가 몰린다. 화학은 네
코드가 사실상 같고(MgO 97.57~97.77%) 공급사도 동일하다 — 같은 전융마그네시아를
입도별로 분급해 받는다. 접두 C/T 는 공정 구분(C=혼련 소비, T=입고 시험),
접미 _2 는 공장 고유번호(B7=_2)다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

CHEM = ["MgO", "SiO2", "CaO", "Fe2O3", "Al2O3", "IgLoss"]
PHYS = ["bulk_density", "porosity", "absorption"]
ATTRS = CHEM + PHYS
ATTR_LABEL = {
    "MgO": "MgO", "SiO2": "SiO2", "CaO": "CaO", "Fe2O3": "Fe2O3", "Al2O3": "Al2O3", "IgLoss": "IgLoss",
    "bulk_density": "부피비중", "porosity": "기공율", "absorption": "흡수율",
}
# 자재코드 → BOM 입도 키
SIZE_MAP = {"TCFMG_5-3": "5-3", "TCFMG_3-1": "3-1", "TCFMG_1-": "1-", "TCFMG_M": "M"}


def text(v):
    return "" if v is None else str(v).strip()


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_date(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    s = text(v)
    if not s:
        return ""
    try:
        return datetime.fromisoformat(s).strftime("%Y-%m-%d")
    except ValueError:
        return s[:10]


def load_records(cfg):
    schema = core_config.load_schema("material_cfmg")
    tables = core_sources.load_source(core_config.source_files(cfg, "material_cfmg"), schema, log=lambda m: None)
    col = {}
    rows = []
    invalid = Counter()
    for table in tables:
        if not col:
            for role in schema["roles"]:
                if table.has_role(role):
                    col[role] = table.index(role)
        for _excel_row, row in table.iter_rows():
            lot = text(row[col["lot"]])
            size = text(row[col["size"]])
            if not lot or size not in SIZE_MAP:
                invalid["로트·입도"] += 1
                continue
            rec = {
                "lot": lot, "size": size, "bom": SIZE_MAP[size],
                "sample_date": as_date(row[col["sample_date"]]),
                "supplier": text(row[col["supplier"]]),
                "pass_fail": text(row[col["pass_fail"]]),
            }
            for a in ATTRS:
                rec[a] = number(row[col[a]]) if a in col else None
            rows.append(rec)
    return rows, invalid


def aggregate(records):
    """원료 로트+입도 단위: 검사번호 서브샘플 평균."""
    groups = defaultdict(list)
    for rec in records:
        groups[(rec["lot"], rec["size"])].append(rec)

    lot_quality = []
    for (lot, size), group in sorted(groups.items()):
        dates = sorted(d for d in (r["sample_date"] for r in group) if d)
        suppliers = sorted({r["supplier"] for r in group if r["supplier"]})
        row = {
            "원료LotNo": lot, "자재코드": size, "BOM입도": SIZE_MAP[size],
            "채취일": dates[0] if dates else "",
            "공급사": " | ".join(suppliers),
            "검사행수": len(group),
        }
        for a in ATTRS:
            vals = [r[a] for r in group if r[a] is not None]
            row[ATTR_LABEL[a]] = float(np.mean(vals)) if vals else None
        lot_quality.append(row)
    return lot_quality


def main():
    parser = argparse.ArgumentParser(description="CFMG 원료 로트 성적 집계")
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
               "sources": {"material_cfmg": "0_원료_*.xlsx"}}

    records, invalid = load_records(cfg)
    lot_quality = aggregate(records)

    size_dates = defaultdict(list)
    for r in lot_quality:
        size_dates[r["BOM입도"]].append(r["채취일"])
    coverage = {g: {"로트수": len(v), "채취일_범위": [min(x for x in v if x), max(x for x in v if x)]}
                for g, v in sorted(size_dates.items()) if any(v)}

    data = {
        "lot_quality_headers": ["원료LotNo", "자재코드", "BOM입도", "채취일", "공급사", "검사행수"]
                               + [ATTR_LABEL[a] for a in ATTRS],
        "lot_quality": [[r[h] for h in (["원료LotNo", "자재코드", "BOM입도", "채취일", "공급사", "검사행수"]
                                        + [ATTR_LABEL[a] for a in ATTRS])] for r in lot_quality],
        "attrs": [ATTR_LABEL[a] for a in ATTRS],
        "chem_attrs": [ATTR_LABEL[a] for a in CHEM],
        "phys_attrs": [ATTR_LABEL[a] for a in PHYS],
        "bom_weights": {"5-3": 0.15, "3-1": 0.30, "1-": 0.30, "M": 0.03},
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 키", "원료 Lot No + 자재코드(입도). 검사번호 서브샘플은 로트 단위 평균"],
            ["입도", "TCFMG_5-3→5~3mm, TCFMG_3-1→3~1mm, TCFMG_1-→1mm이하, TCFMG_M→Mill 미분. 품질 등급이 아니다 — 체분석으로 확인(MgO 97.57~97.77% 동일, 공급사 동일)"],
            ["생산 로트 연결", "① 원료 Lot No 실연결(사용자재에 기재된 2025-11~) ② 없으면 혼련 시각 t 기준 창 [t-45일, t-0) 입도별 평균. 창은 실측 중앙 16.0일·P95 44.7일에 맞춤(적중 95.1%)"],
            ["대표값", "Σ(BOM비율 × 입도평균), 비율=5-3:0.15·3-1:0.30·1-:0.30·M:0.03. 흑연(0.19) 몫은 품질 미상 → 미정규화(합 0.78). '배합 기여분'"],
            ["항목", "화학(MgO·SiO2·CaO·Fe2O3·Al2O3·IgLoss) + 물리(부피비중·기공율·흡수율). 수분·C/S(7%만) 제외. PSD(입도) 제외"],
            ["미공유", "흑연·바인더·산화방지제 품질 미공유 → 미수집 유지"],
        ],
        "scope": {
            "raw_rows": len(records),
            "invalid": dict(invalid),
            "lot_size_keys": len(lot_quality),
            "unique_lots": len({r["원료LotNo"] for r in lot_quality}),
            "size_coverage": coverage,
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
