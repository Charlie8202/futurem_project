"""층 1(G1·G2·G3·G4·기상) 로트 집계 결과 → 로트+제품+표준shape 통합 Dataset (층 2).

- 키: 로트번호 + 제품 + 표준shape (universe = G2·G3·G4 키의 합집합)
- G1(혼련)은 로트 단위로 합쳐 그 로트의 각 shape 행에 반영
- 공장 온·습도: 기상청 값만(2026-11-25 사용자 결정). 성형 시각(G2) 기준, 없으면 G3 채취일시 기준. G3·G4 기록값은 쓰지 않는다
- Traceability 상태 / data_source / 데이터 품질 점수
- config.period / config.product_filter 적용

사용:
  python -m analysis_pipeline.build_lot_dataset --config analysis_pipeline/config.json \
      --group1-json ... --group2-json ... --group3-json ... --group4-json ... \
      --weather-json ... --common-lots-xlsx <선택> --output-json ...
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

UNCOLLECTED = ["원료투입온도", "흑연·바인더·산화방지제품질",
               "원료 로트 직접 연결(MES 투입 이력 없음 — 시간창으로 근사)"]

# 혼련물 입도 5개 관리점 → Dataset 컬럼 접두어 (knead_psd_feature_pipeline 과 일치)
PSD_PREFIXES = [
    "혼련입도_3.35mm이상", "혼련입도_2.80mm이상", "혼련입도_1.00mm이상",
    "혼련입도_0.300mm이하", "혼련입도_0.075mm이하",
]

# 원료(CFMG) 대표값 — 혼련 시각 이전 창 [t-45일, t-0), BOM 가중(미정규화)
#
# 2026-10-27 창 교정 (90/30 → 45/0). 사용자재 원본에 기재된 원료 Lot No 로
# 입고검사와 실연결해 시간차를 실측한 결과:
#   중앙 16.0일 · 평균 18.6일 · P5 4.9일 · P95 44.7일 · 최대 79.9일 (n=13,321)
#   음수 0.0% (혼련이 채취보다 먼저인 경우 없음) · 90일 이상 0.0%
# 구 창 [t-90, t-30) 적중률은 10.3% 였다 — 실제 원료의 89.7% 가 30일 안에
# 투입되는데 모델은 30~90일 전 성적을 보고 있었다. 즉 구 변수는 그 로트가
# 실제로 쓴 원료와 거의 무관했다.
# 창 후보 적중률: [t-30,0) 89.7% · [t-45,0) 95.1% · [t-60,0) 97.5% · [t-90,0) 100%
# → 적중 95% 를 넘기는 가장 좁은 창으로 45일을 택했다. 넓히면 적중은 오르지만
#   창이 길어져 '로트 특성' 이 아니라 '날짜 특성' 이 되는 기존 문제가 커진다.
MAT_WINDOW_BACK = 45
MAT_WINDOW_GAP = 0
MAT_BOM = {"5-3": 0.15, "3-1": 0.30, "1-": 0.30, "M": 0.03}
MAT_CHEM = ["MgO", "SiO2", "CaO", "Fe2O3", "Al2O3", "IgLoss"]
MAT_PHYS = ["부피비중", "기공율", "흡수율"]
MAT_ATTRS = MAT_CHEM + MAT_PHYS

# 건조로 — 성형종료 기준 [t, t+24h] 창, 6개 존
DRY_HOURS = 24
DRY_ZONES = ["TI01", "TI02", "TI03", "TI04", "TI05", "TI06"]

# 배합코드 → 바인더 유형 (schemas/binder_type.json 매핑). 배합 필드는 " | " 로 여러 코드가
# 결합될 수 있어 토큰별로 분류한 뒤 합친다.
RECIPE_ALIASES = {("M-25FR", "96"): "9"}  # 입력 오타 (2026-09-10 사용자 확인) — M-25FR 만(12-09 — M-25F 에는 배합 96 이 실제로 있다)


def load_binder_map(cfg):
    """config.sources.binder_type 파일들 → {제품: {배합코드: 바인더유형}}. 없으면 {}.

    같은 배합코드가 제품에 따라 유형이 다르다(예: 2T2 는 M-25FR 일액형, MY-H53 이액형).
    따라서 제품별로 분리해 담고, 재질코드 열이 없는 파일은 config.products 의 첫 제품으로 본다.
    """
    if "binder_type" not in cfg.get("sources", {}):
        return {}
    files = core_config.source_files(cfg, "binder_type")
    if not files:
        return {}
    schema = core_config.load_schema("binder_type")
    default_product = next(iter(core_products.product_table(cfg)), "")
    out: dict = {}
    for path in files:
        table = core_sources.load_xlsx(path, schema, log=lambda m: None)
        ri, bi = table.index("recipe_code"), table.index("binder_type")
        pi = table.index("product") if table.has_role("product") else None
        for _, row in table.iter_rows():
            code = core_sources.norm(row[ri])
            btype = core_sources.norm(row[bi])
            product = core_sources.norm(row[pi]) if pi is not None else ""
            if not product:
                product = default_product
            if code and btype:
                out.setdefault(product, {})[code] = btype
    return out


def classify_binder(recipe, bmap, product=""):
    """배합 문자열(" | " 결합 가능) → 일액형 / 이액형 / 혼재 / 미상 / 미매핑.

    매핑은 제품별로 조회한다(배합코드가 제품 간 중복되며 유형이 다를 수 있다).
    """
    r = (recipe or "").strip()
    if not r:
        return "미상"
    if not bmap:
        return ""
    table = bmap.get(product)
    if table is None:
        return "미매핑"
    toks = [RECIPE_ALIASES.get((product, t.strip()), t.strip()) for t in r.split("|") if t.strip()]
    types = {table.get(t) for t in toks}
    if None in types:
        return "미매핑"
    if types == {"일액형"}:
        return "일액형"
    if types == {"이액형"}:
        return "이액형"
    return "혼재"


from analysis_pipeline.core import lot_specs as core_lot_specs  # noqa: E402
from analysis_pipeline.material_usage_pipeline import FAMILIES as _MU_FAMILIES, GROUPS as _MU_GROUPS, \
    INBOUND_ATTRS as _MU_ATTRS, INBOUND_LABEL as _MU_LABEL  # noqa: E402

# 사용자재 로트 산출물에서 Dataset 으로 옮기는 열 (2026-11-25 사용자 승인 (가))
USAGE_COLS = ([f"원료_{g}_비율" for g in _MU_GROUPS] + ["원료_미분류_비율", "원료_합계비율", "원료_Lot추적_비율", "시험원료_사용"]
              + [f"원료실투입_{f}_{x}" for f in _MU_FAMILIES
                 for x in ["연결중량비율"] + [_MU_LABEL[a] for a in _MU_ATTRS]])


def usage_by_lot(mu):
    """material_usage.json 의 lots → {로트: {열: 값}}. 1c 사용자재가 있는 로트만."""
    if not mu or not mu.get("lot_headers"):
        return {}
    h = {n: i for i, n in enumerate(mu["lot_headers"])}
    return {str(r[h["로트번호"]]): {c: r[h[c]] for c in USAGE_COLS if c in h} for r in mu["lots"]}


def binder_by_lot(mu):
    """material_usage.json 의 binder_lots → {(로트, 제품): 판정 dict}. 없으면 {}.

    바인더유형은 1c 사용자재의 실제 투입 자재로 판정한 값을 먼저 쓰고(2026-11-24 사용자 승인),
    1c 에 그 로트가 없을 때만 배합코드 매핑으로 판정한다.
    """
    if not mu or not mu.get("binder_headers"):
        return {}
    h = {n: i for i, n in enumerate(mu["binder_headers"])}
    out = {}
    for r in mu["binder_lots"]:
        out[(str(r[h["로트번호"]]), str(r[h["제품"]]))] = {
            "kind": r[h["바인더유형_실투입"]], "ratio": r[h["이액형_배치비율"]]}
    return out


def as_dt(v):
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def idx(headers):
    return {name: i for i, name in enumerate(headers)}


def wmean(pairs):
    """[(값, 가중치)] → 가중평균. 값 None 은 제외. 전부 None 이면 None."""
    num = den = 0.0
    for value, weight in pairs:
        if value is None or weight in (None, 0):
            continue
        num += float(value) * float(weight)
        den += float(weight)
    return num / den if den else None


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 층 1 → 로트/로트+shape 딕셔너리
# ---------------------------------------------------------------------------

# G1 stats 블록에서 로트 단위로 가져올 추가 수치항목 → Dataset 컬럼명
G1_STAT_EXTRA = [
    # 바인더온도_평균 은 이름과 달리 센서 (1) 값이다 — 모델 입력이라 정의를 바꾸지 않는다(2026-11-05).
    # 조건 관리범위 권고(≥40)는 2026-11-09 철회(process_ranges.json withdrawn). (2)·(1·2)평균은 별도 열로 낸다.
    ("바인더온도__1", "바인더온도_평균"),
    ("바인더온도__2", "바인더온도2_평균"),
    ("바인더온도__평균(1·2)", "바인더온도12_평균"),
    ("원료투입(초)__소요시간", "원료투입_소요시간_평균"),
    ("액상투입(초)__소요시간", "액상투입_소요시간_평균"),
]


def _g1_stats_by_lot(g1):
    """G1 stats 블록(로트+설비+수치항목) → {로트: {컬럼: 유효행수 가중평균}}."""
    if "stats" not in g1:
        return {}
    h = idx(g1["stat_headers"])
    want = {src: col for src, col in G1_STAT_EXTRA}
    acc: dict = {}
    for row in g1["stats"]:
        src = row[h["수치항목"]]
        if src not in want:
            continue
        lot = row[h["로트번호"]]
        acc.setdefault(lot, {}).setdefault(want[src], []).append(
            (row[h["평균"]], row[h["유효행수"]] or 0))
    return {lot: {col: wmean(pairs) for col, pairs in cols.items()} for lot, cols in acc.items()}


# 혼련기 — 설비명 'B7 혼련 #4 Mixer Erichi' 에서 번호만. 대시보드 분리·필터용(2026-11-04).
def mixer_label(equipment):
    eq = str(equipment or "")
    if "#" in eq:
        tail = eq.split("#", 1)[1].strip()
        num = "".join(ch for ch in tail.split()[0] if ch.isdigit()) if tail else ""
        if num:
            return f"#{num}"
    return "미상"


# 열풍로 온도를 계측하는 혼련기. #1·#2 는 2023-08~2026-08 전 행이 0 이다(15,040행 실측).
HOT_AIR_MEASURED = {"#3", "#4"}


def g1_by_lot(g1):
    h = idx(g1["summary_headers"])
    stat_extra = _g1_stats_by_lot(g1)
    out = {}
    for row in g1["summary"]:
        lot = row[h["로트번호"]]
        rows = row[h["원본행수"]]
        entry = out.setdefault(lot, {"설비수": 0, "원본행수": 0, "전용수량": 0.0,
                                     "_temp": [], "_mix": [], "_motor": [], "_hot": [],
                                     "_mixers": set(), "계측실패": 0,
                                     "start": None, "end": None})
        entry["설비수"] = max(entry["설비수"], row[h["로트내혼련설비수"]])
        entry["원본행수"] += rows
        entry["전용수량"] += row[h["전용수량합계"]] or 0.0
        entry["_temp"].append((row[h["혼련물온도_평균"]], rows))
        entry["_mix"].append((row[h["총혼련시간_평균초"]], rows))
        entry["_motor"].append((row[h["Mixer모터전류_평균"]], rows))
        mixer = mixer_label(row[h["혼련설비"]])
        entry["_mixers"].add(mixer)
        # 열풍로 온도는 #3·#4 만 계측한다(#1·#2 는 전 기간 0 — 설비 구성). 0 을 평균에 넣지 않는다.
        if mixer in HOT_AIR_MEASURED:
            entry["_hot"].append((row[h["열풍로온도_평균"]], rows))
        if "혼련물온도_계측실패행수" in h:
            entry["계측실패"] += row[h["혼련물온도_계측실패행수"]] or 0
        s, e = as_dt(row[h["최초혼련시작"]]), as_dt(row[h["최종배출"]])
        if s and (entry["start"] is None or s < entry["start"]):
            entry["start"] = s
        if e and (entry["end"] is None or e > entry["end"]):
            entry["end"] = e
    for lot, entry in out.items():
        entry["혼련물온도_평균"] = wmean(entry.pop("_temp"))
        entry["총혼련시간_평균초"] = wmean(entry.pop("_mix"))
        entry["Mixer모터전류_평균"] = wmean(entry.pop("_motor"))
        hot = entry.pop("_hot")
        entry["열풍로온도_평균"] = wmean(hot) if hot else None
        mixers = sorted(entry.pop("_mixers"))
        entry["혼련기"] = mixers[0] if len(mixers) == 1 else "복수(" + "+".join(mixers) + ")"
        entry["열풍로_상태"] = ("계측" if all(m in HOT_AIR_MEASURED for m in mixers)
                              else "미수집" if not any(m in HOT_AIR_MEASURED for m in mixers)
                              else "일부미수집")
        se = stat_extra.get(lot, {})
        for _src, col in G1_STAT_EXTRA:
            entry[col] = se.get(col)
    return out


def knead_psd_by_lot(kp):
    """혼련물 입도 (로트+제품 단위, 한 키 한 행)."""
    h = idx(kp["summary_headers"])
    out = {}
    for row in kp["summary"]:
        out[(row[h["로트번호"]], row[h["제품"]])] = {name: row[i] for name, i in h.items()}
    return out


def material_cfmg_by_size(mc):
    """입도별 (채취일, {속성:값}) 리스트를 채취일 오름차순으로."""
    h = idx(mc["lot_quality_headers"])
    per = {g: [] for g in MAT_BOM}
    for row in mc["lot_quality"]:
        g = row[h["BOM입도"]]
        d = as_dt(row[h["채취일"]])
        if g not in per or d is None:
            continue
        per[g].append((d, {a: row[h[a]] for a in MAT_ATTRS if a in h},
                       row[h["공급사"]] if "공급사" in h else ""))
    for g in per:
        per[g].sort(key=lambda x: x[0])
    return per


def dry_furnace_plants(dr):
    """건조로 산출물의 설비명 → 공장 코드 집합. 설비명을 못 읽으면 빈 집합(연결 안 함)."""
    names = (dr.get("scope") or {}).get("equipment") or (dr.get("report") or {}).get("equipment") or []
    return {p for p in (core_products.plant_of(n) for n in names) if p}


def dry_furnace_by_hour(dr):
    """건조로 시간별 테이블 → {datetime(정시): {존:온도}}."""
    h = idx(dr["hourly_headers"])
    out = {}
    for row in dr["hourly"]:
        t = as_dt(row[h["일시"]])
        if t is None:
            continue
        out[t.replace(minute=0, second=0, microsecond=0)] = {z: row[h[z]] for z in DRY_ZONES}
    return out


def dry_composite(by_hour, t_in):
    """건조 창 [t_in, t_in+24h] 에서 존별 평균 6개 + 피크 + 전체평균."""
    if t_in is None:
        return None
    from datetime import timedelta
    start = t_in.replace(minute=0, second=0, microsecond=0)
    hours = [start + timedelta(hours=k) for k in range(DRY_HOURS)]
    zone_vals = {z: [] for z in DRY_ZONES}
    matched = 0
    for hh in hours:
        rec = by_hour.get(hh)
        if rec is None:
            continue
        matched += 1
        for z in DRY_ZONES:
            if rec[z] is not None:
                zone_vals[z].append(rec[z])
    if matched == 0:
        return {"창시간수": 0}
    zone_mean = {z: (sum(v) / len(v) if v else None) for z, v in zone_vals.items()}
    present = [m for m in zone_mean.values() if m is not None]
    out = {"창시간수": matched}
    for z in DRY_ZONES:
        out[z] = zone_mean[z]
    out["피크"] = max(present) if present else None
    out["전체"] = (sum(present) / len(present)) if present else None
    return out


def material_composite(by_size, t):
    """혼련 시각 t 의 [t-45일, t-0) 창에서 입도별 평균 → BOM 가중 대표값."""
    if t is None:
        return None
    from datetime import timedelta
    lo, hi = t - timedelta(days=MAT_WINDOW_BACK), t - timedelta(days=MAT_WINDOW_GAP)
    size_means, n_lots, suppliers = {}, 0, set()
    for g, series in by_size.items():
        win = [(attrs, sup) for (d, attrs, sup) in series if lo <= d < hi]
        if not win:
            continue
        n_lots += len(win)
        for _a, sup in win:
            if sup:
                for s in str(sup).split(" | "):
                    suppliers.add(s.strip())
        gm = {}
        for a in MAT_ATTRS:
            vals = [attrs[a] for attrs, _ in win if attrs.get(a) is not None]
            if vals:
                gm[a] = sum(vals) / len(vals)
        size_means[g] = gm
    if not size_means:
        return {"창내입도수": 0, "창내로트수": 0, "공급사수": 0}
    out = {"창내입도수": len(size_means), "창내로트수": n_lots, "공급사수": len(suppliers)}
    for a in MAT_ATTRS:
        acc, wsum = 0.0, 0.0
        for g, gm in size_means.items():
            if a in gm:
                acc += MAT_BOM[g] * gm[a]
                wsum += MAT_BOM[g]
        out[a] = acc if wsum > 0 else None  # 미정규화: 흑연·결측 입도 몫은 빠짐
    return out


def g2_by_lot_shape(g2):
    h = idx(g2["summary_headers"])
    out = {}
    for row in g2["summary"]:
        key = (row[h["로트번호"]], row[h["제품"]], row[h["표준shape"]])
        n = row[h["G2_전체행수"]]
        vn = row[h["G2_통계사용행수"]]
        e = out.setdefault(key, {
            "설비코드": set(), "원본코드": set(), "전체행수": 0, "통계행수": 0, "전체0행수": 0,
            "조정품행수": 0,
            "NG수": 0, "재질": set(), "start": None, "end": None,
            "_hp": [], "_vac": [], "_dim": [], "_fill": [], "_ftime": [],
        })
        e["설비코드"].add(str(row[h["설비코드"]]))
        e["원본코드"].add(row[h["G2_원본코드"]])
        e["재질"].add(row[h["제품"]])
        e["전체행수"] += n
        e["통계행수"] += vn
        e["전체0행수"] += row[h["전체0행수"]]
        e["조정품행수"] += row[h["조정품행수"]]
        e["NG수"] += row[h["NG구분기록수"]]
        s, en = as_dt(row[h["생산시작"]]), as_dt(row[h["생산종료"]])
        if s and (e["start"] is None or s < e["start"]):
            e["start"] = s
        if en and (e["end"] is None or en > e["end"]):
            e["end"] = en
        e["_hp"].append((row[h["고압측정_평균"]], vn))
        e["_vac"].append((row[h["진공도_평균"]], vn))
        e["_dim"].append((row[h["성형치수_평균"]], vn))
        e["_fill"].append((row[h["충진깊이_평균"]], vn))
        e["_ftime"].append((row[h["성형시간_평균"]], vn))
    for e in out.values():
        e["고압측정_평균"] = wmean(e.pop("_hp"))
        e["진공도_평균"] = wmean(e.pop("_vac"))
        e["성형치수_평균"] = wmean(e.pop("_dim"))
        e["충진깊이_평균"] = wmean(e.pop("_fill"))
        e["성형시간_평균"] = wmean(e.pop("_ftime"))
        e["NG비율"] = round(e["NG수"] / e["전체행수"], 6) if e["전체행수"] else None
    return out


def g3_by_lot_shape(g3):
    h = idx(g3["summary_headers"])
    return {(r[h["로트번호"]], r[h["제품"]], r[h["표준shape"]]): {h_name: r[i] for h_name, i in h.items()}
            for r in g3["summary"]}


PRODUCT_CHEM = [("MgO", "MgO"), ("T.C", "TC"), ("Al2O3", "Al2O3"),
                ("SiO2", "SiO2"), ("CaO", "CaO"), ("Fe2O3", "Fe2O3")]  # 실측 데이터 있는 6개


def g4_chem_by_lot_shape(g4):
    """G4 성분 블록 → {(로트,shape): {제품_컬럼명: 평균}}. 실측 있는 6개 성분."""
    ch = g4.get("chem")
    if not ch:
        return {}
    h = idx(g4["chem_headers"])
    want = {src: col for src, col in PRODUCT_CHEM}
    out: dict = {}
    for row in ch:
        comp = row[h["성분"]]
        if comp not in want:
            continue
        key = (row[h["로트번호"]], row[h["제품"]], row[h["표준shape"]])
        e = out.setdefault(key, {"_n": 0})
        mean = row[h["평균"]]
        if mean is not None:
            e[f"제품_{want[comp]}_평균"] = mean
            e["_n"] = max(e["_n"], row[h["유효행수"]] or 0)
    return out


def g4_by_lot_shape(g4):
    h = idx(g4["summary_headers"])
    return {(r[h["로트번호"]], r[h["제품"]], r[h["표준shape"]]): {h_name: r[i] for h_name, i in h.items()}
            for r in g4["summary"]}


def weather_g1_by_lot(wx):
    h = idx(wx["g1_weather_headers"])
    out = {}
    for row in wx["g1_weather"]:
        lot = row[h["로트번호"]]
        w = row[h["매칭혼련행수"]]
        e = out.setdefault(lot, {"_t": [], "_h": []})
        e["_t"].append((row[h["temp_평균"]], w))
        e["_h"].append((row[h["humidity_평균"]], w))
    for e in out.values():
        e["기온_평균"] = wmean(e.pop("_t"))
        e["습도_평균"] = wmean(e.pop("_h"))
    return out


def weather_g3_by_lot_shape(wx):
    """G3 채취일시 기준 기상청 값 (성형 시각이 없는 로트의 대체 시각, 2026-11-25)."""
    if "g3_weather_headers" not in wx:
        return {}
    h = idx(wx["g3_weather_headers"])
    out = {}
    for row in wx["g3_weather"]:
        key = (row[h["로트번호"]], row[h["제품"]], row[h["표준shape"]])
        out[key] = {"기온_평균": row[h["temp_평균"]], "습도_평균": row[h["humidity_평균"]],
                    "매칭채취수": row[h["매칭채취수"]]}
    return out


def weather_g2_by_lot_shape(wx):
    h = idx(wx["g2_weather_headers"])
    out = {}
    for row in wx["g2_weather"]:
        key = (row[h["로트번호"]], row[h["제품"]], row[h["표준shape"]])
        w = row[h["매칭성형샷수"]]
        e = out.setdefault(key, {"_t": [], "_h": [], "_tr": [], "_hr": [], "_p": [], "_d": []})
        e["_t"].append((row[h["temp_평균"]], w))
        e["_h"].append((row[h["humidity_평균"]], w))
        e["_tr"].append((row[h["temp_범위"]], w))
        e["_hr"].append((row[h["humidity_범위"]], w))
        e["_p"].append((row[h["precip_평균"]], w))
        e["_d"].append((row[h["dew_point_평균"]], w))
    for e in out.values():
        e["기온_평균"] = wmean(e.pop("_t"))
        e["습도_평균"] = wmean(e.pop("_h"))
        e["기온_범위"] = wmean(e.pop("_tr"))
        e["습도_범위"] = wmean(e.pop("_hr"))
        e["강수_평균"] = wmean(e.pop("_p"))
        e["이슬점_평균"] = wmean(e.pop("_d"))
    return out


# ---------------------------------------------------------------------------
# 품질 점수
# ---------------------------------------------------------------------------

def quality_scores(row_get, links_count, has):
    trace = links_count / 4 * 100

    key_fields = ["혼련물온도_평균", "총혼련시간_평균초", "고압측정_평균", "성형시간_평균",
                  "소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균",
                  "공장온도_종합", "공장습도_종합"]
    present = sum(1 for f in key_fields if row_get(f) is not None)
    completeness = present / len(key_fields) * 100

    consistency = 100.0
    mix_end = as_dt(row_get("혼련최종배출"))
    prod_start = as_dt(row_get("생산시작"))
    prod_end = as_dt(row_get("생산종료"))
    g3_take = as_dt(row_get("G3최초채취"))
    if mix_end and prod_end and mix_end > prod_end:
        consistency -= 15
    if prod_start and g3_take and g3_take < prod_start:
        consistency -= 15
    gd = row_get("소지비중_평균")
    gdm = row_get("소지비중Max_평균")
    if gd is not None and gdm is not None and abs(gd - gdm) > 0.15:
        consistency -= 10
    consistency = max(0.0, consistency)

    def delay_score(take, end):
        if not take or not end:
            return None
        d = (take - end).days
        if d < 0:
            return 40.0
        if d <= 14:
            return 100.0
        if d <= 30:
            return 70.0
        return 40.0

    g4_take = as_dt(row_get("G4최초채취"))
    ds = [s for s in (delay_score(g3_take, prod_end), delay_score(g4_take, prod_end)) if s is not None]
    timeliness = sum(ds) / len(ds) if ds else 50.0

    overall = round((trace + completeness + consistency + timeliness) / 4, 1)
    return {
        "데이터품질점수": overall,
        "품질_Traceability": round(trace, 1),
        "품질_Completeness": round(completeness, 1),
        "품질_Consistency": round(consistency, 1),
        "품질_Timeliness": round(timeliness, 1),
    }


# ---------------------------------------------------------------------------
# 조립
# ---------------------------------------------------------------------------

DATASET_HEADERS = [
    "로트번호", "제품", "통계제외", "분석제외_사유", "공장", "성형기", "표준shape", "재질", "배합", "바인더유형", "바인더유형_근거", "이액형_배치비율",
    "G1연결", "G2연결", "G3연결", "G4연결", "연결그룹수", "연결상태", "4그룹완비",
    "데이터품질점수", "품질_Traceability", "품질_Completeness", "품질_Consistency", "품질_Timeliness",
    # 혼련
    "혼련기", "G1혼련설비수", "G1원본행수", "혼련물온도_평균", "혼련물온도_계측실패행수",
    "열풍로온도_평균", "열풍로_상태", "총혼련시간_평균초", "Mixer모터전류_평균",
    "바인더온도_평균", "바인더온도2_평균", "바인더온도12_평균",
    "원료투입_소요시간_평균", "액상투입_소요시간_평균",
    "혼련전용수량합계", "혼련최초시작", "혼련최종배출",
    # 성형
    "G2전체행수", "G2통계사용행수", "전체0행수", "조정품행수", "생산시작", "생산종료",
    "고압측정_평균", "진공도_평균", "성형치수_평균", "충진깊이_평균", "성형시간_평균",
    "NG구분기록수", "NG구분기록률", "G2설비코드", "G2원본코드",
    # 중간품질
    "G3검사행수", "G3합격건수", "G3불합격건수", "G3불합격비율",
    "소지비중_평균", "소지비중_표준편차", "소지비중_최소", "소지비중_최대", "소지부피_평균", "G3최초채취",
    # 최종품질
    "G4검사행수", "G4합격건수", "G4불합격건수", "G4불합격비율", "G4재검사건수",
    "부피비중_평균", "부피비중_최소", "부피비중_최대",
    "기공률_평균", "기공률_최소", "기공률_최대",
    "압축강도_평균", "압축강도_최소", "압축강도_최대",
    "열간곡강도_평균", "소지비중Max_평균", "건조시간_평균", "G4최초채취",
    # 제품 화학성분 (G4 성분 블록, 실측 있는 6개) — 배합 실적 이상 시 규격 이탈
    "제품화학_유효행수", "제품_MgO_평균", "제품_TC_평균", "제품_Al2O3_평균",
    "제품_SiO2_평균", "제품_CaO_평균", "제품_Fe2O3_평균",
    # 환경
    "성형_기온_평균", "성형_기온_범위", "성형_습도_평균", "성형_습도_범위", "성형_강수_평균", "성형_이슬점_평균",
    "혼련_기온_평균", "혼련_습도_평균",
    "공장온도_종합", "공장습도_종합", "온습도_출처",
    # 혼련물 입도 (PSD) — 생산 LotNo 로 로트에 직접 연결, 각 shape 행에 복제
    "혼련입도연결", "혼련입도_검사행수", "혼련입도_불합격건수", "혼련입도_불합격비율",
    "혼련입도_검사유형", "혼련입도_대표배합", "혼련입도_배합혼재", "혼련입도_설비라인",
    "혼련입도_3.35mm이상_평균", "혼련입도_3.35mm이상_표준편차",
    "혼련입도_2.80mm이상_평균", "혼련입도_2.80mm이상_표준편차",
    "혼련입도_1.00mm이상_평균", "혼련입도_1.00mm이상_표준편차",
    "혼련입도_0.300mm이하_평균", "혼련입도_0.300mm이하_표준편차",
    "혼련입도_0.075mm이하_평균", "혼련입도_0.075mm이하_표준편차",
    # 원료(CFMG) 대표값 — 혼련 시각 이전 [t-90일, t-30일) BOM 가중(미정규화)
    "원료연결", "원료_창내입도수", "원료_창내로트수", "원료_공급사수",
    "원료_MgO_가중", "원료_SiO2_가중", "원료_CaO_가중", "원료_Fe2O3_가중",
    "원료_Al2O3_가중", "원료_IgLoss_가중",
    "원료_부피비중_가중", "원료_기공율_가중", "원료_흡수율_가중",
    # 혼련 사용자재(1c) 원료 투입 비율 · 실투입 원료 물성 (2026-11-25 사용자 승인 — 1c 있는 로트만)
    *USAGE_COLS,
    # 적용 규격 · 판정 (2026-11-30 사용자 승인 — 제품검사 항목은 MES 규격 행, 소지비중·입도는 quality_specs)
    *core_lot_specs.spec_columns(),
    # 고객사 판정 (2026-11-30 사용자 결정 — 생산 LotNo 칸 시료 · TEST 제외 · 재검사 = 마지막 1차 부적합 뒤 의뢰). 판정_<항목> 은 사내(전체) 판정
    *core_lot_specs.customer_columns(),
    # 건조로 온도 — 성형종료 기준 [t, t+24h] 창, 6개 존 + 피크 + 전체
    "건조로연결", "건조로_투입기준", "건조로_창시간수",
    "건조로_TI01_평균", "건조로_TI02_평균", "건조로_TI03_평균",
    "건조로_TI04_평균", "건조로_TI05_평균", "건조로_TI06_평균",
    "건조로_피크_평균", "건조로_전체_평균",
    # 미수집
    "미수집변수",
]


def build(cfg, g1, g2, g3, g4, wx, kp=None, mc=None, dr=None, mu=None, pi=None, spec_doc=None):
    G1 = g1_by_lot(g1)
    G2 = g2_by_lot_shape(g2)
    G3 = g3_by_lot_shape(g3)
    G4 = g4_by_lot_shape(g4)
    G4C = g4_chem_by_lot_shape(g4)
    W1 = weather_g1_by_lot(wx)
    W2 = weather_g2_by_lot_shape(wx)
    W3 = weather_g3_by_lot_shape(wx)
    KP = knead_psd_by_lot(kp) if kp else {}
    MC = material_cfmg_by_size(mc) if mc else None
    DR = dry_furnace_by_hour(dr) if dr else None
    # 건조로 원본 설비명(예: 'B7 건조 건조로') → 공장. 같은 공장 로트에만 연결한다(2026-11-17).
    # 원본이 B7 1대뿐인데 공장 조건 없이 시각만으로 붙여 B5·B6 로트에 B7 값이 들어갔다.
    DR_PLANTS = dry_furnace_plants(dr) if dr else set()
    BMAP = load_binder_map(cfg)
    # 배합 → 바인더유형 표 = 품질관리 재질별배합이력(2026-12-09 사용자 결정 (가)) — 있으면 엑셀 표 대신 쓴다
    MIX = None
    if cfg.get("mix_binder"):
        from analysis_pipeline.core import mix_binder as core_mix
        MIX = core_mix.load_table(Path(cfg["project_dir"]) / cfg["mix_binder"]["raw_dir"])
    BLOT = binder_by_lot(mu)
    ULOT = usage_by_lot(mu)
    mat_cache: dict = {}

    keys = sorted(set(G2) | set(G3) | set(G4))
    rows = []
    INSP = core_lot_specs.inspection_specs_by_lot(pi)
    CUST = core_lot_specs.customer_verdicts(pi)
    PSD_SPEC = core_lot_specs.psd_specs_by_lot(kp)   # 입도 판정 MES 규격 행(2026-12-01)
    for (lot, product, shape) in keys:
        g1e = G1.get(lot)
        g2e = G2.get((lot, product, shape))
        g3e = G3.get((lot, product, shape))
        g4e = G4.get((lot, product, shape))
        w1e = W1.get(lot)
        w2e = W2.get((lot, product, shape))
        kpe = KP.get((lot, product))

        has_g1, has_g2, has_g3, has_g4 = bool(g1e), bool(g2e), bool(g3e), bool(g4e)
        links = has_g1 + has_g2 + has_g3 + has_g4
        state = ("COMPLETE" if links == 4 else
                 "PARTIAL" if links >= 2 else
                 "MINIMAL")

        # 공장 온·습도 = 기상청 값만(2026-11-25 사용자 결정). ① 성형 시각(G2) ② 없으면 G3 채취일시.
        # G3·G4 검사 파일의 온도·습도 기록값은 쓰지 않는다(기록률 G3 20.9% · B7 1% · 이상치 909℃ 등, LOG 54).
        w3e = W3.get((lot, product, shape))
        temp_est = w2e["기온_평균"] if w2e else None
        hum_est = w2e["습도_평균"] if w2e else None
        if temp_est is not None:
            temp_final, hum_final, src = temp_est, hum_est, "기상청_성형시각"
        elif w3e and w3e["기온_평균"] is not None:
            temp_final, hum_final, src = w3e["기온_평균"], w3e["습도_평균"], "기상청_G3채취"
        else:
            temp_final, hum_final, src = None, None, "MISSING"

        recipe_val = (g3e["G3배합코드"] if g3e else "") or (g4e["G4배합명"] if g4e else "")
        if MIX is not None:
            mix_kind, mix_excl = core_mix.classify(recipe_val, product, MIX)
        else:
            mix_kind, mix_excl = classify_binder(recipe_val, BMAP, product), ""
        excl_reasons = (["제외 제품(config.excluded_products)"] if core_products.is_excluded(cfg, product) else []) \
            + ([mix_excl] if mix_excl else [])
        record = {
            "로트번호": lot, "제품": product,
            # 시험 제조 · 그 밖 바인더 배합이 하나라도 적힌 로트는 로트째 통계 제외(2026-12-09 사용자 결정 ① (가) · ②) — 행 · 배합 · 생산 시기는 보존
            "통계제외": "Y" if excl_reasons else "N",
            "분석제외_사유": " | ".join(excl_reasons),
            # 공장(B5·B6·B7)·성형기는 G3 성형검사에만 기록돼 있다.
            # G2 모니터링은 B7 전용이라 충진깊이가 있는 로트는 자동으로 B7 이다.
            "공장": (g3e["공장"] if g3e else "") or "",
            "성형기": (g3e["성형기"] if g3e else "") or "",
            "표준shape": shape,
            "재질": " | ".join(sorted(g2e["재질"])) if g2e else product,
            "배합": recipe_val,
            # 실투입(1c) 판정이 「미상」(바인더 자재 줄 없음)이면 근거가 아니므로 배합 매핑으로 간다
            "바인더유형": (BLOT[(lot, product)]["kind"]
                       if BLOT.get((lot, product), {}).get("kind") not in (None, "미상")
                       else mix_kind),
            "바인더유형_근거": ("실투입(1c)"
                          if BLOT.get((lot, product), {}).get("kind") not in (None, "미상")
                          else "배합매핑"),
            "이액형_배치비율": (BLOT[(lot, product)]["ratio"]
                         if BLOT.get((lot, product), {}).get("kind") not in (None, "미상") else None),
            "G1연결": "Y" if has_g1 else "N", "G2연결": "Y" if has_g2 else "N",
            "G3연결": "Y" if has_g3 else "N", "G4연결": "Y" if has_g4 else "N",
            "연결그룹수": links, "연결상태": state,
            "4그룹완비": "Y" if links == 4 else "N",
            "혼련기": g1e["혼련기"] if g1e else "미상",
            "혼련물온도_계측실패행수": g1e["계측실패"] if g1e else None,
            "열풍로온도_평균": g1e["열풍로온도_평균"] if g1e else None,
            "열풍로_상태": g1e["열풍로_상태"] if g1e else None,
            "G1혼련설비수": g1e["설비수"] if g1e else None,
            "G1원본행수": g1e["원본행수"] if g1e else None,
            "혼련물온도_평균": g1e["혼련물온도_평균"] if g1e else None,
            "총혼련시간_평균초": g1e["총혼련시간_평균초"] if g1e else None,
            "Mixer모터전류_평균": g1e["Mixer모터전류_평균"] if g1e else None,
            "바인더온도_평균": g1e["바인더온도_평균"] if g1e else None,
            "바인더온도2_평균": g1e["바인더온도2_평균"] if g1e else None,
            "바인더온도12_평균": g1e["바인더온도12_평균"] if g1e else None,
            "원료투입_소요시간_평균": g1e["원료투입_소요시간_평균"] if g1e else None,
            "액상투입_소요시간_평균": g1e["액상투입_소요시간_평균"] if g1e else None,
            "혼련전용수량합계": g1e["전용수량"] if g1e else None,
            "혼련최초시작": g1e["start"].strftime("%Y-%m-%d %H:%M:%S") if g1e and g1e["start"] else "",
            "혼련최종배출": g1e["end"].strftime("%Y-%m-%d %H:%M:%S") if g1e and g1e["end"] else "",
            "G2전체행수": g2e["전체행수"] if g2e else None,
            "G2통계사용행수": g2e["통계행수"] if g2e else None,
            "전체0행수": g2e["전체0행수"] if g2e else None,
            "조정품행수": g2e["조정품행수"] if g2e else None,
            "생산시작": g2e["start"].strftime("%Y-%m-%d %H:%M:%S") if g2e and g2e["start"] else "",
            "생산종료": g2e["end"].strftime("%Y-%m-%d %H:%M:%S") if g2e and g2e["end"] else "",
            "고압측정_평균": g2e["고압측정_평균"] if g2e else None,
            "진공도_평균": g2e["진공도_평균"] if g2e else None,
            "성형치수_평균": g2e["성형치수_평균"] if g2e else None,
            "충진깊이_평균": g2e["충진깊이_평균"] if g2e else None,
            "성형시간_평균": g2e["성형시간_평균"] if g2e else None,
            "NG구분기록수": g2e["NG수"] if g2e else None,
            "NG구분기록률": g2e["NG비율"] if g2e else None,
            "G2설비코드": " | ".join(sorted(g2e["설비코드"])) if g2e else "",
            "G2원본코드": " | ".join(sorted(g2e["원본코드"])) if g2e else "",
            "G3검사행수": g3e["G3검사행수"] if g3e else None,
            "G3합격건수": g3e["합격건수"] if g3e else None,
            "G3불합격건수": g3e["불합격건수"] if g3e else None,
            "G3불합격비율": g3e["불합격비율"] if g3e else None,
            "소지비중_평균": g3e["소지비중_평균"] if g3e else None,
            "소지비중_표준편차": g3e["소지비중_표준편차"] if g3e else None,
            "소지비중_최소": g3e["소지비중_최소"] if g3e else None,
            "소지비중_최대": g3e["소지비중_최대"] if g3e else None,
            "소지부피_평균": g3e["소지부피_평균"] if g3e else None,
            "G3최초채취": g3e["G3최초채취"] if g3e else "",
            "G4검사행수": g4e["G4검사행수"] if g4e else None,
            "G4합격건수": g4e["합격건수"] if g4e else None,
            "G4불합격건수": g4e["불합격건수"] if g4e else None,
            "G4불합격비율": g4e["불합격비율"] if g4e else None,
            "G4재검사건수": g4e["재검사건수"] if g4e else None,
            "부피비중_평균": g4e["부피비중_평균"] if g4e else None,
            "부피비중_최소": g4e["부피비중_최소"] if g4e else None,
            "부피비중_최대": g4e["부피비중_최대"] if g4e else None,
            "기공률_평균": g4e["기공률_평균"] if g4e else None,
            "기공률_최소": g4e["기공률_최소"] if g4e else None,
            "기공률_최대": g4e["기공률_최대"] if g4e else None,
            "압축강도_평균": g4e["압축강도_평균"] if g4e else None,
            "압축강도_최소": g4e["압축강도_최소"] if g4e else None,
            "압축강도_최대": g4e["압축강도_최대"] if g4e else None,
            "열간곡강도_평균": g4e["열간곡강도_평균"] if g4e else None,
            "소지비중Max_평균": g4e["소지비중Max_평균"] if g4e else None,
            "건조시간_평균": g4e["건조시간_평균"] if g4e else None,
            "G4최초채취": g4e["G4최초채취"] if g4e else "",
            "제품화학_유효행수": (G4C.get((lot, product, shape), {}).get("_n") or None),
            "제품_MgO_평균": G4C.get((lot, product, shape), {}).get("제품_MgO_평균"),
            "제품_TC_평균": G4C.get((lot, product, shape), {}).get("제품_TC_평균"),
            "제품_Al2O3_평균": G4C.get((lot, product, shape), {}).get("제품_Al2O3_평균"),
            "제품_SiO2_평균": G4C.get((lot, product, shape), {}).get("제품_SiO2_평균"),
            "제품_CaO_평균": G4C.get((lot, product, shape), {}).get("제품_CaO_평균"),
            "제품_Fe2O3_평균": G4C.get((lot, product, shape), {}).get("제품_Fe2O3_평균"),
            "성형_기온_평균": temp_est, "성형_기온_범위": w2e["기온_범위"] if w2e else None,
            "성형_습도_평균": hum_est, "성형_습도_범위": w2e["습도_범위"] if w2e else None,
            "성형_강수_평균": w2e["강수_평균"] if w2e else None,
            "성형_이슬점_평균": w2e["이슬점_평균"] if w2e else None,
            "혼련_기온_평균": w1e["기온_평균"] if w1e else None,
            "혼련_습도_평균": w1e["습도_평균"] if w1e else None,
            "공장온도_종합": temp_final, "공장습도_종합": hum_final, "온습도_출처": src,
            "혼련입도연결": "Y" if kpe else "N",
            "혼련입도_검사행수": kpe["혼련입도_검사행수"] if kpe else None,
            "혼련입도_불합격건수": kpe["불합격건수"] if kpe else None,
            "혼련입도_불합격비율": kpe["불합격비율"] if kpe else None,
            "혼련입도_검사유형": kpe["혼련입도_검사유형"] if kpe else "",
            "혼련입도_대표배합": kpe["혼련입도_대표배합"] if kpe else "",
            "혼련입도_배합혼재": kpe["혼련입도_배합혼재"] if kpe else "",
            "혼련입도_설비라인": kpe["혼련입도_설비라인"] if kpe else "",
            **{
                f"{p}_{stat}": (kpe[f"{p}_{stat}"] if kpe else None)
                for p in PSD_PREFIXES for stat in ("평균", "표준편차")
            },
            "미수집변수": " | ".join(UNCOLLECTED),
        }

        # 사용자재(1c) 원료 투입 비율 · 실투입 물성 — 로트 단위 값(같은 로트의 shape 들에 같은 값)
        ue = ULOT.get(lot) or {}
        for c in USAGE_COLS:
            record[c] = ue.get(c)

        # 원료(CFMG) 대표값 — 혼련 시각(없으면 생산시작·G3채취) 기준 시간창
        if MC is not None:
            t_mat = (as_dt(record["혼련최초시작"]) or as_dt(record["생산시작"])
                     or as_dt(record["G3최초채취"]))
            key = t_mat.date() if t_mat else None
            if key not in mat_cache:
                mat_cache[key] = material_composite(MC, t_mat)
            mat = mat_cache[key]
            record["원료연결"] = "Y" if (mat and mat.get("창내입도수", 0) >= 1) else "N"
            record["원료_창내입도수"] = mat.get("창내입도수") if mat else None
            record["원료_창내로트수"] = mat.get("창내로트수") if mat else None
            record["원료_공급사수"] = mat.get("공급사수") if mat else None
            for a in MAT_ATTRS:
                record[f"원료_{a}_가중"] = mat.get(a) if mat else None
        else:
            record["원료연결"] = "N"
            record["원료_창내입도수"] = record["원료_창내로트수"] = record["원료_공급사수"] = None
            for a in MAT_ATTRS:
                record[f"원료_{a}_가중"] = None

        # 건조로 온도 — 성형종료(없으면 G3최초채취) 기준 [t, t+24h] 창. 건조로와 같은 공장 로트만.
        if DR is not None and record["공장"] in DR_PLANTS:
            t_dry = as_dt(record["생산종료"]) or as_dt(record["G3최초채취"])
            record["건조로_투입기준"] = ("성형종료" if as_dt(record["생산종료"])
                                     else ("G3채취근사" if as_dt(record["G3최초채취"]) else ""))
            dc = dry_composite(DR, t_dry)
            record["건조로연결"] = "Y" if (dc and dc.get("창시간수", 0) >= 1) else "N"
            record["건조로_창시간수"] = dc.get("창시간수") if dc else None
            for z in DRY_ZONES:
                record[f"건조로_{z}_평균"] = dc.get(z) if dc else None
            record["건조로_피크_평균"] = dc.get("피크") if dc else None
            record["건조로_전체_평균"] = dc.get("전체") if dc else None
        else:
            record["건조로연결"] = "N"
            # 건조로 기록이 있는데 공장이 다르거나 비었으면 사유를 남긴다(값은 비움 — 메우지 않는다)
            record["건조로_투입기준"] = ("타공장(미수집)" if DR is not None and record["공장"]
                                     else "공장미상" if DR is not None else "")
            record["건조로_창시간수"] = None
            for z in DRY_ZONES:
                record[f"건조로_{z}_평균"] = None
            record["건조로_피크_평균"] = record["건조로_전체_평균"] = None

        record.update(quality_scores(record.get, links, None))
        # 적용 규격 · 판정 (2026-11-30 — MES 규격 행 일원화, core/lot_specs.py)
        if spec_doc is not None:
            core_lot_specs.apply(record, spec_doc, INSP, PSD_SPEC)
        core_lot_specs.apply_customer(record, CUST)
        rows.append(record)
    return rows


# ---------------------------------------------------------------------------
# 필터
# ---------------------------------------------------------------------------

def apply_filters(rows, cfg):
    period = cfg.get("period") or {}
    start = as_dt(period.get("start"))
    end = as_dt(period.get("end"))
    pf = cfg.get("product_filter") or {}
    shapes = set(pf.get("shape") or [])
    recipes = set(pf.get("recipe") or [])
    lots = set(pf.get("lots") or [])

    def prod_time(r):
        return (as_dt(r["생산시작"]) or as_dt(r["혼련최초시작"]) or as_dt(r["G3최초채취"]))

    kept, dropped = [], 0
    for r in rows:
        if lots and r["로트번호"] not in lots:
            dropped += 1
            continue
        if shapes and r["표준shape"] not in shapes:
            dropped += 1
            continue
        if recipes and r["배합"] not in recipes:
            dropped += 1
            continue
        if start or end:
            t = prod_time(r)
            if t is None or (start and t < start) or (end and t > end):
                dropped += 1
                continue
        kept.append(r)
    return kept, dropped


def main():
    parser = argparse.ArgumentParser(description="로트+제품+표준shape 통합 Dataset 생성")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--group1-json", required=True)
    parser.add_argument("--group2-json", required=True)
    parser.add_argument("--group3-json", required=True)
    parser.add_argument("--group4-json", required=True)
    parser.add_argument("--weather-json", required=True)
    parser.add_argument("--knead-psd-json", help="혼련물 입도 로트 특성 (선택)")
    parser.add_argument("--material-cfmg-json", help="CFMG 원료 로트 성적 (선택)")
    parser.add_argument("--dry-furnace-json", help="건조로 시간별 온도 (선택)")
    parser.add_argument("--material-usage-json", help="혼련 사용자재 — 바인더유형 실투입 판정 (선택)")
    parser.add_argument("--product-inspection-json", help="제품검사 시료 단위 — 로트 적용 규격(MES 규격 행) (선택)")
    parser.add_argument("--specs-json", default="analysis_pipeline/quality_specs.json")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)

    def _opt(p):
        return load_json(p) if p and Path(p).exists() else None
    kp = _opt(args.knead_psd_json)
    mc = _opt(args.material_cfmg_json)
    dr = _opt(args.dry_furnace_json)
    mu = _opt(args.material_usage_json)
    pi = _opt(args.product_inspection_json)
    spec_doc = _opt(args.specs_json)
    rows = build(cfg, load_json(args.group1_json), load_json(args.group2_json),
                 load_json(args.group3_json), load_json(args.group4_json),
                 load_json(args.weather_json), kp, mc, dr, mu, pi, spec_doc)
    kept, dropped = apply_filters(rows, cfg)

    state_counts = Counter(r["연결상태"] for r in kept)
    src_counts = Counter(r["온습도_출처"] for r in kept)

    data = {
        "dataset_headers": DATASET_HEADERS,
        "dataset": [[r[h] for h in DATASET_HEADERS] for r in kept],
        "uncollected_headers": ["변수", "분류", "상태", "비고"],
        "uncollected": [
            ["원료 투입온도", "Disturbance", "미수집", "원료 장입 시 온도. 원본에 없음(바인더온도는 G1에 있음)"],
            ["흑연·바인더·산화방지제 품질", "State", "미수집", "CFMG(전융마그네시아) 성적만 확보, 나머지 원료 미공유"],
            ["B5·B6 건조로 온도", "Process", "미수집", "건조로 원본이 B7 1대뿐. B5·B6 로트는 건조로 값 없음(건조로_투입기준 = 타공장(미수집))"],
        ],
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 키", "로트번호 + 제품 + 표준shape (G2·G3·G4 키의 합집합)"],
            ["통계제외", "config.excluded_products 의 제품(MY-H53R 등)은 행을 보존하되 Y 로 표시하고 수치 통계·모델에서 제외. 2026-12-09 사용자 결정: 배합에 시험 제조 배합(바인더 = 시험 원료 SANX_L2 · SANX_P_CA-SA · 1002698) 또는 그 밖 바인더 배합(KRM-328 · PN_L/P 가 아닌 바인더 · 바인더 칸 없음)이 하나라도 적힌 로트는 로트째 Y — 사유는 분석제외_사유"],
            ["분석제외_사유", "통계제외 = Y 인 까닭: 제외 제품 · 시험 제조 · 그 밖 바인더 (여럿이면 ' | '). 배합 · 생산 시기 칸은 그대로 남아 언제 만들었는지 볼 수 있다"],
            ["공장", "G3 성형기명에서 판별(B5·B6·B7). 성형검사 원본에 3개 공장이 함께 들어 있다 — B7 약 40%. 한 로트가 두 공장에 걸친 사례 0건. G2 모니터링은 B7 전용이므로 충진깊이·성형치수가 있는 로트는 모두 B7 이다. 규격은 공장별로 다르지 않다(2026-10-07 사용자 확인)"],
            ["4그룹완비", "G1·G2·G3·G4 가 모두 연결된 (로트,shape) = Y (연결상태 COMPLETE 와 동일)"],
            ["혼련(G1)", "로트 단위로 합산(다설비는 원본행수 가중평균) 후 각 shape 행에 반영. 바인더온도·원료투입소요·액상투입소요는 stats 블록에서 유효행수 가중평균"],
            ["바인더온도 (1)·(2)", "바인더온도_평균 = 센서 (1)(이름 유지 — 모델·조건 관리범위 근거). 바인더온도2_평균 = 센서 (2), 0℃ 는 계측실패로 평균에서만 제외(원본 보존, 실측 12배치 #4 2025-11-14). 바인더온도12_평균 = 같은 배치에 둘 다 유효할 때만 (1+2)/2 의 로트 평균. #4 혼련기는 2025-10 까지 (1)·(2) 가 다른 값을 재(중앙 40~87 vs 21~39℃) 2025-11 부터 같아진다 — 이상 현상 확인 필요(공장 문의). (1) 고온(>100℃ 50배치)은 상한 미정이라 그대로 둔다"],
            ["혼련 응답변수", "총혼련시간·혼련물온도는 공정 결과(계절·바인더 점도에 좌우). 조절 노브 아님. 조절 가능: 바인더온도"],
            ["성형 제외행", "전체0행(18개 공정값 모두 0, 비가동 샷)과 조정품(재료번호 Pallet No 공백, 로트 전환 치수 조정 후 폐기품)은 수치 통계에서 제외하고 건수를 보존한다. 두 집단은 성격이 다르다 — 0행은 로트 전체에 균일하고 NG 기록 2.2%, 조정품은 96.1%가 로트 선두에 몰리고 NG 기록 77.7%(2026-10-19 사용자 확인)"],
            ["공장 온·습도", "기상청 포항(138) 값만. 성형 시각(G2) 기준(기상청_성형시각), 없으면 G3 채취일시 기준(기상청_G3채취), 둘 다 없으면 MISSING. G3·G4 검사 기록 온·습도는 쓰지 않는다 — 기록률 낮고(G3 20.9% · B7 1%) 이상치 있음(2026-11-25 사용자 결정)"],
            ["연결상태", "COMPLETE=G1·G2·G3·G4 모두, PARTIAL=2~3개, MINIMAL=1개 (혼련입도는 별도 플래그, 연결상태 산정 제외)"],
            ["혼련물 입도", "생산 LotNo 로 로트에 직접 연결 → 각 표준shape 행에 복제. 5개 관리점 평균·표준편차. 일반검사+TEST(검사유형 구분). LotNo 없는 검사는 미연결 보존"],
            ["적용 규격 · 판정", "규격_<항목>_하한/상한/출처 + 판정_<항목>. 제품검사 항목(부피비중·기공률·압축강도·열간곡강도·MgO·T.C·Al2O3·SiO2) = 그 로트 제품검사 시료의 MES 규격 행(시료끼리 다르면 규격혼재 — 판정 안 함). 규격 행 없는 로트(커밋본 G4 만) = quality_specs(임시). 소지비중·입도 = quality_specs. 판정: 물성 3개 최악값, 그 밖 평균 (2026-11-30 사용자 승인 — 규격 일원화)"],
            ["원료 투입 비율 · 실투입 물성", "혼련 사용자재(1c) 로트 산출물(material_usage) 그대로. 1c 가 있는 로트만 값이 있다(B7 M-25FR 2023-08~ · B6·B7 전 재질 2026-09~11). 비율 = 배치 총중량 가중 투입 비율(%). 실투입 물성 = 그 로트가 실제로 쓴 원료 Lot 입고 성적의 투입 중량 가중 평균(CFMG·CFMR·CFMH 별, 2026-11-25 사용자 승인)"],
            ["원료(CFMG)", "혼련 시각 t(없으면 생산시작·G3채취) 의 [t-45일, t-0) 창에서 입도별 평균 → Σ(BOM비율×입도평균). 비율 5-3:0.15·3-1:0.30·1-:0.30·M:0.03, 흑연 0.19는 미정규화(합0.78). 대표값은 '배합 기여분'이지 원료 순도 아님(예: MgO≈76). 창은 원료 Lot No 실연결 13,321건의 실측 시간차(중앙 16.0일·P95 44.7일)에 맞춤 — 구 창 [t-90,t-30) 적중률은 10.3% 였다"],
            ["건조로 온도", "건조로 원본 설비명의 공장(현재 B7 1대)과 로트 공장이 같을 때만 연결 — 다른 공장은 '타공장(미수집)', 공장 공백은 '공장미상' 으로 값 없음(2026-11-17). 로트+shape 의 [생산종료(없으면 G3최초채취), +24h] 창에서 존별 평균 6개(TI-01~06) + 피크(존 평균 최댓값) + 전체평균. 연속(터널)식이라 여러 로트가 시각 공유. 불소성 제품이라 소성 공정 없음 — 건조가 성형 후 유일한 열처리"],
            ["제품 화학성분", "G4 성분 블록의 로트+shape 평균. 실측 있는 6개(MgO·T.C·Al2O3·SiO2·CaO·Fe2O3)만. 규격(MgO≥68.8·T.C≥16.2·Al2O3 3~9·SiO2≤1.2)은 quality_specs.json 참조. 계획 배합 대비 실제 원료 투입 오차 점검용"],
            ["바인더유형", "① 혼련 사용자재(1c)에 그 로트가 있으면 실제 투입 자재로 판정: TKRM-328 만 → 일액형 · TPN_L/TPN_P 만 → 이액형 · 둘 다 → 혼재(바인더유형_근거 = 실투입(1c), 이액형_배치비율 = 채택 배치 중 이액형 바인더가 든 배치 비율). ② 1c 에 없거나 바인더 자재가 없으면 배합코드를 배합 → 바인더 표로 분류(바인더유형_근거 = 배합매핑). 표 = 품질관리 재질별배합이력(q110202150) 원본 응답의 바인더 칸 배합비(2026-12-09 사용자 결정 — config.mix_binder, 없으면 1_혼련_배합_바인더.xlsx): 일액형·이액형·혼재(배합 결합이 두 유형 걸침)·미상(배합 공란)·미매핑. 별칭 96→9(입력 오타 — M-25FR 만, 12-09). 배합 필드는 원본대로 보존 (2026-11-24 사용자 승인)"],
            ["데이터품질점수", "Traceability·Completeness·Consistency·Timeliness 4축 평균(0~100)"],
            ["Traceability", "연결된 그룹 수 / 4"],
            ["Completeness", "핵심 10개 지표 중 값이 있는 비율"],
            ["Consistency", "혼련>성형종료(-15), 검사<생산시작(-15), 소지비중 G3·G4 차이>0.15(-10)"],
            ["Timeliness", "생산종료→검사채취 지연: ≤14일 100, ≤30일 70, 그 외 40, 음수 40"],
            ["필터", "config.period(생산시작 기준), config.product_filter(shape·recipe·lots)"],
            ["미수집 변수", "화면·Dictionary에 항목만 유지, 값은 공란"],
        ],
        "scope": {
            "universe_keys": len(rows),
            "kept": len(kept), "filtered_out": dropped,
            "period": cfg.get("period"), "product_filter": cfg.get("product_filter"),
            "연결상태": dict(state_counts),
            "온습도출처": dict(src_counts),
            "4그룹완비_Y": sum(1 for r in kept if r["4그룹완비"] == "Y"),
            "소지비중_있음": sum(1 for r in kept if r["소지비중_평균"] is not None),
            "최종품질_있음": sum(1 for r in kept if r["부피비중_평균"] is not None),
            "혼련입도_연결": sum(1 for r in kept if r["혼련입도연결"] == "Y"),
            "원료_연결": sum(1 for r in kept if r["원료연결"] == "Y"),
            "건조로_연결": sum(1 for r in kept if r["건조로연결"] == "Y"),
            "제품화학_있음": sum(1 for r in kept if r["제품_MgO_평균"] is not None),
            "바인더유형": dict(Counter(r["바인더유형"] for r in kept)),
            "바인더유형_근거": dict(Counter(r["바인더유형_근거"] for r in kept)),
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
