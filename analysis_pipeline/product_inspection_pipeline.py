"""제품검사(후공정 검사) 시료 단위 산출물 + 규격 이력표.

목적 (2026-11-30 사용자 요청)
- 로트와 연결되지 않은 시료까지 **모든 제품검사 결과**를 조회해 규격 이탈을 찾는다(MES 「제품 검사실적조회」 와 같은 정보).
- 그래프에 원할 때 규격선을 그린다.

규격 출처 (사용자 결정 2026-11-30 — MES 규격 행으로 일원화)
- 후공정 검사 All 양식은 시료마다 위 행에 그 시료의 규격(하한 · 상한)을 적는다. 시료는 **그 시료의 규격 행으로 판정**한다 —
  기간 중 규격이 바뀌어도 그 시점 규격으로 판정된다.
- 규격 행이 없는 커밋본 G4(M-25FR · MY-H53, ~2026-08)는 2023-08~2026-07 검사 All 을 받기 전까지 quality_specs 로 판정하고
  「판정근거 = quality_specs(임시)」 로 남긴다(M-25FR 은 규격 행과 같은 값 — 2026-11-25 대조).

시료 범위
- 검사 All 의 모든 시료(요약 5행 제외) + 커밋본 G4 시료. 겹치는 시료(의뢰번호 + 자재코드 + 차수)는 커밋본 값을 쓴다
  (2026-11-25 사용자 결정 (가) — G4 집계와 같은 규칙).
- 로트 연결은 group4_feature_pipeline.recover_lot 그대로(원본 LotNo → 비고 로트번호 → 비고 의뢰번호). 연결 못 하면 「미연결」.

값은 바꾸지 않는다. 판정 = 측정값 < 하한 → 이탈, > 상한 → 이탈, 그 밖 → 적합. 규격 칸이 비면 「규격없음」, 측정값이 비면 「미측정」.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import drm_extract as core_dx  # noqa: E402
from analysis_pipeline.core import g4_all as core_g4_all  # noqa: E402
from analysis_pipeline.core import lot_infer as core_lot_infer  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402
from analysis_pipeline.group4_feature_pipeline import LOT_PATTERN, as_dt, number, recover_lot, text  # noqa: E402

# 항목: (표시 이름, All 머리글(블록__항목), 커밋본 G4 머리글, quality_specs 키 — 커밋본 임시 판정용)
ITEMS = [
    ("기공률", "물성__기공율", "물성__기공율", "기공률_평균"),
    ("부피비중", "물성__부피비중", "물성__부피비중", "부피비중_평균"),
    ("압축강도", "물성__압축강도", "물성__압축강도", "압축강도_평균"),
    ("열간곡강도", "물성__열간곡강도 (at 1400℃)", "물성__열간곡강도 (at 1400℃)", "열간곡강도_평균"),
    ("MgO", "성분__MgO", "성분__MgO", "제품_MgO_평균"),
    ("F.C", "성분__F.C", "성분__F.C", None),
    ("T.C", "성분__T.C", "성분__T.C", "제품_TC_평균"),
    ("Al2O3", "성분__Al2O3", "성분__Al2O3", "제품_Al2O3_평균"),
    ("SiO2", "성분__SiO2", "성분__SiO2", "제품_SiO2_평균"),
    ("CaO", "성분__CaO", "성분__CaO", None),
    ("Fe2O3", "성분__Fe2O3", "성분__Fe2O3", None),
    ("Ig-loss", "성분__Ig-loss", "성분__Ig-loss", None),
]
INFO = {"req": "의뢰번호", "material": "자재코드", "customer": "고객사", "lot": "생산 LotNo.", "recipe": "배합명",
        "round": "검사 차수", "eval": "평가", "inspect_type": "검사유형", "retest": "재검사", "molder": "성형설비명",
        "req_time": "의뢰일시", "sample": "채취일자", "inspect": "검사일자", "memo": "비고",
        # 공장 연결 ①②(2026-12-14) — 품질관리 DB 를 펼친 All 에만 있다(core/qm_g4 추가 칸). 없으면 None.
        "molding_req": "추가__성형검사 의뢰번호", "src_req": "추가__재분석 원 의뢰번호"}
# 고객사 제출용에서 빼는 검사유형 — 사내 참고에만 들어간다(사용자 결정 2026-11-30)
CUSTOMER_EXCLUDE_TYPES = {"TEST", "실로 TEST"}


def _t(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _key(req, material, rnd) -> tuple:
    return (_t(req), _t(material), _t(rnd))


def verdict(value, lo, hi) -> str:
    if lo is None and hi is None:
        return "규격없음"
    if value is None:
        return "미측정"
    if lo is not None and value < lo:
        return "이탈"
    if hi is not None and value > hi:
        return "이탈"
    return "적합"


def _all_sources(cfg):
    """검사 All 양식 행(머리글 2행 포함)의 출처 목록 [(원본 표지, 행)]. G4 가 DB 원본(C1 — config.db_sources.group4)이면
    DB 에서 All 양식을 바로 짓고(core/db_source.g4_all_rows), 아니면 지금까지처럼 _drm_extract 추출본을 읽는다."""
    from analysis_pipeline.core import db_source as core_db_source
    project = Path(cfg["project_dir"])
    out = []
    for p in core_config.source_files(cfg, "group4"):
        if isinstance(p, core_db_source.DbSource):
            out.append((p, core_db_source.g4_all_rows(p)[0]))
        elif "_All_" in p.name:
            out.append((p, core_dx.load_extract(project / "outputs" / "_drm_extract" / (p.name + ".json"))["rows"]))
    return out


def read_all_samples(cfg):
    """검사 All 추출본 → 시료(위 행 규격 + 아래 행 측정값). 추출본(.json)에서 직접 읽는다 — 실행용 사본은 규격 행을 버린다."""
    project = Path(cfg["project_dir"])
    out = []
    for snap_path, rows in _all_sources(cfg):
        heads = core_sources.combine_headers([rows[0], rows[1]])
        a = {h: i for i, h in enumerate(heads)}
        named = {it[1] for it in ITEMS}
        pairs, _ = core_g4_all.pairs(rows)
        for top, bot, excel_row in pairs:
            rec = {"file": snap_path.name, "excel_row": excel_row, "spec_source": "MES 규격행"}
            for k, h in INFO.items():
                rec[k] = top[a[core_sources.norm(h)]] if core_sources.norm(h) in a else None
            for name, h_all, _h_old, _q in ITEMS:
                i = a[core_sources.norm(h_all)]
                hi = None
                if i + 1 < len(heads) and heads[i + 1].split("__")[0] == h_all.split("__")[0] and heads[i + 1] not in named:
                    hi = number(top[i + 1])
                rec[f"{name}"] = number(bot[i])
                rec[f"{name}_하한"] = number(top[i])
                rec[f"{name}_상한"] = hi
            out.append(rec)
    return out


def read_committed_samples(cfg, spec_doc):
    """커밋본 G4(규격 행 없음) → 시료. 판정 규격은 quality_specs(임시)."""
    import openpyxl
    out = []
    for fp in core_config.source_files(cfg, "group4"):
        if "_All_" in fp.name or type(fp).__name__ == "DbSource":
            continue
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        it = wb.active.iter_rows(values_only=True)
        heads = core_sources.combine_headers([next(it), next(it)])
        a = {h: i for i, h in enumerate(heads)}
        for excel_row, r in enumerate(it, start=3):
            if not r or not _t(r[0]).isdigit():
                continue
            rec = {"file": fp.name, "excel_row": excel_row, "spec_source": "quality_specs(임시)"}
            for k, h in INFO.items():
                hn = core_sources.norm(h)
                rec[k] = r[a[hn]] if hn in a and a[hn] < len(r) else None
            product, _shape = core_products.split_material(cfg, _t(rec["material"]))
            specs = core_products.resolve_specs(spec_doc, product)
            for name, _h_all, h_old, qkey in ITEMS:
                i = a.get(core_sources.norm(h_old))
                rec[name] = number(r[i]) if i is not None and i < len(r) else None
                sp = specs.get(qkey) if qkey else None
                rec[f"{name}_하한"] = sp.get("min") if sp else None
                rec[f"{name}_상한"] = sp.get("max") if sp else None
            out.append(rec)
        wb.close()
    return out


def build(cfg, spec_doc):
    committed = read_committed_samples(cfg, spec_doc)
    seen = {_key(r["req"], r["material"], r["round"]) for r in committed}
    all_s = read_all_samples(cfg)
    added = [r for r in all_s if _key(r["req"], r["material"], r["round"]) not in seen]
    # 겹치는 시료: 측정값은 커밋본 값(G4 집계와 같은 규칙)이지만, 규격은 All 의 MES 규격 행을 쓴다
    # (규격 출처 일원화 — 같은 시료에 MES 규격 행이 있으면 quality_specs 를 쓰지 않는다, 2026-11-30)
    all_by_key = {_key(r["req"], r["material"], r["round"]): r for r in all_s}
    for r in committed:
        a = all_by_key.get(_key(r["req"], r["material"], r["round"]))
        if a is None:
            continue
        for name, *_ in ITEMS:
            r[f"{name}_하한"], r[f"{name}_상한"] = a[f"{name}_하한"], a[f"{name}_상한"]
        r["spec_source"] = "MES 규격행"
        r["molding_req"], r["src_req"] = a.get("molding_req"), a.get("src_req")   # 공장 연결 ①② 칸도 All 에서
    samples = committed + added

    # 의뢰번호 → 로트 (G4 집계와 같은 출처: LotNo 적힌 시료 + G3 제품검사 의뢰번호)
    req_to_lot = defaultdict(set)
    for r in samples:
        if LOT_PATTERN.fullmatch(_t(r["lot"])):
            req_to_lot[_t(r["req"])].add(_t(r["lot"]))
    g3 = core_sources.load_source(core_config.source_files(cfg, "group3"), core_config.load_schema("group3"),
                                  log=lambda m: None)
    lot_plant = {}
    req_plant = defaultdict(set)   # 공장 연결 ① — G3 성형검사 의뢰번호 → 성형기 공장
    for table in g3:
        i_f = table.index("final_req_no") if table.has_role("final_req_no") else None
        i_l, i_m = table.index("lot"), table.index("molder")
        i_r = table.index("req_no")
        for _er, row in table.iter_rows():
            p = core_products.plant_of(text(row[i_m]))
            if p and text(row[i_r]):
                req_plant[text(row[i_r])].add(p)
            lot = text(row[i_l])
            if not LOT_PATTERN.fullmatch(lot):
                continue
            if i_f is not None and text(row[i_f]):
                req_to_lot[text(row[i_f])].add(lot)
            p = core_products.plant_of(text(row[i_m]))
            if p:
                lot_plant.setdefault(lot, p)

    rows = []
    staged = []
    for r in samples:
        raw = _t(r["lot"])
        lot, src = raw, "원본"
        if not LOT_PATTERN.fullmatch(raw):
            if raw:
                # LotNo 칸에 값이 있는데 로트 꼴(P형)이 아님(S형 260722S0013 등) → 로트에서 제외(사용자 결정 2026-11-30)
                lot, src = "", "LotNo비정형"
            else:
                lot, src = recover_lot(r["memo"], req_to_lot)
                if not LOT_PATTERN.fullmatch(lot):
                    lot, src = "", "미연결"
        staged.append([lot, src])
    # 연속추정 — G4 집계와 같은 함수(core/lot_infer). 같은 파일 · 같은 자재코드 연속 묶음 · 알려진 로트 1개 · 같은 날
    inferred = core_lot_infer.infer_same_day([
        {"file": r["file"], "row": r["excel_row"], "material": _t(r["material"]), "lot": staged[i][0],
         "lotno_raw": _t(r["lot"]), "day": as_dt(r["sample"])}
        for i, r in enumerate(samples)])
    for i, lot in inferred.items():
        staged[i] = [lot, core_lot_infer.SOURCE]
    # 공장 정하기(2026-12-14 사용자 승인 · LOG 86): 성형설비명 → 연결 로트의 G3 성형기 → ① 성형검사 의뢰번호의 G3 성형기
    # → ② 재분석 원 의뢰(앞 셋으로 공장이 정해진 의뢰 · 한 단계만) → 미상. 공장이 둘 이상 나오면 그 근거는 쓰지 않는다.
    # 비고 9자리 의뢰번호(③) · 같은 날 성형검사 추정(④)은 넣지 않는다(사용자 12-14).
    plants = []
    for r, (lot, _src) in zip(samples, staged):
        p = core_products.plant_of(_t(r["molder"]))
        how = "성형설비"
        if not p and lot_plant.get(lot):
            p, how = lot_plant[lot], "로트"
        if not p:
            cand = req_plant.get(_t(r.get("molding_req")), set())
            if len(cand) == 1:
                p, how = next(iter(cand)), "성형검사의뢰"
        plants.append([p, how if p else ""])
    plant_of_req = defaultdict(set)
    for r, (p, _how) in zip(samples, plants):
        if p:
            plant_of_req[_t(r["req"])].add(p)
    for r, pl in zip(samples, plants):
        if not pl[0] and _t(r.get("src_req")):
            cand = plant_of_req.get(_t(r.get("src_req")), set())
            if len(cand) == 1:
                pl[:] = [next(iter(cand)), "원의뢰"]
    for r, (lot, src), (plant, plant_how) in zip(samples, staged, plants):
        product, shape = core_products.split_material(cfg, _t(r["material"]))
        molder = _t(r["molder"])
        plant, plant_how = plant or "미상", plant_how or "미상"
        sample_dt = as_dt(r["sample"])
        rec = {
            "의뢰번호": _t(r["req"]), "자재코드": _t(r["material"]), "제품": product, "표준shape": shape,
            "검사차수": _t(r["round"]), "고객사": _t(r["customer"]), "배합명": _t(r["recipe"]),
            "원본LotNo": _t(r["lot"]), "로트번호": lot, "로트연결": src,
            # 고객제출 = 생산 LotNo 칸에 로트(P형)가 적힌 시료 중 TEST · 실로 TEST 가 아닌 것(사용자 결정 2026-11-30).
            # 사내 참고 = 로트에 연결된 시료 전체(고객제출 포함) — 따로 구분하지 않는다.
            "고객제출": "Y" if src == "원본" and _t(r["inspect_type"]) not in CUSTOMER_EXCLUDE_TYPES else "",
            "성형설비": molder, "공장": plant, "공장근거": plant_how,
            "성형검사의뢰번호": _t(r.get("molding_req")), "원의뢰번호": _t(r.get("src_req")),
            "의뢰일시": _t(r["req_time"]), "채취일": sample_dt.isoformat(sep=" ") if sample_dt else _t(r["sample"]),
            "검사일": _t(r["inspect"]), "평가": _t(r["eval"]), "검사유형": _t(r["inspect_type"]),
            "재검사": _t(r["retest"]), "비고": _t(r["memo"]),
            "판정근거": r["spec_source"], "원본파일": r["file"], "원본행": r["excel_row"],
        }
        dev = []
        for name, *_ in ITEMS:
            v, lo, hi = r[name], r[f"{name}_하한"], r[f"{name}_상한"]
            rec[name] = v
            rec[f"{name}_하한"] = lo
            rec[f"{name}_상한"] = hi
            vd = verdict(v, lo, hi)
            rec[f"{name}_판정"] = vd
            if vd == "이탈":
                dev.append(name)
        rec["이탈항목"] = " | ".join(dev)
        rec["이탈항목수"] = len(dev)
        rows.append(rec)
    rows.sort(key=lambda x: (x["채취일"], x["의뢰번호"], x["검사차수"]))
    return rows, {"커밋본": len(committed), "All": len(all_s), "All_중_커밋본과_겹침": len(all_s) - len(added)}


def spec_history(rows):
    """재질 · 항목별 규격 이력: (하한, 상한)이 같은 연속 구간 → [재질, 항목, 하한, 상한, 시작채취일, 끝채취일, 시료수, 근거]."""
    by = defaultdict(list)
    for r in rows:
        if not r["제품"] or r["판정근거"] != "MES 규격행":
            continue
        for name, *_ in ITEMS:
            lo, hi = r[f"{name}_하한"], r[f"{name}_상한"]
            if lo is None and hi is None:
                continue
            by[(r["제품"], name)].append((r["채취일"], lo, hi))
    out = []
    for (prod, name), recs in sorted(by.items()):
        # 채취일로만 정렬한다(같은 날은 원래 순서 — 안정 정렬). 튜플 전체로 정렬하면 같은 날 하한·상한 중 한쪽이
        # 비어(None) 있을 때 숫자와 None 을 비교해 멈춘다(2026-12-01 — 2026-01~07 검사 All 반영 뒤 처음 나옴)
        recs.sort(key=lambda x: x[0] or "")
        cur = None
        for d, lo, hi in recs:
            if cur and (cur[2], cur[3]) == (lo, hi):
                cur[5] = d
                cur[6] += 1
            else:
                if cur:
                    out.append(cur)
                cur = [prod, name, lo, hi, d, d, 1, "MES 규격행"]
        if cur:
            out.append(cur)
    return out


def verify(cfg, rows, scope, spec_doc):
    """독립 재계산: 시료 수 · 판정을 본체 함수 없이 다시 센다."""
    checks = []
    n_all = 0
    project = Path(cfg["project_dir"])
    from analysis_pipeline.core import db_raw as core_db_raw
    for _p, rs in core_db_raw.g4_all_sources(cfg, core_config.source_files(cfg, "group4")):
        for i in range(2, len(rs)):
            no = _t(rs[i][0]) if rs[i] else ""
            if no.isdigit() and (len(rs[i]) <= 8 or _t(rs[i][8]) not in core_g4_all.SUMMARY):
                n_all += 1
    ok = n_all == scope["All"]
    checks.append(["검사 All 시료 수 (요약행 제외)", "PASS" if ok else "FAIL", f"원본 재계산 {n_all} · 결과 {scope['All']}"])
    n = scope["커밋본"] + scope["All"] - scope["All_중_커밋본과_겹침"]
    checks.append(["시료 수 = 커밋본 + All − 겹침", "PASS" if n == len(rows) else "FAIL", f"{n} · 결과 {len(rows)}"])
    bad = 0
    for r in rows:
        for name, *_ in ITEMS:
            v, lo, hi = r[name], r[f"{name}_하한"], r[f"{name}_상한"]
            exp = ("규격없음" if lo is None and hi is None else "미측정" if v is None else
                   "이탈" if (lo is not None and v < lo) or (hi is not None and v > hi) else "적합")
            bad += exp != r[f"{name}_판정"]
    checks.append(["항목별 판정 재계산", "PASS" if not bad else "FAIL", f"불일치 {bad}"])
    # 연속추정 독립 재현 — core/lot_infer 를 쓰지 않고 다시 구현(결과 행의 원본파일 · 원본행 순서로 묶는다)
    exp_inf = {}
    known_src = {"원본", "비고_로트번호", "비고_의뢰번호"}
    by_file = defaultdict(list)
    for i, r in enumerate(rows):
        by_file[r["원본파일"]].append(i)
    for fn, idx in by_file.items():
        idx.sort(key=lambda i: rows[i]["원본행"])
        blocks, cur, prev = [], [], None
        for i in idx:
            if rows[i]["자재코드"] != prev and cur:
                blocks.append(cur)
                cur = []
            cur.append(i)
            prev = rows[i]["자재코드"]
        if cur:
            blocks.append(cur)
        for b in blocks:
            lots = {rows[i]["로트번호"] for i in b if rows[i]["로트연결"] in known_src}
            if len(lots) != 1:
                continue
            days = {str(rows[i]["채취일"])[:10] for i in b if rows[i]["로트연결"] in known_src and rows[i]["채취일"]}
            for i in b:
                if rows[i]["로트연결"] in known_src or rows[i]["원본LotNo"] or not rows[i]["채취일"]:
                    continue
                if str(rows[i]["채취일"])[:10] in days:
                    exp_inf[i] = next(iter(lots))
    got = {i: r["로트번호"] for i, r in enumerate(rows) if r["로트연결"] == "연속추정"}
    ok = got == exp_inf
    checks.append(["연속추정 재현 (같은 자재코드 연속 · 로트 1개 · 같은 날)", "PASS" if ok else "FAIL",
                   f"재현 {len(exp_inf)} · 결과 {len(got)} · 불일치 {len(set(got.items()) ^ set(exp_inf.items()))}"])
    # 고객제출 독립 재현 — 원본 LotNo 가 로트 꼴이고 검사유형이 TEST · 실로 TEST 가 아님
    import re as _re
    pat = _re.compile(r"\d{6}P\d{4}")
    bad_c = sum(1 for r in rows if (r["고객제출"] == "Y") != (bool(pat.fullmatch(r["원본LotNo"] or "")) and r["검사유형"] not in ("TEST", "실로 TEST")))
    checks.append(["고객제출 표시 재현 (LotNo 칸 로트 · TEST 제외)", "PASS" if not bad_c else "FAIL", f"불일치 {bad_c}"])
    checks += _verify_plant(cfg, rows)
    keys = Counter((r["의뢰번호"], r["자재코드"], r["검사차수"]) for r in rows)
    dup = sum(1 for v in keys.values() if v > 1)
    checks.append(["시료 키 중복(의뢰번호+자재코드+차수)", "PASS", f"중복 키 {dup} (재검사 등 원본 그대로 보존)"])
    return checks


def _verify_plant(cfg, rows):
    """공장 연결 ①② 독립 재현(2026-12-14). 본체의 Table 읽기 · 역할 이름을 쓰지 않고 원본을 열 번호로 다시 읽는다.
    G3 줄 = 열 1 의뢰번호 · 열 5 성형기 · 열 6 생산 LotNo.(verify_lot_dataset 과 같은 자리) · All 위 행 = 열 1 의뢰번호 · 2 자재코드 ·
    7 차수 · 53 + 3 성형검사 의뢰번호 · 53 + 4 재분석 원 의뢰번호."""
    import re as _re
    from analysis_pipeline.core import db_raw as core_db_raw
    lot_re = _re.compile(r"\d{6}P\d{4}")
    pl_re = _re.compile(r"^\s*(B\d)")

    def plant(name):
        m = pl_re.match(_t(name))
        return m.group(1) if m else ""
    g3_req, g3_lot = defaultdict(set), {}
    for p in core_config.source_files(cfg, "group3"):
        for r in core_db_raw.open_rows(p, min_row=4):
            if not r or len(r) <= 6:
                continue
            pp = plant(r[5])
            if pp and _t(r[1]):
                g3_req[_t(r[1])].add(pp)
            if pp and lot_re.fullmatch(_t(r[6])):
                g3_lot.setdefault(_t(r[6]), pp)
    link = {}
    for _p, rs in core_db_raw.g4_all_sources(cfg, core_config.source_files(cfg, "group4")):
        h = core_sources.combine_headers([rs[0], rs[1]])
        if len(h) < 58 or h[56:58] != ["추가__성형검사 의뢰번호", "추가__재분석 원 의뢰번호"]:
            continue   # 추가 칸이 없는 예전 All — 빈칸
        for top in rs[2:]:
            if top and _t(top[0]).isdigit():
                link[(_t(top[1]), _t(top[2]), _t(top[7]))] = (_t(top[56]) if len(top) > 56 else "",
                                                             _t(top[57]) if len(top) > 57 else "")
    bad_link = sum(1 for r in rows if (r["성형검사의뢰번호"], r["원의뢰번호"]) !=
                   link.get((r["의뢰번호"], r["자재코드"], r["검사차수"]), ("", "")))
    exp = []
    for r in rows:
        p = plant(r["성형설비"])
        if p:
            exp.append((p, "성형설비")); continue
        p = g3_lot.get(r["로트번호"], "") if r["로트번호"] else ""
        if p:
            exp.append((p, "로트")); continue
        c = g3_req.get(r["성형검사의뢰번호"], set()) if r["성형검사의뢰번호"] else set()
        exp.append((next(iter(c)), "성형검사의뢰") if len(c) == 1 else ("", ""))
    by_req = defaultdict(set)
    for r, (p, _h) in zip(rows, exp):
        if p:
            by_req[r["의뢰번호"]].add(p)
    for i, r in enumerate(rows):
        if not exp[i][0] and r["원의뢰번호"]:
            c = by_req.get(r["원의뢰번호"], set())
            if len(c) == 1:
                exp[i] = (next(iter(c)), "원의뢰")
    bad = sum(1 for r, (p, h) in zip(rows, exp) if (r["공장"], r["공장근거"]) != (p or "미상", h or "미상"))
    n = Counter(h or "미상" for _p, h in exp)
    return [["공장 연결 칸(성형검사 의뢰번호 · 원 의뢰) 원본 재현", "PASS" if not bad_link else "FAIL", f"불일치 {bad_link}"],
            ["공장 · 공장근거 재현(성형설비 → 로트 → ① → ②)", "PASS" if not bad else "FAIL",
             f"불일치 {bad} · " + " · ".join(f"{k} {v:,}" for k, v in sorted(n.items()))]]


HEADERS_FIXED = ["의뢰번호", "자재코드", "제품", "표준shape", "검사차수", "고객사", "배합명", "원본LotNo", "로트번호", "로트연결", "고객제출",
                 "성형설비", "공장", "공장근거", "성형검사의뢰번호", "원의뢰번호", "의뢰일시", "채취일", "검사일", "평가", "검사유형", "재검사", "비고", "판정근거",
                 "이탈항목", "이탈항목수"]


def main():
    ap = argparse.ArgumentParser(description="제품검사 시료 단위 + 규격 이력")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--specs-json", default="analysis_pipeline/quality_specs.json")
    ap.add_argument("--output-json", required=True)
    args = ap.parse_args()
    cfg = core_config.load_config(args.config)
    spec_doc = json.loads(Path(args.specs_json).read_text(encoding="utf-8"))

    rows, scope = build(cfg, spec_doc)
    hist = spec_history(rows)
    checks = verify(cfg, rows, scope, spec_doc)
    item_cols = []
    for name, *_ in ITEMS:
        item_cols += [name, f"{name}_하한", f"{name}_상한", f"{name}_판정"]
    headers = HEADERS_FIXED + item_cols + ["원본파일", "원본행"]
    vd = {name: Counter(r[f"{name}_판정"] for r in rows) for name, *_ in ITEMS}
    changed = sorted({(h[0], h[1]) for h in hist if sum(1 for x in hist if (x[0], x[1]) == (h[0], h[1])) > 1})
    summary = {
        **scope, "시료": len(rows),
        "로트연결": dict(Counter(r["로트연결"] for r in rows)),
        "고객제출": sum(1 for r in rows if r["고객제출"] == "Y"),
        "판정근거": dict(Counter(r["판정근거"] for r in rows)),
        "이탈시료": sum(1 for r in rows if r["이탈항목수"]),
        "이탈시료_로트미연결": sum(1 for r in rows if r["이탈항목수"] and r["로트연결"] == "미연결"),
        "항목별_판정": {k: dict(v) for k, v in vd.items()},
        "공장": dict(Counter(r["공장"] for r in rows)),
        "공장근거": dict(Counter(r["공장근거"] for r in rows)),
        "규격이력_구간": len(hist), "규격변경_재질항목": [list(x) for x in changed],
    }
    out = {
        "headers": headers, "samples": [[r[h] for h in headers] for r in rows],
        "spec_history_headers": ["제품", "항목", "하한", "상한", "시작채취일", "끝채취일", "시료수", "근거"],
        "spec_history": hist, "scope": summary,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["단위", "제품검사 시료 1건(의뢰번호 + 자재코드 + 검사차수). 로트 연결 여부와 관계없이 모든 시료"],
            ["규격", "검사 All 시료 = 그 시료의 MES 규격 행(위 행). 커밋본 G4 시료 = quality_specs(임시, 2023-08~2026-07 검사 All 수령 전)"],
            ["판정", "측정값 < 하한 또는 > 상한 → 이탈. 규격 칸 빈칸 → 규격없음. 측정값 빈칸 → 미측정"],
            ["겹침", "검사 All 과 커밋본 G4 에 같은 시료가 있으면 측정값은 커밋본 값(G4 집계와 같은 규칙), 규격은 All 의 MES 규격 행"],
            ["로트 연결", "원본 LotNo → 비고 로트번호 → 비고 의뢰번호(G4 집계 recover_lot 그대로) → 연속추정. 못 하면 미연결 — 행은 보존"],
            ["연속추정", "LotNo · 비고 단서가 없는 시료: 같은 파일에서 같은 자재코드가 끊기지 않는 묶음 안에 알려진 로트가 1개이고, "
                         "그 로트 시료와 채취일이 같은 날이면 그 로트(core/lot_infer, 시험 정답률 99.41%). 사내 참고 통계에만 쓴다"],
            ["LotNo비정형", "생산 LotNo 칸에 값이 있는데 로트 꼴(숫자6 + P + 숫자4)이 아닌 시료(S형 등) — 로트에서 제외(사용자 결정)"],
            ["고객제출", "Y = 생산 LotNo 칸에 로트가 적힌 시료 중 TEST · 실로 TEST 가 아닌 것. 고객사 판정은 이 시료만. "
                         "사내 참고(판정_<항목>) = 로트에 연결된 시료 전체(고객제출 포함)"],
            ["공장", "시료 성형설비명 앞머리 → 없으면 연결 로트의 G3 성형기 공장 → 없으면 ① 성형검사 의뢰번호(R4P7_RQST_NO)의 "
                     "G3 성형기 공장 → 없으면 ② 재분석 원 의뢰(REREQ_SRC_RQST_NO)의 공장(앞 셋으로 정해진 것 · 한 단계) → 없으면 미상. "
                     "근거는 「공장근거」 칸(성형설비 · 로트 · 성형검사의뢰 · 원의뢰 · 미상). 공장이 둘 이상 나오는 근거는 쓰지 않는다"],
            ["규격 이력", "재질 · 항목별로 (하한, 상한)이 같은 연속 구간. 채취일 순. 값이 바뀌면 구간을 나눈다"],
        ],
        "verification_headers": ["항목", "결과", "비고"], "verification": checks,
    }
    p = Path(args.output_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"scope": summary, "verification": checks}, ensure_ascii=False))
    raise SystemExit(0 if all(c[1] == "PASS" for c in checks) else 1)


if __name__ == "__main__":
    main()
