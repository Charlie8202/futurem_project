"""로트 적용 규격 · 로트 판정 (2026-11-30 사용자 승인 — 규격 출처를 MES 규격 행으로 일원화).

로트의 판정을 Dataset 을 만들 때 한 번만 내고, 조기경보 · 대시보드 · 규격 적합 분석은 그 열을 그대로 쓴다
(판정 기준이 한 곳에만 있게 — 예전에는 세 곳이 quality_specs 를 따로 읽어 판정했다).

적용 규격 (로트+제품+표준shape 마다, 항목마다)
- 제품검사 항목(부피비중 · 기공률 · 압축강도 · 열간곡강도 · MgO · T.C · Al2O3 · SiO2):
  그 로트에 연결된 제품검사 시료의 **MES 규격 행**(product_inspection 산출물). 시료끼리 규격이 다르면 「규격혼재」 —
  판정하지 않는다(어느 규격인지 정하지 않는다). 규격 행이 있는 시료가 없으면(커밋본 G4 만 있는 로트)
  quality_specs(임시) — 2023-08~2026-07 검사 All 수령 전까지.
- 소지비중 · 혼련물 입도: MES 제품검사 규격 행에 없다 → quality_specs 그대로.

판정 = 대시보드 규칙 그대로 — 물성 3개(부피비중 · 기공률 · 압축강도)는 최악값(min 규격은 최솟값, max 규격은 최댓값),
그 밖은 평균. 값 없음 → 미상, 규격 없음 → 미상(규격없음).
"""
from __future__ import annotations

from collections import defaultdict

from analysis_pipeline.core import products as core_products

# Dataset 항목 → 제품검사 산출물 항목 (None = MES 제품검사 규격 행에 없는 항목 → quality_specs)
SPEC_FIELDS = {
    "부피비중_평균": "부피비중", "기공률_평균": "기공률", "압축강도_평균": "압축강도",
    "열간곡강도_평균": "열간곡강도", "제품_MgO_평균": "MgO", "제품_TC_평균": "T.C",
    "제품_Al2O3_평균": "Al2O3", "제품_SiO2_평균": "SiO2",
    "소지비중_평균": None, "혼련입도_2.80mm이상_평균": None,
    "혼련입도_1.00mm이상_평균": None, "혼련입도_0.300mm이하_평균": None,
}
WORST_COLS = {
    "부피비중_평균": ("부피비중_최소", "부피비중_최대"),
    "기공률_평균": ("기공률_최소", "기공률_최대"),
    "압축강도_평균": ("압축강도_최소", "압축강도_최대"),
}


def short(field: str) -> str:
    return field.replace("_평균", "")


def spec_columns() -> list[str]:
    """Dataset 에 더하는 열 — 항목마다 규격하한 · 규격상한 · 규격출처 · 판정."""
    cols = []
    for f in SPEC_FIELDS:
        s = short(f)
        cols += [f"규격_{s}_하한", f"규격_{s}_상한", f"규격_{s}_출처", f"판정_{s}"]
    return cols


def inspection_specs_by_lot(pi):
    """제품검사 산출물 → {(로트, 제품, shape): {항목: {(하한, 상한), …}}} — MES 규격 행 시료만."""
    if not pi:
        return {}
    h = {n: i for i, n in enumerate(pi["headers"])}
    out = defaultdict(lambda: defaultdict(set))
    for r in pi["samples"]:
        if r[h["판정근거"]] != "MES 규격행" or not r[h["로트번호"]]:
            continue
        key = (r[h["로트번호"]], r[h["제품"]], r[h["표준shape"]])
        for item in set(v for v in SPEC_FIELDS.values() if v):
            lo, hi = r[h[f"{item}_하한"]], r[h[f"{item}_상한"]]
            if lo is None and hi is None:
                continue
            out[key][item].add((lo, hi))
    return out


def _verdict(v, lo, hi) -> str:
    if v is None:
        return "미상"
    if lo is not None and v < lo:
        return "이탈"
    if hi is not None and v > hi:
        return "이탈"
    return "적합"


def apply(record: dict, spec_doc: dict, insp: dict) -> None:
    """record(Dataset 한 행)에 적용 규격 · 판정 열을 채운다(제자리)."""
    key = (record["로트번호"], record["제품"], record["표준shape"])
    qs = core_products.resolve_specs(spec_doc, record["제품"] or "")
    mes = insp.get(key, {})
    for field, item in SPEC_FIELDS.items():
        s = short(field)
        lo = hi = None
        src = "규격없음"
        if item and mes.get(item):
            cands = mes[item]
            if len(cands) == 1:
                lo, hi = next(iter(cands))
                src = "MES 규격행"
            else:
                src = "규격혼재"
        elif item and record.get("G4연결") == "Y" and field in qs:
            lo, hi = qs[field].get("min"), qs[field].get("max")
            src = "quality_specs(임시)"
        elif not item and field in qs:
            lo, hi = qs[field].get("min"), qs[field].get("max")
            src = "quality_specs"
        record[f"규격_{s}_하한"], record[f"규격_{s}_상한"], record[f"규격_{s}_출처"] = lo, hi, src
        if lo is None and hi is None:
            record[f"판정_{s}"] = "미상"
            continue
        cols = WORST_COLS.get(field)
        if cols:
            vmin, vmax = record.get(cols[0]), record.get(cols[1])
            if vmin is None and vmax is None:
                record[f"판정_{s}"] = "미상"
            elif (lo is not None and vmin is not None and vmin < lo) or (hi is not None and vmax is not None and vmax > hi):
                record[f"판정_{s}"] = "이탈"
            else:
                record[f"판정_{s}"] = "적합"
        else:
            record[f"판정_{s}"] = _verdict(record.get(field), lo, hi)
