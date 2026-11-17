"""통합 Dataset(build_lot_dataset) 독립 재현 검증.

원본 Excel/CSV 을 다시 읽어 핵심 컬럼을 독립 재계산하고 Dataset 값과 대조한다.

- 키(universe) = G2·G3·G4 (로트,shape) 합집합
- 소지비중(평균·최소·최대) ← G3 원본
- 부피비중·기공률·압축강도(평균) ← G4 원본
- 혼련물온도_평균 ← G1 원본(로트 단위, 원본행수 가중)
- 성형_기온_평균 ← 기상 CSV + G2 원본 샷 시각
- 연결상태·온습도_출처·데이터품질점수 규칙 일관성
- 원본 검사행이 곱으로 늘지 않았는지 (행수 합계 대조)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT = re.compile(r"^\d{6}P\d{4}$")
# G4 생산 LotNo 공백 행 복구용 (본체와 같은 규칙을 독립으로 적는다)
LOT_IN_MEMO = re.compile(r"\d{6}P\d{4}")
REQ_IN_MEMO = re.compile(r"\b(\d{6})-(\d{3})\b")
WCSV = {"station": 0, "time": 2, "temp": 3, "humidity": 11}


def txt(v):
    return "" if v is None else str(v).strip()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def dt(v):
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def ptime(v):
    t = str(v).strip()
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, f)
        except ValueError:
            continue
    return None


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-8)
    return a == b


def mean(vals):
    v = [x for x in vals if x is not None]
    return float(np.mean(v)) if v else None


def stat3(vals):
    v = [x for x in vals if x is not None]
    if not v:
        return (None, None, None)
    a = np.asarray(v, float)
    return (float(a.mean()), float(a.min()), float(a.max()))


def read_group_lotshape(cfg, name, value_roles):
    """G3/G4 를 (로트,제품,shape)->{role:[값...]} 로 독립 수집.

    G4 는 생산 LotNo 공백 행의 로트를 비고에서 복구한다(2026-10-21). 본체
    group4_feature_pipeline 과 같은 규칙을 독립으로 적어 대조한다 —
    비고의 로트번호, 또는 하이픈 표기 의뢰번호(230731-011 → 230731011)를
    로트로 되돌린다.
    """
    schema = core_config.load_schema(name)
    tables = core_sources.load_source(core_config.source_files(cfg, name), schema, log=lambda m: None)

    # G4: 의뢰번호 → 로트 매핑 (복구용). G4 자체 + G3 제품검사 의뢰번호에서 모은다.
    req_to_lot = defaultdict(set)
    if name == "group4":
        for t in tables:
            if not t.has_role("req_no"):
                continue
            cq, cl = t.index("req_no"), t.index("lot")
            for _er, row in t.iter_rows():
                q, l = txt(row[cq]), txt(row[cl])
                if q and LOT.fullmatch(l):
                    req_to_lot[q].add(l)
        try:
            g3s = core_config.load_schema("group3")
            for t in core_sources.load_source(core_config.source_files(cfg, "group3"),
                                              g3s, log=lambda m: None):
                if not t.has_role("final_req_no"):
                    continue
                cf, cl = t.index("final_req_no"), t.index("lot")
                for _er, row in t.iter_rows():
                    f, l = txt(row[cf]), txt(row[cl])
                    if f and LOT.fullmatch(l):
                        req_to_lot[f].add(l)
        except Exception:
            pass

    out = defaultdict(lambda: defaultdict(list))
    counts = defaultdict(int)
    for t in tables:
        ci = {r: t.index(r) for r in ({"lot", "material"} | set(value_roles))}
        c_memo = t.index("memo") if t.has_role("memo") else None
        for _er, row in t.iter_rows():
            lot = txt(row[ci["lot"]])
            if not LOT.fullmatch(lot):
                if name != "group4" or c_memo is None:
                    continue
                memo = txt(row[c_memo])
                m = LOT_IN_MEMO.search(memo)
                if m:
                    lot = m.group(0)
                else:
                    d = REQ_IN_MEMO.search(memo)
                    cand = req_to_lot.get(d.group(1) + d.group(2)) if d else None
                    if not cand or len(cand) != 1:
                        continue
                    lot = next(iter(cand))
            prod, shp = core_products.split_material(cfg, txt(row[ci["material"]]))
            key = (lot, prod, shp)
            counts[key] += 1
            for role in value_roles:
                out[key][role].append(num(row[ci[role]]))
    return out, counts


def read_g1_lot(cfg):
    """G1 로트 단위: 혼련물온도 원본행수 가중평균, 원본행수 합."""
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema, log=lambda m: None)
    per = defaultdict(lambda: {"temp_wsum": 0.0, "w": 0, "rows": 0})
    mixers = defaultdict(set)
    for t in tables:
        cl, ce, ct = t.index("lot"), t.index("equipment"), t.index("mix_temp")
        # 로트+설비별 유효 온도 평균을 다시 구해 그걸 원본행수 가중 → 로트 단위
        grp = defaultdict(list)
        allrows = defaultdict(list)
        for _er, row in t.iter_rows():
            raw = txt(row[cl])
            toks = ([raw] if LOT.fullmatch(raw)
                    else [x.strip() for x in raw.split(",")] if "," in raw and all(
                        LOT.fullmatch(x.strip()) for x in raw.split(",")) else [])
            if not toks:
                continue
            for tok in toks:
                grp[(tok, txt(row[ce]))].append(num(row[ct]))
                allrows[(tok, txt(row[ce]))].append(1)
        for (lot, eq), temps in grp.items():
            # 혼련물 온도 음수 = 계측실패(물리적으로 불가). 본체와 따로 같은 규칙을 적는다.
            valid = [x for x in temps if x is not None and x > 0]  # 2026-11-09: 0℃ 도 계측실패
            mixers[lot].add(("#" + "".join(c for c in eq.split("#", 1)[1].strip().split()[0] if c.isdigit()))
                            if "#" in eq else "미상")
            rows = len(temps)
            per[lot]["rows"] += rows
            if valid:
                per[lot]["temp_wsum"] += float(np.mean(valid)) * rows
                per[lot]["w"] += rows
    out = {}
    for lot, e in per.items():
        out[lot] = {
            "혼련물온도_평균": (e["temp_wsum"] / e["w"]) if e["w"] else None,
            "원본행수": e["rows"],
            "혼련기": (lambda m: m[0] if len(m) == 1 else "복수(" + "+".join(m) + ")")(sorted(mixers[lot])),
        }
    return out


def read_knead_psd_lot(cfg):
    """혼련물 입도 (로트+제품) 단위 독립 재계산: 1.00mm+·0.075mm- 평균, 연결 검사행수."""
    if "knead_psd" not in cfg.get("sources", {}):
        return None
    schema = core_config.load_schema("knead_psd")
    tables = core_sources.load_source(core_config.source_files(cfg, "knead_psd"), schema, log=lambda m: None)
    per = defaultdict(lambda: {"p100": [], "p0075": [], "rows": 0})
    for t in tables:
        cm, cl = t.index("material"), t.index("lot")
        c100, c0075 = t.index("psd_100p"), t.index("psd_0075m")
        for _er, row in t.iter_rows():
            prod = core_products.product_of_psd(cfg, txt(row[cm]))
            if not prod:
                continue
            lot = txt(row[cl])
            if not LOT.fullmatch(lot):
                continue
            per[(lot, prod)]["rows"] += 1
            per[(lot, prod)]["p100"].append(num(row[c100]))
            per[(lot, prod)]["p0075"].append(num(row[c0075]))
    out = {}
    for lot, e in per.items():
        out[lot] = {
            "혼련입도_1.00mm이상_평균": mean(e["p100"]),
            "혼련입도_0.075mm이하_평균": mean(e["p0075"]),
            "검사행수": e["rows"],
        }
    return out


def read_g1_stat_extra(cfg):
    """G1 원본에서 바인더온도·원료투입소요·액상투입소요 를 로트 단위 평균(비null 전체)으로."""
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema, log=lambda m: None)
    cols = {"바인더온도__1": "바인더온도_평균",
            "바인더온도__2": "바인더온도2_평균",
            "원료투입(초)__소요시간": "원료투입_소요시간_평균",
            "액상투입(초)__소요시간": "액상투입_소요시간_평균"}
    acc = defaultdict(lambda: defaultdict(list))
    for t in tables:
        ci_lot = t.index("lot")
        hi = {src: (t.header_index(src) if src in t.headers else None) for src in cols}
        for _er, row in t.iter_rows():
            raw = txt(row[ci_lot])
            toks = ([raw] if LOT.fullmatch(raw)
                    else [x.strip() for x in raw.split(",")]
                    if "," in raw and all(LOT.fullmatch(x.strip()) for x in raw.split(",")) else [])
            vals = {src: (num(row[hi[src]]) if hi[src] is not None else None) for src in cols}
            # 바인더온도 (2) = 0 은 계측실패 — 평균에서만 뺀다(2026-11-05). (1·2)평균은 둘 다 유효할 때만.
            b1, b2 = vals.get("바인더온도__1"), vals.get("바인더온도__2")
            b2_ok = b2 is not None and b2 != 0
            b1_ok = b1 is not None and b1 <= 150  # 2026-11-09: (1) 상한 150℃
            for tok in toks:
                for src, col in cols.items():
                    v = vals[src]
                    if v is None or (src == "바인더온도__2" and not b2_ok) or (src == "바인더온도__1" and not b1_ok):
                        continue
                    acc[tok][col].append(v)
                if b1_ok and b2_ok:
                    acc[tok]["바인더온도12_평균"].append((b1 + b2) / 2)
    return {lot: {col: (sum(vs) / len(vs) if vs else None) for col, vs in d.items()}
            for lot, d in acc.items()}


def read_material_cfmg(cfg):
    """CFMG 원료: 입도별 (채취일, {MgO,SiO2,Fe2O3}) 리스트. 검사번호 평균 후.

    자재코드 접미는 입도 구분이다(5-3/3-1/1-/M=Mill 미분) — 품질 등급이 아니다.
    """
    if "material_cfmg" not in cfg.get("sources", {}):
        return None
    import openpyxl
    from collections import defaultdict as dd
    gm = {"TCFMG_5-3": "5-3", "TCFMG_3-1": "3-1", "TCFMG_1-": "1-", "TCFMG_M": "M"}
    lot_size = dd(list)  # (lot,size) -> [ {MgO,..} ]
    for fp in core_config.source_files(cfg, "material_cfmg"):
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for i, row in enumerate(wb.active.iter_rows(values_only=True)):
            if i < 2:
                continue
            lot, g = txt(row[2]), txt(row[3])
            if not lot or g not in gm:
                continue
            lot_size[(lot, g)].append({"date": str(row[1])[:10],
                                        "MgO": num(row[41]), "SiO2": num(row[42]), "Fe2O3": num(row[39])})
    per = {v: [] for v in gm.values()}
    for (lot, g), recs in lot_size.items():
        d = min((r["date"] for r in recs if r["date"]), default="")
        m = {}
        for a in ("MgO", "SiO2", "Fe2O3"):
            vals = [r[a] for r in recs if r[a] is not None]
            m[a] = float(np.mean(vals)) if vals else None
        if d:
            per[gm[g]].append((dt(d), m))
    for k in per:
        per[k].sort(key=lambda x: x[0])
    return per


def material_composite_ref(per, t):
    from datetime import timedelta
    if t is None:
        return None
    # 본체와 같은 창을 독립으로 적는다 — 실측 시간차(중앙 16.0일·P95 44.7일) 기준
    lo, hi = t - timedelta(days=45), t
    bom = {"5-3": 0.15, "3-1": 0.30, "1-": 0.30, "M": 0.03}
    sizes = {}
    for g, series in per.items():
        win = [m for (d, m) in series if lo <= d < hi]
        if not win:
            continue
        sizes[g] = {a: float(np.mean([m[a] for m in win if m[a] is not None]))
                     for a in ("MgO", "SiO2", "Fe2O3")
                     if any(m[a] is not None for m in win)}
    if not sizes:
        return {"입도수": 0}
    out = {"입도수": len(sizes)}
    for a in ("MgO", "SiO2", "Fe2O3"):
        s = sum(bom[g] * gm[a] for g, gm in sizes.items() if a in gm)
        out[a] = s if any(a in gm for gm in sizes.values()) else None
    return out


def read_dry_furnace(cfg):
    """건조로 {정시: [TI01..06]} 독립 재구성."""
    if "dry_furnace" not in cfg.get("sources", {}):
        return None
    import openpyxl
    out = {}
    for fp in core_config.source_files(cfg, "dry_furnace"):
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for i, row in enumerate(wb.active.iter_rows(values_only=True)):
            if i < 1:
                continue
            d, t = str(row[1])[:10], str(row[3]).strip()
            if len(t) == 4:
                t = "0" + t
            try:
                when = datetime.strptime(f"{d} {t[:5]}", "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            out[when] = [num(row[c]) for c in (4, 5, 6, 7, 8, 9)]
    return out


def read_dry_plants(cfg):
    """건조로 원본 설비명(3번째 열)의 앞머리 'B숫자' → 공장 집합. 본체 core_products 를 쓰지 않고 독립으로 읽는다."""
    if "dry_furnace" not in cfg.get("sources", {}):
        return None
    import openpyxl
    plants = set()
    for fp in core_config.source_files(cfg, "dry_furnace"):
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for i, row in enumerate(wb.active.iter_rows(values_only=True)):
            if i < 1 or len(row) < 3:
                continue
            m = re.match(r"\s*(B\d)", str(row[2] or ""))
            if m:
                plants.add(m.group(1))
    return plants


def dry_ref(by_hour, t_in):
    from datetime import timedelta
    if t_in is None:
        return None
    start = t_in.replace(minute=0, second=0, microsecond=0)
    zone_vals = [[] for _ in range(6)]
    matched = 0
    for k in range(24):
        rec = by_hour.get(start + timedelta(hours=k))
        if rec is None:
            continue
        matched += 1
        for zi in range(6):
            if rec[zi] is not None:
                zone_vals[zi].append(rec[zi])
    if matched == 0:
        return {"창시간수": 0}
    zm = [(sum(v) / len(v) if v else None) for v in zone_vals]
    present = [x for x in zm if x is not None]
    return {"창시간수": matched, "존": zm,
            "피크": max(present) if present else None,
            "전체": (sum(present) / len(present)) if present else None}


def read_weather(cfg):
    station = str(cfg.get("weather_station") or "").strip()
    by_hour = {}
    for p in core_config.source_files(cfg, "weather"):
        with open(p, encoding="cp949", newline="") as fh:
            rows = list(csv.reader(fh))
        for row in rows[1:]:
            if not any(c.strip() for c in row):
                continue
            if station and row[WCSV["station"]].strip() != station:
                continue
            when = ptime(row[WCSV["time"]])
            if when:
                by_hour.setdefault(when, (num(row[WCSV["temp"]]), num(row[WCSV["humidity"]])))
    return by_hour


def g2_shot_weather(cfg, by_hour):
    """(로트,shape)-> [성형샷 시각의 기온] (mapping 은 dataset 이 아닌 G2 특성에서)."""
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=lambda m: None)
    raw = defaultdict(lambda: {"code": None, "temps": []})
    for t in tables:
        cl, cc, ct = t.index("lot"), t.index("code"), t.index("time")
        for _er, row in t.iter_rows():
            lot = txt(row[cl])
            if not lot:
                continue
            when = dt(row[ct])
            if when is None:
                continue
            wx = by_hour.get(when.replace(minute=0, second=0, microsecond=0))
            raw[(lot, txt(row[cc]))]["code"] = txt(row[cc])
            raw[(lot, txt(row[cc]))]["temps"].append(wx[0] if wx else None)
    return raw


def main():
    parser = argparse.ArgumentParser(description="통합 Dataset 독립 검증")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--group2-json", required=True, help="shape mapping 용")
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    H = {n: i for i, n in enumerate(data["dataset_headers"])}
    rows = {(r[H["로트번호"]], r[H["제품"]], r[H["표준shape"]]): r for r in data["dataset"]}

    g2map = json.loads(Path(args.group2_json).read_text(encoding="utf-8"))
    shape_by_code = {r[0]: r[4] for r in g2map["mapping"]}
    product_by_code = {r[0]: r[1] for r in g2map["mapping"]}

    checks = []
    filtered = data["scope"]["filtered_out"]

    # 원본 독립 수집
    g3, g3c = read_group_lotshape(cfg, "group3", ["green_density"])
    g4, g4c = read_group_lotshape(cfg, "group4", ["bulk_density", "porosity", "ccs"])
    g1 = read_g1_lot(cfg)
    by_hour = read_weather(cfg)
    g2raw = g2_shot_weather(cfg, by_hour)
    g2_keys = {(lot, product_by_code.get(v["code"], ""), shape_by_code.get(v["code"], ""))
               for (lot, _c), v in g2raw.items()}

    # 1. universe
    universe = set(g2_keys) | set(g3) | set(g4)
    exp_universe = len(universe)
    ok = exp_universe == data["scope"]["universe_keys"] and len(rows) + filtered == exp_universe
    checks.append(["Universe 키 (G2·G3·G4 합집합)", "PASS" if ok else "FAIL",
                   f"재계산 {exp_universe}, Dataset universe {data['scope']['universe_keys']}, 행 {len(rows)} + 필터제외 {filtered}"])

    # 2. 키 중복
    dup = len(data["dataset"]) - len(rows)
    checks.append(["키 중복 없음", "PASS" if dup == 0 else "FAIL", f"행 {len(data['dataset'])}, 고유 {len(rows)}"])

    # 3. 소지비중 재현 (G3)
    bad = []
    for key, r in rows.items():
        if r[H["G3연결"]] != "Y":
            continue
        em, emin, emax = stat3(g3[key]["green_density"])
        if not (close(em, r[H["소지비중_평균"]]) and close(emin, r[H["소지비중_최소"]]) and close(emax, r[H["소지비중_최대"]])):
            bad.append(key)
    checks.append(["소지비중 평균·최소·최대 재현 (G3)", "PASS" if not bad else "FAIL",
                   f"G3연결 행 전부 일치" if not bad else f"불일치 {bad[:3]}"])

    # 4. 최종품질 재현 (G4)
    bad = []
    for key, r in rows.items():
        if r[H["G4연결"]] != "Y":
            continue
        for role, col in (("bulk_density", "부피비중_평균"), ("porosity", "기공률_평균"), ("ccs", "압축강도_평균")):
            if not close(mean(g4[key][role]), r[H[col]]):
                bad.append((key, col))
    # 4b. 제품 화학성분 재현 (G4 원본 성분 ↔ Dataset)
    if "제품_MgO_평균" in H:
        chem_map = [("chem_MgO", "제품_MgO_평균"), ("chem_TC", "제품_TC_평균"),
                    ("chem_Al2O3", "제품_Al2O3_평균"), ("chem_SiO2", "제품_SiO2_평균"),
                    ("chem_CaO", "제품_CaO_평균"), ("chem_Fe2O3", "제품_Fe2O3_평균")]
        g4chem, _ = read_group_lotshape(cfg, "group4", [r for r, _ in chem_map])
        cbad = []
        for key, r in rows.items():
            vals = g4chem.get(key, {})
            for role, col in chem_map:
                exp = mean(vals.get(role, []))
                if not close(exp, r[H[col]]):
                    cbad.append((key, col))
        checks.append(["제품 화학성분 재현 (G4)", "PASS" if not cbad else "FAIL",
                       "성분 6종(MgO·T.C·Al2O3·SiO2·CaO·Fe2O3) 전부 일치" if not cbad else f"불일치 {cbad[:3]}"])

    checks.append(["부피비중·기공률·압축강도 평균 재현 (G4)", "PASS" if not bad else "FAIL",
                   "G4연결 행 전부 일치" if not bad else f"불일치 {bad[:3]}"])

    # 5. 혼련물온도 재현 (G1 로트 단위)
    bad = []
    for key, r in rows.items():
        if r[H["G1연결"]] != "Y":
            continue
        lot = key[0]
        if not close(g1[lot]["혼련물온도_평균"], r[H["혼련물온도_평균"]]):
            bad.append(key)
    checks.append(["혼련물온도_평균 재현 (G1 로트 단위)", "PASS" if not bad else "FAIL",
                   "G1연결 행 전부 일치" if not bad else f"불일치 {bad[:3]}"])

    # 5-b. 혼련기 라벨 재현 + 음수 온도 잔존 없음 (2026-11-04)
    bad = []
    neg = 0
    for key, r in rows.items():
        if r[H["G1연결"]] != "Y":
            continue
        if g1[key[0]]["혼련기"] != r[H["혼련기"]]:
            bad.append((key, g1[key[0]]["혼련기"], r[H["혼련기"]]))
        t = r[H["혼련물온도_평균"]]
        if t is not None and t <= 0:
            neg += 1
        # 2026-11-09: (1) 상한 150℃ — 로트 평균이 상한을 넘으면 규칙이 안 걸린 것
        b1 = r[H["바인더온도_평균"]] if "바인더온도_평균" in H else None
        if b1 is not None and b1 > 150:
            neg += 1
    checks.append(["혼련기 라벨 재현 · 계측실패 잔존 없음", "PASS" if not bad and not neg else "FAIL",
                   f"G1연결 행 전부 일치 · 혼련물온도 ≤0 · 바인더온도(1) >150 평균 0건" if not bad and not neg
                   else f"라벨 불일치 {len(bad)} {bad[:3]} · 계측실패 잔존 평균 {neg}"])

    # 5a. 혼련 추가 변수 재현 (바인더온도·투입 소요시간)
    if "바인더온도_평균" in H:
        gse = read_g1_stat_extra(cfg)
        ebad = []
        for key, r in rows.items():
            if r[H["G1연결"]] != "Y":
                continue
            e = gse.get(key[0], {})
            for col in ("바인더온도_평균", "바인더온도2_평균", "바인더온도12_평균",
                        "원료투입_소요시간_평균", "액상투입_소요시간_평균"):
                if col not in H:
                    ebad.append((key, f"{col} 열 없음"))
                    continue
                if not close(e.get(col), r[H[col]]):
                    ebad.append((key, col))
        checks.append(["혼련 추가 변수 재현 (바인더온도 1·2·평균·투입소요)", "PASS" if not ebad else "FAIL",
                       "G1연결 행 전부 일치" if not ebad else f"불일치 {ebad[:3]}"])

    # 5b. 혼련물 입도 재현 (로트 단위, 소스 있을 때만)
    kp = read_knead_psd_lot(cfg)
    if kp is not None and "혼련입도_1.00mm이상_평균" in H:
        bad = []
        raw_sum = sum(e["검사행수"] for e in kp.values())
        for key, r in rows.items():
            if r[H["혼련입도연결"]] != "Y":
                continue
            k = kp.get((key[0], key[1]))
            if not k:
                bad.append((key, "재계산 없음"))
                continue
            if not close(k["혼련입도_1.00mm이상_평균"], r[H["혼련입도_1.00mm이상_평균"]]) \
               or not close(k["혼련입도_0.075mm이하_평균"], r[H["혼련입도_0.075mm이하_평균"]]):
                bad.append((key, "입도 평균 불일치"))
        # 각 로트 검사행이 shape 수만큼 복제되므로, 한 로트의 모든 shape 행이 같은 검사행수를 갖는지로 곱 방지 확인
        by_lot = defaultdict(set)
        for key, r in rows.items():
            if r[H["혼련입도연결"]] == "Y":
                by_lot[(key[0], key[1])].add(r[H["혼련입도_검사행수"]])
        mult_ok = all(len(v) == 1 for v in by_lot.values())  # 한 로트의 모든 shape 행이 같은 검사행수
        checks.append(["혼련물 입도 재현 (로트 단위)", "PASS" if not bad and mult_ok else "FAIL",
                       f"연결(로트+제품) {len(by_lot)}, 원본검사행 {raw_sum}; "
                       + ("전부 일치, shape 복제 일관" if not bad and mult_ok else f"불일치 {bad[:3]}")])

    # 5c. 원료(CFMG) 대표값 재현 (시간창 표본, 소스 있을 때만)
    mper = read_material_cfmg(cfg)
    if mper is not None and "원료_MgO_가중" in H:
        bad, checked = [], 0
        for key, r in list(rows.items()):
            if r[H["원료연결"]] != "Y" or checked >= 60:
                continue
            t = ptime(r[H["혼련최초시작"]]) or ptime(r[H["생산시작"]]) or ptime(r[H["G3최초채취"]])
            ref = material_composite_ref(mper, t)
            if not ref:
                bad.append((key, "재계산 없음"))
                continue
            if ref["입도수"] != r[H["원료_창내입도수"]]:
                bad.append((key, f"입도수 {ref['입도수']} != {r[H['원료_창내입도수']]}"))
            for a, col in (("MgO", "원료_MgO_가중"), ("SiO2", "원료_SiO2_가중"), ("Fe2O3", "원료_Fe2O3_가중")):
                if not close(ref.get(a), r[H[col]]):
                    bad.append((key, f"{col} {r[H[col]]} != {ref.get(a)}"))
            checked += 1
        checks.append(["원료(CFMG) 대표값 재현 (시간창 표본)", "PASS" if not bad else "FAIL",
                       f"표본 {checked}개 검증; " + ("전부 일치" if not bad else f"불일치 {bad[:3]}")])

    # 5d. 건조로 온도 재현 (시간창 표본, 소스 있을 때만)
    dby = read_dry_furnace(cfg)
    if dby is not None and "건조로_전체_평균" in H:
        bad, checked = [], 0
        for key, r in list(rows.items()):
            if r[H["건조로연결"]] != "Y" or checked >= 60:
                continue
            t = ptime(r[H["생산종료"]]) or ptime(r[H["G3최초채취"]])
            ref = dry_ref(dby, t)
            if not ref:
                bad.append((key, "재계산 없음"))
                continue
            if ref["창시간수"] != r[H["건조로_창시간수"]]:
                bad.append((key, f"창시간수 {ref['창시간수']} != {r[H['건조로_창시간수']]}"))
            for zi, zcol in enumerate(["건조로_TI01_평균", "건조로_TI02_평균", "건조로_TI03_평균",
                                       "건조로_TI04_평균", "건조로_TI05_평균", "건조로_TI06_평균"]):
                if not close(ref["존"][zi], r[H[zcol]]):
                    bad.append((key, f"{zcol} {r[H[zcol]]} != {ref['존'][zi]}"))
            if not close(ref["피크"], r[H["건조로_피크_평균"]]) or not close(ref["전체"], r[H["건조로_전체_평균"]]):
                bad.append((key, "피크/전체 불일치"))
            checked += 1
        checks.append(["건조로 온도 재현 (시간창 표본)", "PASS" if not bad else "FAIL",
                       f"표본 {checked}개 검증; " + ("전부 일치" if not bad else f"불일치 {bad[:3]}")])

    # 5e. 건조로 공장 일치 — 건조로 원본의 공장과 같은 공장 로트만 연결돼야 한다(2026-11-17).
    #     B5·B6 로트에 B7 건조로 값이 붙던 결함의 재발 방지. 공장 공백 로트도 연결되면 안 된다.
    dplants = read_dry_plants(cfg)
    if dplants is not None and "건조로연결" in H and "공장" in H:
        linked = [r for r in rows.values() if r[H["건조로연결"]] == "Y"]
        wrong = [(k, r[H["공장"]]) for k, r in rows.items()
                 if r[H["건조로연결"]] == "Y" and r[H["공장"]] not in dplants]
        missed = sum(1 for r in rows.values()
                     if r[H["공장"]] in dplants and r[H["건조로연결"]] != "Y"
                     and (r[H["생산종료"]] or r[H["G3최초채취"]]))
        other = Counter(r[H["공장"]] or "(공백)" for r in rows.values() if r[H["공장"]] not in dplants)
        checks.append(["건조로 공장 일치", "PASS" if not wrong else "FAIL",
                       f"건조로 공장 {sorted(dplants)} · 연결 {len(linked)} · 타공장·공백 연결 {len(wrong)}"
                       + (f" {wrong[:3]}" if wrong else "")
                       + f" · 미연결(타공장·공백) {dict(other)} · 같은 공장인데 미연결 {missed}"])

    # 6. 성형시점 기상 재현 (기상 CSV + G2 샷 시각)
    wx_by_key = defaultdict(list)
    for (lot, code), v in g2raw.items():
        wx_by_key[(lot, product_by_code.get(code, ""), shape_by_code.get(code, ""))].extend(v["temps"])
    bad = []
    for key, r in rows.items():
        if r[H["G2연결"]] != "Y":
            continue
        if not close(mean(wx_by_key[key]), r[H["성형_기온_평균"]]):
            bad.append(key)
    checks.append(["성형시점 기온_평균 재현 (기상+G2)", "PASS" if not bad else "FAIL",
                   "G2연결 행 전부 일치" if not bad else f"불일치 {bad[:3]}"])

    # 7. 온습도_출처 규칙
    bad = []
    for key, r in rows.items():
        meas = r[H["공장온도_측정_평균"]]
        est = r[H["성형_기온_평균"]]
        exp = "MEASURED" if meas is not None else ("ESTIMATED" if est is not None else "MISSING")
        if r[H["온습도_출처"]] != exp:
            bad.append(key)
        final_exp = meas if meas is not None else est
        if not close(r[H["공장온도_종합"]], final_exp):
            bad.append((key, "종합"))
    checks.append(["온습도 출처·종합값 규칙", "PASS" if not bad else "FAIL",
                   "전부 규칙대로" if not bad else f"불일치 {bad[:3]}"])

    # 8. 검사행 곱 방지: Dataset 의 G3/G4 검사행수 합 == 원본 유효행수
    g3_sum = sum(r[H["G3검사행수"]] or 0 for r in data["dataset"])
    g4_sum = sum(r[H["G4검사행수"]] or 0 for r in data["dataset"])
    raw_g3 = sum(g3c.values())
    raw_g4 = sum(g4c.values())
    # 필터로 빠진 행 때문에 <= 가 될 수 있음(필터 0이면 ==)
    ok = (g3_sum == raw_g3 and g4_sum == raw_g4) if filtered == 0 else (g3_sum <= raw_g3 and g4_sum <= raw_g4)
    checks.append(["검사행 곱 방지 (원본행수 보존)", "PASS" if ok else "FAIL",
                   f"G3 Dataset합 {g3_sum} / 원본 {raw_g3}; G4 {g4_sum} / {raw_g4}"])

    # 8b. 바인더유형 매핑 재현 (배합코드 → 일액형/이액형, 별칭 96→9)
    if "바인더유형" in H and "binder_type" in cfg.get("sources", {}):
        bfiles = core_config.source_files(cfg, "binder_type")
        if bfiles:
            bschema = core_config.load_schema("binder_type")
            # 같은 배합코드가 제품에 따라 유형이 다르므로 제품별로 분리해 독립 재구성
            default_product = next(iter(core_products.product_table(cfg)), "")
            bmap = {}
            for bpath in bfiles:
                btable = core_sources.load_xlsx(bpath, bschema, log=lambda m: None)
                bri, bbi = btable.index("recipe_code"), btable.index("binder_type")
                bpi = btable.index("product") if btable.has_role("product") else None
                for _, br in btable.iter_rows():
                    c, t = core_sources.norm(br[bri]), core_sources.norm(br[bbi])
                    pr = core_sources.norm(br[bpi]) if bpi is not None else ""
                    if not pr:
                        pr = default_product
                    if c and t:
                        bmap.setdefault(pr, {})[c] = t
            aliases = {"96": "9"}

            def _cls(recipe, product):
                s = (recipe or "").strip()
                if not s:
                    return "미상"
                table = bmap.get(product)
                if table is None:
                    return "미매핑"
                toks = [aliases.get(x.strip(), x.strip()) for x in s.split("|") if x.strip()]
                ts = {table.get(x) for x in toks}
                if None in ts:
                    return "미매핑"
                if ts == {"일액형"}:
                    return "일액형"
                if ts == {"이액형"}:
                    return "이액형"
                return "혼재"

            bbad = [(r[H["로트번호"]], r[H["제품"]], r[H["표준shape"]], r[H["배합"]], r[H["바인더유형"]])
                    for r in data["dataset"]
                    if _cls(r[H["배합"]], r[H["제품"]]) != r[H["바인더유형"]]]
            dist = {}
            for r in data["dataset"]:
                dist[r[H["바인더유형"]]] = dist.get(r[H["바인더유형"]], 0) + 1
            checks.append(["바인더유형 매핑 재현 (배합코드→유형, 별칭 96→9)",
                           "PASS" if not bbad else "FAIL",
                           f"전 행 일치 · 분포 {dist}" if not bbad else f"불일치 {bbad[:3]}"])

    # 9. 연결상태·품질점수 범위
    bad = []
    for r in data["dataset"]:
        links = (r[H["G1연결"]] == "Y") + (r[H["G2연결"]] == "Y") + (r[H["G3연결"]] == "Y") + (r[H["G4연결"]] == "Y")
        exp_state = "COMPLETE" if links == 4 else "PARTIAL" if links >= 2 else "MINIMAL"
        if r[H["연결그룹수"]] != links or r[H["연결상태"]] != exp_state:
            bad.append((r[H["로트번호"]], r[H["제품"]], r[H["표준shape"]]))
        q = r[H["데이터품질점수"]]
        if q is None or not (0 <= q <= 100):
            bad.append(("품질범위", r[H["로트번호"]]))
    checks.append(["연결상태·품질점수", "PASS" if not bad else "FAIL",
                   "전부 규칙대로, 점수 0~100" if not bad else f"불일치 {bad[:3]}"])

    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 일치" if overall else "불일치 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    Path(args.input_json).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(3)
