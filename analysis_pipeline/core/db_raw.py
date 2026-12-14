"""검증용 독립 원본 읽기 — DB 원본을 엑셀 줄 꼴(머리글 줄 + 값 줄)로 돌려준다 (B2, 2026-12-08).

검증 코드(verify_*)는 본체와 다른 길로 원본을 읽어야 같은 실수를 같이 하지 않는다. 본체는 core/db_source.build_table
(범위 · 정렬 · 1c 배치 규칙 · 꼴 바꾸기)을 쓰고, 이 모듈은 SQLite 를 직접 열어 schemas/db_map 의 열 대응만 써서
같은 줄 모양(엑셀 openpyxl iter_rows 와 같은 tuple 목록)을 만든다. 범위 판정 · 1c 배치 규칙은 일부러 따로 다시 적었다.

iter_rows(src) → 엑셀 파일을 values_only 로 읽을 때와 같은 꼴: 머리글 줄(원본 머리글 행 그대로) 뒤에 값 줄.
값 꼴은 본체와 같은 사용자 결정(12-08 ①)을 따르되 코드는 따로 둔다.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path

MAP_DIR = Path(__file__).resolve().parent.parent / "schemas" / "db_map"


def is_db(src) -> bool:
    return type(src).__name__ == "DbSource"


def _blank(v):
    return v is None or v == ""


def _fmt(v, kind):
    if _blank(v):
        return None
    if kind in ("정수글자", "수"):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return v
        if kind == "정수글자":
            return str(int(f)) if f.is_integer() else v
        return int(f) if f.is_integer() else f
    return v


def _in_scope(key, d):
    """범위 — db_source.SCOPES 와 같은 규칙을 따로 적음(검증 독립). B4(2026-12-11 사용자 결정 (가)): 수집 사본 전체 2023-01-01 ~,
    설비 범위는 그대로(1b B4 · B6 · B7 · 1c B6 · B7 · 원료 CFMG/CFMH/CFMR)."""
    g = d.get
    lo = "2023-01-01"
    if key == "group3":
        return (g("RQST_DT") or "") >= lo
    if key == "knead_psd":
        return (g("INSPT_DT") or "") >= lo and (g("EQP_ASMBLY") or "")[:2] in ("B4", "B6", "B7")
    if key in ("material_cfmg", "material_inbound"):
        fam = (g("MTRL_CD") or "").split("_")[0]
        fams = ("TCFMG",) if key == "material_cfmg" else ("TCFMG", "TCFMH", "TCFMR")
        return fam in fams and (g("ENSTEHDAT") or "") >= lo
    if key == "dry_furnace":
        return (g("MSRM_DT") or "") >= lo
    if key == "group2":
        return (g("WK_DT") or "") >= lo
    if key == "material_usage":
        return (g("LVL2_RCV_STRT_DT") or "") >= lo and (g("EQP_NM") or "")[:2] in ("B6", "B7")
    raise KeyError(key)


def _gen_rows(src):
    """iter_rows 와 같은 줄을 하나씩 낸다(메모리 — 줄 목록 전체를 들지 않는다, B4 2026-12-14)."""
    key, db = src.key, Path(src.db)
    m = json.loads((MAP_DIR / f"{src.screen}.json").read_text(encoding="utf-8"))
    heads, cols = m["머리글"], m["열"]
    for r in m["머리글_원본행"]:
        yield tuple(r)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    # 메모리(B4, 2026-12-14 사용자 승인 — 1c 146만 줄 · G2 426만 줄): 범위를 읽으면서 거르고, 이 함수가 쓰는 서버 칸만 남긴다.
    # 값 · 차례는 같다(거르기는 아래 recs 거르기와 같은 _in_scope · 정렬은 안정 정렬이라 남긴 칸만으로 같은 차례).
    need = {c["db"][5:] if c["db"].startswith("rows.") else c["db"] for c in cols.values() if "항목코드" not in c}
    need |= set(m["정렬"]) | {"EQP_CD", "LVL2_RCV_STRT_DT", "LOT_NO", "INSPT_SEQ"}
    recs = []
    for (j,) in con.execute("SELECT data_json FROM rows"):
        d = json.loads(j)
        if _in_scope(key, d):
            recs.append({k: d[k] for k in need if k in d})
    if src.screen == "material_inbound":
        vals = defaultdict(dict)
        for (j,) in con.execute("SELECT data_json FROM set_findValResult"):
            v = json.loads(j)
            vals[(v["LOT_NO"], str(v["INSPT_SEQ"]))][v["INSPT_ITEM_CD"]] = v.get("INSPT_VAL")
    con.close()

    def sk(d):
        out_ = []
        for k in m["정렬"]:
            v = d.get(k)
            try:
                out_.append((1, float(v), ""))
            except (TypeError, ValueError):
                out_.append((0 if v is None else 2, 0.0, "" if v is None else str(v)))
        return out_
    recs.sort(key=sk)
    head_only = set()
    if src.screen == "mes_knead_usage":
        head_only = {"수량", "단중", "총중량", "혼련시작시각", "배출시각", "바인더온도__1", "바인더온도__2",
                     "배토온도__1", "배토온도__2", "배토온도__3"}
        recs = [d for d in recs if not _blank(d.get("LVL2_RCV_STRT_DT"))]
    prev = None
    n = 0
    for d in recs:
        bkey = (d.get("EQP_CD"), d.get("LVL2_RCV_STRT_DT")) if head_only else None   # 배치 = 설비 · 혼련시작 (사용자 결정 12-09)
        first = bkey != prev
        prev = bkey
        n += 1
        row = []
        for h in heads:
            if h in ("No", "SEQ"):
                row.append(str(n))
                continue
            c = cols.get(h)
            if c is None:
                row.append(None)
                continue
            if "항목코드" in c:
                ids = c["항목코드"] if isinstance(c["항목코드"], list) else [c["항목코드"]]
                vv = vals.get((d["LOT_NO"], str(d["INSPT_SEQ"])), {})
                v = next((vv[i] for i in ids if not _blank(vv.get(i))), None)
            else:
                col = c["db"][5:] if c["db"].startswith("rows.") else c["db"]
                v = d.get(col)
            if head_only and h in head_only and not first:
                v = None
            if "값바꿈" in c and not _blank(v):
                v = c["값바꿈"].get(v, v)
            row.append(_fmt(v, c["꼴"]))
        yield tuple(row)


def iter_rows(src):
    """DB 원본 → [머리글 줄..., 값 줄...] (tuple). 1c 는 배치 첫 줄만 배치 공통값을 둔다(엑셀과 같은 꼴)."""
    return list(_gen_rows(src))


def open_rows(fp, min_row: int = 1):
    """검증 코드용: 원본 하나 → 줄 목록(엑셀 iter_rows(values_only) 와 같은 꼴). 파일이면 openpyxl, DB 원본이면 iter_rows.
    min_row 는 엑셀과 같은 1부터 번호(머리글 줄 포함)."""
    if is_db(fp):
        import itertools
        return itertools.islice(_gen_rows(fp), min_row - 1, None)   # 하나씩(메모리 — B4 2026-12-14). 부르는 곳은 다 for 로 돈다
    import openpyxl
    wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
    try:
        return list(wb.active.iter_rows(min_row=min_row, values_only=True))
    finally:
        wb.close()


def g4_all_rows(src):
    """검증 코드용: G4 제품검사 DB 원본 → 검사 All 53열 + 추가 3칸 행(머리글 2행 포함).

    지금까지 검증 코드는 _drm_extract 의 All 추출본을 읽었다 — 그 추출본은 run_pipeline 이 core/qm_g4.build_rows 로 지은 것이다.
    C1(2026-12-10)에서 G4 를 ② 로 옮기며 중간 추출본을 없앴으므로 같은 함수로 바로 짓는다(검증의 독립 범위는 지금과 같다 —
    All → G4 양식 변환(core/g4_all) · 제품검사 산출 · Dataset 집계와는 따로 읽는다)."""
    from analysis_pipeline.core import qm_g4
    return qm_g4.build_rows(Path(src.db))[0]


def g4_all_sources(cfg, files):
    """검증 코드용: G4 원본 목록 → [(원본 표지, All 양식 행)]. DB 원본이면 g4_all_rows, 파일이면 _drm_extract 추출본(예전 run)."""
    project = Path(cfg["project_dir"])
    out = []
    for p in files:
        if is_db(p):
            out.append((p, g4_all_rows(p)))
        elif "_All_" in p.name:
            d = json.loads((project / "outputs" / "_drm_extract" / (p.name + ".json")).read_text(encoding="utf-8"))
            out.append((p, [r["value"] if isinstance(r, dict) and "value" in r else r for r in d["rows"]]))
    return out


def weather_csv_rows(src):
    """검증 코드용: 날씨 DB 원본 → CSV 를 csv.reader 로 읽을 때와 같은 꼴의 줄(머리글 줄 포함, 빈칸 = '').

    본체(core/db_source.weather_rows)와 따로 적는다 — 범위 2023-01-01 ~ 수집 끝(B4, 12-11 사용자 결정 (가)) ·
    기온 · 이슬점 결측 = −50 이하 · 그 밖 칸 결측 = 음수 · 풍향 ×10."""
    heads = ["지점", "지점명", "일시", "기온(°C)", "기온 QC플래그", "강수량(mm)", "강수량 QC플래그", "풍속(m/s)", "풍속 QC플래그",
             "풍향(16방위)", "풍향 QC플래그", "습도(%)", "습도 QC플래그", "증기압(hPa)", "이슬점온도(°C)", "적설(cm)", "3시간신적설(cm)"]

    def val(v, col):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return "" if v is None else str(v)
        if (col in ("TA", "TD") and f <= -50) or (col not in ("TA", "TD") and f < 0):
            return ""
        return str(int(round(f * 10))) if col == "WD" else str(v)

    out = [heads]
    con = sqlite3.connect(f"file:{Path(src.db)}?mode=ro", uri=True)
    try:
        recs = sorted((k, json.loads(j)) for k, j in con.execute("SELECT row_key, data_json FROM rows"))
    finally:
        con.close()
    for k, d in recs:
        if k < "202301010000":          # B4(12-11): 수집 사본 전체
            continue
        t = f"{k[0:4]}-{k[4:6]}-{k[6:8]} {k[8:10]}:{k[10:12]}"
        out.append([d["STN"], "포항" if d["STN"] == "138" else d["STN"], t, val(d.get("TA"), "TA"), "",
                    val(d.get("RN"), "RN"), "", val(d.get("WS"), "WS"), "", val(d.get("WD"), "WD"), "",
                    val(d.get("HM"), "HM"), "", val(d.get("PV"), "PV"), val(d.get("TD"), "TD"), "", ""])
    return out


def open_csv_rows(fp, encoding="cp949"):
    """검증 코드용: 날씨 원본 하나 → csv.reader 줄 목록. DB 원본이면 weather_csv_rows."""
    if is_db(fp):
        return weather_csv_rows(fp)
    import csv
    with open(fp, encoding=encoding, newline="") as fh:
        return list(csv.reader(fh))
