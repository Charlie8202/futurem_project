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


# ---------------------------------------------------------------- 고객사 판정 (2026-11-30 사용자 결정)
# 사내 판정(판정_<항목>) = 로트에 연결된 시료 전체(고객제출 · TEST · 비고 로트 · 비고 의뢰번호 · 연속추정)의 최악값 — 주 분석.
# 고객사 판정(고객판정_<항목>) = 생산 LotNo 칸에 로트가 적힌 시료 중 TEST · 실로 TEST 가 아닌 시료(제품검사 산출물 「고객제출」=Y)만.
#   1차 부적합 뒤 재검사가 있으면 **마지막 1차 부적합 뒤의 의뢰들만** 본다(재검사가 규격을 만족하면 합격 출고).
#   재검사가 아닌데 의뢰가 여러 건이면(집중 품질 분석) 그 의뢰들 모두의 최악값.
CUSTOMER_ITEMS = ["부피비중", "기공률", "압축강도", "열간곡강도", "MgO", "T.C", "Al2O3", "SiO2"]
FIRST_FAIL = "1차 부적합"


def customer_columns() -> list[str]:
    return [f"고객판정_{it}" for it in CUSTOMER_ITEMS] + ["고객판정_종합", "고객판정_근거의뢰", "고객판정_재검사"]


def customer_verdicts(pi) -> dict:
    """제품검사 산출물 → {(로트, 제품, shape): {열: 값}}. 고객제출 시료가 없는 로트는 없음(빈 칸)."""
    if not pi:
        return {}
    h = {n: i for i, n in enumerate(pi["headers"])}
    if "고객제출" not in h:
        return {}
    reqs = defaultdict(lambda: defaultdict(list))   # key → 의뢰(의뢰번호) → 시료 행
    for r in pi["samples"]:
        if r[h["고객제출"]] != "Y" or not r[h["로트번호"]]:
            continue
        key = (r[h["로트번호"]], r[h["제품"]], r[h["표준shape"]])
        reqs[key][r[h["의뢰번호"]]].append(r)
    out = {}
    for key, by_req in reqs.items():
        # 의뢰 순서 = 의뢰일시 → 의뢰번호(같은 시각이면). 글자 비교 — 'YYYY-MM-DD HH:MM:SS' 꼴
        order = sorted(by_req, key=lambda q: (str(by_req[q][0][h["의뢰일시"]] or ""), q))
        fails = [i for i, q in enumerate(order) if by_req[q][0][h["검사유형"]] == FIRST_FAIL]
        retest = bool(fails) and fails[-1] < len(order) - 1
        use = order[fails[-1] + 1:] if retest else order
        rows = [r for q in use for r in by_req[q]]
        rec = {}
        worst = "적합"
        any_judged = False
        for it in CUSTOMER_ITEMS:
            vs = [r[h[f"{it}_판정"]] for r in rows]
            v = "이탈" if "이탈" in vs else "적합" if "적합" in vs else "미상"
            rec[f"고객판정_{it}"] = v
            if v != "미상":
                any_judged = True
            if v == "이탈":
                worst = "이탈"
        rec["고객판정_종합"] = worst if any_judged else "미상"
        rec["고객판정_근거의뢰"] = " | ".join(use)
        rec["고객판정_재검사"] = "Y" if retest else ""
        out[key] = rec
    return out


def apply_customer(record: dict, cust: dict) -> None:
    rec = cust.get((record["로트번호"], record["제품"], record["표준shape"]))
    for c in customer_columns():
        record[c] = rec.get(c) if rec else None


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
        # 로트 적용 규격은 확실히 연결된 시료로만 정한다 — 연속추정 시료는 판정(값)에는 들어가도 규격 출처는 되지 않는다
        if "로트연결" in h and r[h["로트연결"]] == "연속추정":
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


# 혼련물 입도 관리점 — MES 규격 행(입도 All 위 행) 일원화(2026-12-01 사용자 결정). 소지비중은 MES 규격 행이 없어 quality_specs 그대로
PSD_FIELDS = {"혼련입도_2.80mm이상_평균", "혼련입도_1.00mm이상_평균", "혼련입도_0.300mm이하_평균"}


def psd_specs_by_lot(kp):
    """입도 집계 산출물의 mes_specs → {(로트, 제품): {Dataset 항목: {(하한, 상한)}}}."""
    if not kp or not kp.get("mes_specs"):
        return {}
    h = {n: i for i, n in enumerate(kp["mes_spec_headers"])}
    out = defaultdict(lambda: defaultdict(set))
    for r in kp["mes_specs"]:
        out[(r[h["로트번호"]], r[h["제품"]])][r[h["관리점"]] + "_평균"].add((r[h["하한"]], r[h["상한"]]))
    return out


def apply(record: dict, spec_doc: dict, insp: dict, psd: dict | None = None) -> None:
    """record(Dataset 한 행)에 적용 규격 · 판정 열을 채운다(제자리)."""
    key = (record["로트번호"], record["제품"], record["표준shape"])
    qs = core_products.resolve_specs(spec_doc, record["제품"] or "")
    # 제품이 빈칸(분석 대상 밖 재질 — 예 MY-H43, 12-07 결정으로 넣지 않음)인 행에는 MES 규격 · 판정을 붙이지 않는다
    # (B4 2026-12-11 사용자 결정 (가) — 독립 검증과 같은 규칙. 시료의 제품도 빈칸이라 (로트, '', '') 열쇠로 붙던 것)
    mes = insp.get(key, {}) if record["제품"] else {}
    pmes = (psd or {}).get((record["로트번호"], record["제품"]), {}) if record["제품"] else {}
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
        elif field in PSD_FIELDS and pmes.get(field):
            cands = pmes[field]
            if len(cands) == 1:
                lo, hi = next(iter(cands))
                src = "MES 규격행"
            else:
                src = "규격혼재"
        elif field in PSD_FIELDS and psd:
            # 입도 MES 규격 행이 있는 실행인데 이 로트에는 없다(입도 미연결) — quality_specs 로 메우지 않는다(일원화)
            src = "규격없음"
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
