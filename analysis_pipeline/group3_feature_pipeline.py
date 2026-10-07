"""Group 3 성형 검사실적 → 로트 + 표준shape 단위 특성.

- 소지비중(Green Density), 소지부피, 단중: 평균·표준편차·최소·중앙값·P95·최대·유효행수
- 성형 시점 공장 온도·습도 (기록값, MEASURED): 평균·최소·최대·유효행수
- 평가(합격/불합격): 검사 기록 건수·비율 (불량률 아님)
- 채취일시: 최초·최종
집계 키: 생산 LotNo. + 제품 + 표준shape (자재코드 <제품>_<shape>).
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

MEASURE_ROLES = {
    "소지비중": "green_density",
    "소지부피": "green_volume",
    "단중": "unit_weight",
}
ENV_ROLES = {
    "공장온도": "temp",
    "공장습도": "humidity",
    "혼련물온도": "mix_temp",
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
    """[유효행수, 평균, 표준편차, 최소, 중앙값, P95, 최대]"""
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    if arr.size == 0:
        return [0, None, None, None, None, None, None]
    return [
        int(arr.size), float(arr.mean()),
        float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
        float(arr.min()), float(np.median(arr)),
        float(np.percentile(arr, 95)), float(arr.max()),
    ]


def env_block(values):
    """[유효행수, 평균, 최소, 최대]"""
    arr = np.asarray([v for v in values if v is not None], dtype=float)
    if arr.size == 0:
        return [0, None, None, None]
    return [int(arr.size), float(arr.mean()), float(arr.min()), float(arr.max())]


def load_group3(cfg):
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema, log=lambda m: None)
    col = {}
    records = []
    invalid = Counter()
    for table in tables:
        if not col:
            for role in schema["roles"]:
                if table.has_role(role):
                    col[role] = table.index(role)
        for excel_row, row in table.iter_rows():
            lot = text(row[col["lot"]])
            if not LOT_PATTERN.fullmatch(lot):
                invalid["로트형식"] += 1
                continue
            material = text(row[col["material"]])
            product, shape = core_products.split_material(cfg, material)
            if not shape:
                invalid["shape없음"] += 1
            records.append({
                "file": table.file, "excel_row": excel_row, "lot": lot,
                "material": material, "product": product, "shape": shape,
                # 성형기·공장: 이 원본에는 B5·B6·B7 이 함께 들어 있다(B7 은 약 40%).
                # 로트가 공장 간에 섞이지는 않으므로 로트 단위 집계는 안전하다.
                "molder": text(row[col["molder"]]) if "molder" in col else "",
                "plant": core_products.plant_of(text(row[col["molder"]])) if "molder" in col else "",
                "green_density": number(row[col["green_density"]]),
                "green_volume": number(row[col["green_volume"]]),
                "unit_weight": number(row[col["unit_weight"]]),
                "temp": number(row[col["temp"]]),
                "humidity": number(row[col["humidity"]]),
                "mix_temp": number(row[col["mix_temp"]]),
                "evaluation": text(row[col["evaluation"]]),
                "inspect_type": text(row[col["inspect_type"]]),
                "round": number(row[col["round"]]),
                "sample_time": as_dt(row[col["sample_time"]]),
                "req_time": as_dt(row[col["req_time"]]),
                "recipe_code": text(row[col["recipe_code"]]),
            })
    return records, invalid


def aggregate(records):
    groups = defaultdict(list)
    for rec in records:
        groups[(rec["lot"], rec["product"], rec["shape"])].append(rec)

    summary, measures = [], []
    for (lot, product, shape), group in sorted(groups.items()):
        group.sort(key=lambda r: (r["sample_time"] or datetime.min, r["excel_row"]))
        evals = Counter(r["evaluation"] for r in group)
        pass_n = evals.get("합격", 0)
        fail_n = evals.get("불합격", 0)
        gd = stat_block([r["green_density"] for r in group])
        gv = stat_block([r["green_volume"] for r in group])
        uw = stat_block([r["unit_weight"] for r in group])
        temp = env_block([r["temp"] for r in group])
        hum = env_block([r["humidity"] for r in group])
        mixt = env_block([r["mix_temp"] for r in group])
        samples = [r["sample_time"] for r in group if r["sample_time"]]
        rounds = [r["round"] for r in group if r["round"] is not None]
        plants = sorted({r["plant"] for r in group if r.get("plant")})
        molders = sorted({r["molder"] for r in group if r.get("molder")})
        summary.append([
            lot, product, shape,
            " | ".join(plants) if plants else "",
            " | ".join(molders) if molders else "",
            " | ".join(sorted({r["material"] for r in group})),
            " | ".join(sorted({r["recipe_code"] for r in group if r["recipe_code"]})),
            len(group), pass_n, fail_n,
            round(fail_n / len(group), 6) if group else None,
            " | ".join(f"{k}:{c}" for k, c in sorted(evals.items())),
            " | ".join(sorted({r["inspect_type"] for r in group if r["inspect_type"]})),
            int(max(rounds)) if rounds else 0, len({r["round"] for r in group if r["round"] is not None}),
            gd[0], gd[1], gd[2], gd[3], gd[4], gd[5], gd[6],
            gv[1], uw[1],
            temp[0], temp[1], temp[2], temp[3],
            hum[0], hum[1], hum[2], hum[3],
            mixt[1],
            fmt(min(samples)) if samples else "",
            fmt(max(samples)) if samples else "",
        ])
        for label, role in MEASURE_ROLES.items():
            block = stat_block([r[role] for r in group])
            measures.append([lot, product, shape, label] + block)
    return summary, measures


def main():
    parser = argparse.ArgumentParser(description="Group 3 성형 검사 로트·shape 특성")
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
               "sources": {"group3": "3_*.xlsx"}}

    records, invalid = load_group3(cfg)
    summary, measures = aggregate(records)

    data = {
        "summary_headers": [
            "로트번호", "제품", "표준shape", "공장", "성형기", "G3자재코드", "G3배합코드",
            "G3검사행수", "합격건수", "불합격건수", "불합격비율", "평가_건수", "검사유형",
            "최대차수", "차수종류수",
            "소지비중_유효행수", "소지비중_평균", "소지비중_표준편차", "소지비중_최소",
            "소지비중_중앙값", "소지비중_P95", "소지비중_최대",
            "소지부피_평균", "단중_평균",
            "공장온도_유효행수", "공장온도_평균", "공장온도_최소", "공장온도_최대",
            "공장습도_유효행수", "공장습도_평균", "공장습도_최소", "공장습도_최대",
            "혼련물온도_평균",
            "G3최초채취", "G3최종채취",
        ],
        "summary": summary,
        "measure_headers": ["로트번호", "제품", "표준shape", "측정항목", "유효행수", "평균", "표준편차", "최소", "중앙값", "P95", "최대"],
        "measures": measures,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 키", "생산 LotNo. + 제품 + 표준shape (자재코드 <제품>_<shape>)"],
            ["공장", "성형기명 앞머리(B5·B6·B7)로 판별. 이 원본에는 3개 공장이 함께 들어 있다(B7 약 40%). 한 로트가 두 공장에 걸친 사례는 없어 로트 단위 집계는 안전하다. 규격은 공장별로 다르지 않다(2026-10-07 사용자 확인)"],
            ["소지비중", "Green Density. 원본 값 보존, 평균·표준편차·최소·중앙값·P95·최대"],
            ["공장 온도·습도", "성형 시점 기록값(MEASURED). 결측 시 통합 단계에서 기상청 값으로 보완"],
            ["평가", "불량률로 해석하지 않고 검사 기록 건수·비율(합격/불합격)로 표시"],
            ["상하 구분", "이 데이터는 전부 '무' (상/하 분리 없음)"],
        ],
        "scope": {
            "valid_rows": len(records),
            "lot_shape_keys": len(summary),
            "unique_lots": len({r["lot"] for r in records}),
            "unique_shapes": len({r["shape"] for r in records}),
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
