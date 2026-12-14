"""품질관리 · MES 직접 조회 DB → 원본 표(Table) — B2 (2026-12-08 사용자 승인, 방식 ②).

엑셀 원본 대신 수집 DB(data/qm_*.db)를 읽어 **지금 엑셀 로더(core/sources.load_xlsx)가 돌려주는 것과 같은 Table** 을 만든다.
머리글 · 열 순서 · 역할 이름이 같으므로 하위 단계(집계 · 검증)는 고치지 않는다. 엑셀 파일은 만들지 않는다.

열 대응: schemas/db_map/<화면>.json (B1 — 엑셀 · DB 1:1 짝으로 칸마다 대조, 값 있는 칸 전부 100% 같음).
값 꼴(사용자 결정 12-08 ①):
- 「정수글자」(차수 · 검사번호 · 성형 순번 — 열쇠로 쓰임): 서버 `1.0` → `1`(글자)
- 「수」(측정값): 서버 글자 → 수(정수로 떨어지면 int — openpyxl 이 엑셀에서 읽는 꼴과 같다). 수가 아닌 글자는 그대로 둔다.
- 「날짜글자」 · 「글자」: 서버 글자 그대로.
빈칸은 None 으로 둔다(서버 None · 빈 글자). 공백 한 칸 같은 글자는 그대로 둔다(원본 보존).

범위(사용자 결정 (가-1)): 지금 엑셀 원본이 덮던 범위의 **시작일부터** — 그 뒤 새 줄은 넣는다(S3 와 같다). SCOPES 참고.

1c 사용자재 배치 규칙(사용자 결정 (가) 12-08 → (가′) 12-09): 배치 = (설비 · LVL2_RCV_STRT_DT) 묶음, 묶음 안 Pallet · ROW_NUM 순.
한 배치가 Pallet 둘에 걸쳐 기록된 곳(121배치)은 한 배치로 본다 — 엑셀 머리행 하나와 같다(배치 Pallet · 성형 Lot 은 첫 줄 값). 목록은 stats 「배치_Pallet둘」.
엑셀처럼 배치 첫 줄(머리행)에만 배치 공통값(HEAD_ONLY)을 두고 그 뒤 자재행은 비운다 — 하위 코드(material_usage_pipeline ·
knead_from_usage)가 「총중량 · 혼련시작시각이 적힌 행 = 머리행」으로 배치를 가르기 때문이다. 자재행끼리 묶어 행 수를 곱하지 않는다.
혼련시작이 빈 줄은 넣지 않고 건수만 센다. 공통값이 줄마다 다른 배치는 첫 줄 값을 쓰고 목록을 남긴다.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from analysis_pipeline.core import sources as core_sources

MAP_DIR = Path(__file__).resolve().parent.parent / "schemas" / "db_map"

# 원본 키(config.sources) → 화면(schemas/db_map)
SCREEN_OF = {"group3": "molding_inspect", "knead_psd": "knead_psd", "material_cfmg": "material_inbound",
             "material_inbound": "material_inbound", "group2": "mes_molding_monitor",
             "material_usage": "mes_knead_usage", "material_usage_binder": "mes_knead_usage",
             "group1": "mes_knead_usage", "dry_furnace": "mes_dry_furnace",
             "group4": "product_inspect",
             "weather": "kma_sfctm3"}       # C2(2026-12-10 사용자 승인) — 날씨 = 기상청 API허브 지상관측 시간자료(collect_kma_weather)   # C1(2026-12-10 사용자 승인 (나)) — G4 제품검사도 ② 로(S3 의 중간 xlsx 없앰)

M25 = "M-25FR"
MYH = "MY-H53"
# 범위 B4(2026-12-11 사용자 결정 (가)): 수집 사본 기간 전체 — 첫날 2023-01-01 부터(끝은 수집한 마지막 날). 예전 (가-1) 엑셀 시작일
# (M-25FR 2023-08 · MY-H53 2023-10 · 그 밖 재질 2026-01 · G3 2023-07 · 원료 2023-08/09 · 건조로 2023-08)은 없앴다.
# 설비 범위는 그대로: G2 = DB 가 B7 #1~#4 만 · 1c = B6 · B7 혼련기 · G1 혼련 조건 = B7 · 1b 입도 = B4 · B6 · B7 · 원료 = CFMG/CFMH/CFMR.
SCOPE_FROM = "2023-01-01"


def _prod_of_code(code: str) -> str:
    """재질 · 자재코드 앞머리 → M-25FR / MY-H53 / 그 밖(빈 글자). 엑셀 원본이 덮던 재질 판정용(범위에만 쓴다)."""
    return code


# 범위 — 원본 키마다 판정 함수(서버 줄 dict → True 면 넣는다).
def _scope_group3(d):          # G3 성형검사: 전 설비 · 전 재질
    return (d.get("RQST_DT") or "") >= SCOPE_FROM


def _scope_psd(d):             # 1b 입도: B4 · B6 · B7 혼련기(U2 · B1 · 설비 빈칸은 엑셀에 없었다 — 그대로 뺀다)
    return (d.get("INSPT_DT") or "") >= SCOPE_FROM and (d.get("EQP_ASMBLY") or "").startswith(("B4", "B6", "B7"))


def _scope_material(families):
    def f(d):
        fam = (d.get("MTRL_CD") or "").split("_")[0]
        return fam in families and (d.get("ENSTEHDAT") or "") >= SCOPE_FROM
    return f


def _g2_family(erp: str) -> str:
    """G2 ERP자재코드 → 재질(예 FYH53-23753-KY22 → MY-H53, F25FR… → M-25FR). 범위 판정에만 쓴다."""
    m = re.match(r"F(Y?)([A-Z]?\d+[A-Z]*)-", erp or "")
    if not m:
        return ""
    return ("MY-" if m.group(1) else "M-") + m.group(2)


def _scope_g2(d):              # G2 성형 모니터링: 전 재질(DB 가 B7 #1~#4 만)
    return (d.get("WK_DT") or "") >= SCOPE_FROM


def _scope_usage(d):           # 1c: 전 재질 · B6 · B7 혼련기
    return (d.get("LVL2_RCV_STRT_DT") or "") >= SCOPE_FROM and (d.get("EQP_NM") or "").startswith(("B6", "B7"))


def _scope_g1(d):              # G1 혼련 조건(1c 에서 지음): B7 만 · 전 재질
    return (d.get("LVL2_RCV_STRT_DT") or "") >= SCOPE_FROM and (d.get("EQP_NM") or "").startswith("B7")


def _scope_usage_binder(d):    # 바인더유형 판정 전용(사용자 결정 12-09 ①): 혼련시작이 있는 모든 1c 줄
    return bool(d.get("LVL2_RCV_STRT_DT"))


def _scope_dry(d):
    return (d.get("MSRM_DT") or "") >= SCOPE_FROM


SCOPES = {"group3": _scope_group3, "knead_psd": _scope_psd, "material_cfmg": _scope_material({"TCFMG"}),
          "material_inbound": _scope_material({"TCFMG", "TCFMH", "TCFMR"}), "group2": _scope_g2,
          "material_usage": _scope_usage, "material_usage_binder": _scope_usage_binder,
          "group1": _scope_g1, "dry_furnace": _scope_dry}

# 1c 배치 머리행에만 두는 칸(엑셀 실측 12-08 — 자재행에서 늘 빈칸)
HEAD_ONLY = ["수량", "단중", "총중량", "혼련시작시각", "배출시각", "바인더온도__1", "바인더온도__2",
             "배토온도__1", "배토온도__2", "배토온도__3"]
# 1c 에서 남길 서버 열(메모리 — 1c 는 99열 · 146만 줄): 대응표 열 + 배치 열쇠 · 정렬 · 범위 판정 열
def _usage_keep():
    cols = {c["db"] for c in load_map("mes_knead_usage")["열"].values()}
    return cols | {"EQP_CD", "EQP_NM", "MTRL_NO", "LVL2_RCV_STRT_DT", "ROW_NUM", "MTRL_QLT"} | set(BATCH_COMMON)


BATCH_COMMON = ["ACTL_RST_QTY_TOT", "LVL2_RCV_LIQUID_TEMP_1", "LVL2_RCV_LIQUID_TEMP_2", "LVL2_RCV_MIXER_TEMP_1",
                "LVL2_RCV_MIXER_TEMP_2", "LVL2_RCV_MIXER_TEMP_3", "LVL2_RCV_CMPLT_DT", "NET_WGT"]


def load_map(screen: str) -> dict:
    return json.loads((MAP_DIR / f"{screen}.json").read_text(encoding="utf-8"))


def _blank(v) -> bool:
    return v is None or v == ""


def convert(v, kind: str):
    """서버 값 → 엑셀 원본 꼴(사용자 결정 12-08 ①). 값 자체는 바꾸지 않는다."""
    if _blank(v):
        return None
    if kind == "정수글자":
        try:
            f = float(v)
        except (TypeError, ValueError):
            return v
        return str(int(f)) if f.is_integer() else v
    if kind == "수":
        try:
            f = float(v)
        except (TypeError, ValueError):
            return v
        if f != f or f in (float("inf"), float("-inf")):
            return v
        return int(f) if f.is_integer() and abs(f) < 2 ** 53 else f
    return v


class DbSource:
    """config.source_files 가 DB 원본 자리에 돌려주는 표지. 파일처럼 .name 을 갖는다(로그 · 산출물의 「파일」 칸)."""

    def __init__(self, key: str, db: Path):
        self.key = key
        self.screen = SCREEN_OF[key]
        self.db = Path(db)
        self.name = f"DB:{self.screen}"

    def __repr__(self):
        return f"DbSource({self.key} ← {self.db})"

    def __fspath__(self):            # 실수로 파일로 열려 하면 바로 드러나게
        raise TypeError(f"{self.name} 는 DB 원본이다 — core.sources.load_source 로 읽는다(파일로 열 수 없다)")


def _rows(con, table="rows"):
    for (j,) in con.execute(f"SELECT data_json FROM {table}"):
        yield json.loads(j)


def build_table(src: DbSource, schema: dict, log=print, stats: dict | None = None) -> core_sources.Table:
    """DB → Table. stats 에 건수(범위 밖 · 빈 열쇠 · 1c 배치 규칙)를 채운다."""
    if src.key == "group4":
        return _g4_table(src, schema, log, stats)
    if src.key == "weather":
        return _weather_table(src, schema, log, stats)
    m = load_map(src.screen)
    heads = m["머리글"]
    cols = m["열"]
    scope = SCOPES[src.key]
    stats = stats if stats is not None else {}
    cnt = Counter()
    seq_head = next((h for h in heads if h in ("No", "SEQ")), None)
    plan = []                                   # 칸마다 (서버 열 | 항목 칸, 꼴, 값바꿈, 머리행 전용)
    for h in heads:
        c = cols.get(h)
        if h == seq_head or c is None:
            plan.append(None)
            continue
        db = c["db"][5:] if c["db"].startswith("rows.") else c["db"]
        plan.append(("__item__" + h if "항목코드" in c else db, c["꼴"], c.get("값바꿈"), h in HEAD_ONLY))

    def to_row(d, blank_head=False):
        row = []
        for p in plan:
            if p is None:
                row.append(None)
                continue
            col, kind, remap, head_only = p
            v = None if (blank_head and head_only) else d.get(col)
            if remap and not _blank(v):
                v = remap.get(v, v)
            row.append(convert(v, kind))
        return row

    order = m["정렬"]
    con = sqlite3.connect(f"file:{src.db}?mode=ro", uri=True)
    try:
        if src.screen == "material_inbound":
            recs = _material_records(con, cols, scope, cnt)
            recs.sort(key=lambda d: tuple(_sort_val(d.get(k)) for k in order))
            rows = [to_row(d) for d in recs]
        elif src.screen == "mes_knead_usage":
            recs, keep = [], _usage_keep()
            for d in _rows(con):
                if not scope(d):
                    cnt["범위밖"] += 1
                    continue
                recs.append({k: d.get(k) for k in keep})
            recs.sort(key=lambda d: tuple(_sort_val(d.get(k)) for k in order))
            rows = [to_row(d, d.get("__blank__")) for d in _usage_batches(recs, cnt, stats)]
        elif src.key == "group2":
            # G2 성형 모니터링(B4 — 426만 줄, 2026-12-11 사용자 승인 (나)): 값은 같고 메모리만 줄인다.
            # 칸마다 「서버 글자 → 바꾼 값」을 한 번만 짓고 같은 값이면 같은 객체를 쓴다(칸마다 고유값이 수십 ~ 수만 개 — 작업일시 · Pallet 만 많다).
            # 행은 처음부터 tuple 로 짓고(목록 → tuple 사본을 안 만든다), 정렬 열쇠도 칸마다 캐시한다. 정렬 = 같은 열쇠 · 같은 안정 정렬.
            rows = _g2_rows(con, plan, order, scope, cnt, heads.index(seq_head) if seq_head is not None else None)
        else:                                   # 그 밖 표 — 줄 dict 를 두지 않고 바로 행으로
            keyed = []
            for d in _rows(con):
                if not scope(d):
                    cnt["범위밖"] += 1
                    continue
                keyed.append((tuple(_sort_val(d.get(k)) for k in order), to_row(d)))
            keyed.sort(key=lambda x: x[0])
            rows = [r for _, r in keyed]
            del keyed
    finally:
        con.close()
    if seq_head is not None and not (rows and isinstance(rows[0], tuple)):   # G2 는 _g2_rows 가 이미 매겼다
        si = heads.index(seq_head)
        for i, r in enumerate(rows, start=1):
            r[si] = str(i)                      # 엑셀 SEQ · No 는 글자 '1' 꼴
    if src.key == "group1":
        heads, rows = _g1_project(heads, rows, cnt)
    if rows and not isinstance(rows[0], tuple):
        rows = [tuple(r) for r in rows]
    cnt["넣음"] = len(rows)
    stats.update(dict(cnt))
    log(f"  DB 원본 {src.name}({src.key}): " + " · ".join(f"{k} {v:,}" for k, v in cnt.items()))
    role_index, warnings = core_sources._resolve_roles(schema["name"], heads, schema["roles"], src.name,
                                                       schema.get("assert_headers", []))
    start = schema.get("data_start_row", 1)    # 엑셀과 같은 행 번호(머리글 줄 다음부터) — 검증 코드가 행 번호로 짝짓는다
    return core_sources.Table(schema["name"], Path(src.name), src.screen, heads, rows, list(range(start, start + len(rows))),
                              role_index, warnings)


def g4_all_rows(src: DbSource):
    """G4 제품검사 DB → 검사 All 53열 + 추가 3칸 행(머리글 2행 포함) · 건수. S3 와 같은 함수(core/qm_g4.build_rows) —
    위 행의 MES 규격(하한 · 상한)을 읽는 곳(제품검사 산출물)이 쓴다. 지금까지 _drm_extract 추출본으로 읽던 것과 같은 행."""
    from analysis_pipeline.core import qm_g4
    return qm_g4.build_rows(src.db)


def _g4_table(src: DbSource, schema: dict, log, stats):
    """G4 제품검사 DB → 기존 G4 양식(60열, 1행 = 1시료) Table — S3 길(DB → All 양식 → G4 양식 xlsx → 엑셀 로더)과 같은 행 ·
    값 · 행 번호. 중간 xlsx 를 쓰고 다시 읽지 않는다. xlsx 로 쓸 때의 꼴 바꿈(정수로 떨어지는 실수 → int, drm_extract._cell)과
    엑셀 로더의 빈 행 빼기 · 머리글 폭 맞춤을 그대로 따른다(DB 값은 모두 글자라 꼴 바꿈은 실제로 일어나지 않는다)."""
    from analysis_pipeline.core import drm_extract, g4_all
    all_rows, count = g4_all_rows(src)
    legacy, tcount = g4_all.to_legacy_rows(all_rows)
    heads = core_sources.combine_headers([legacy[0], legacy[1]])
    min_cols = schema.get("min_columns")
    if min_cols and len(heads) < min_cols:
        raise core_sources.SchemaError(f"{schema['name']} :: {src.name}: 열 수 {len(heads)} < 최소 {min_cols}")
    start = schema["data_start_row"]
    rows, excel_rows = [], []
    for excel_row, r in enumerate(legacy[start - 1:], start=start):
        v = tuple(drm_extract._cell(x) for x in r)
        if not core_sources._row_has_value(v):
            continue
        if len(v) < len(heads):
            v = v + (None,) * (len(heads) - len(v))
        rows.append(v)
        excel_rows.append(excel_row)
    role_index, warnings = core_sources._resolve_roles(schema["name"], heads, schema["roles"], src.name,
                                                       schema.get("assert_headers", []))
    cnt = {**count, **{f"양식_{k}": v for k, v in tcount.items()}, "넣음_행": len(rows)}
    if stats is not None:
        stats.update(cnt)
    log(f"  DB 원본 {src.name}({src.key}): " + " · ".join(f"{k} {v:,}" for k, v in cnt.items()))
    return core_sources.Table(schema["name"], Path(src.name), src.screen, heads, rows, excel_rows, role_index, warnings)


# ── 날씨(C2) ─────────────────────────────────────────────────────────────────────────────────────────────
# 지금 CSV(기상청 ASOS 시간자료, 사용자 다운로드)와 같은 17칸 · 같은 글자 꼴로 짓는다 — 하위(load_weather · 검증)는 고치지 않는다.
# 칸 대응(2026-12-10 대조: 2023-08-01 ~ 2026-11-23 29,041시간 7칸 모두 같음): 기온 TA · 강수량 RN · 풍속 WS · 풍향 WD×10
# (API 36방위 = 10° 단위 · CSV 는 도) · 습도 HM · 증기압 PV · 이슬점 TD. QC 플래그 · 적설은 API 에 없어 빈칸(파이프라인이 읽지 않음).
# 결측(API 표시 → 빈칸): 기온 · 이슬점은 −50 이하(−99 류)만 — −9.0 ℃ 는 실제 값이다(CSV 도 같은 시각 −9). 그 밖 칸은 음수
# (−9 · −9.0 — 습도 · 풍속 · 풍향 · 증기압 · 강수는 음수가 될 수 없다). 그 밖 값은 서버 글자 그대로.
# 범위: C2(12-10)는 CSV 범위 2023-08-01 ~ 2026-11-23 · B4(12-11 사용자 결정 (가))부터 수집 사본 전체.
WEATHER_HEADS = ["지점", "지점명", "일시", "기온(°C)", "기온 QC플래그", "강수량(mm)", "강수량 QC플래그", "풍속(m/s)",
                 "풍속 QC플래그", "풍향(16방위)", "풍향 QC플래그", "습도(%)", "습도 QC플래그", "증기압(hPa)", "이슬점온도(°C)",
                 "적설(cm)", "3시간신적설(cm)"]
WEATHER_FROM, WEATHER_TO = "202301010000", "999912312300"   # B4(12-11): 수집 사본 전체(첫날부터 받은 마지막 시각까지)
STATION_NAME = {"138": "포항"}


def _wx_val(v, col):
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except ValueError:
        return v
    if col in ("TA", "TD"):
        return None if f <= -50 else v
    if f < 0:
        return None
    if col == "WD":
        return str(int(round(f * 10)))
    return v


def weather_rows(con, lo=WEATHER_FROM, hi=WEATHER_TO):
    """kma_weather.db rows → CSV 꼴 값 줄(머리글 빼고), 시각 순."""
    out = []
    for k, j in con.execute("SELECT row_key, data_json FROM rows WHERE row_key BETWEEN ? AND ? ORDER BY row_key", (lo, hi)):
        d = json.loads(j)
        t = f"{k[:4]}-{k[4:6]}-{k[6:8]} {k[8:10]}:{k[10:12]}"
        stn = d.get("STN")
        out.append([stn, STATION_NAME.get(stn, stn), t, _wx_val(d.get("TA"), "TA"), None, _wx_val(d.get("RN"), "RN"), None,
                    _wx_val(d.get("WS"), "WS"), None, _wx_val(d.get("WD"), "WD"), None, _wx_val(d.get("HM"), "HM"), None,
                    _wx_val(d.get("PV"), "PV"), _wx_val(d.get("TD"), "TD"), None, None])
    return out


def _weather_table(src: DbSource, schema: dict, log, stats):
    con = sqlite3.connect(f"file:{src.db}?mode=ro", uri=True)
    try:
        rows = weather_rows(con)
        total = con.execute("SELECT COUNT(*) FROM rows").fetchone()[0]
    finally:
        con.close()
    rows = [tuple(r) for r in rows]
    cnt = {"DB 시각": total, "범위밖": total - len(rows), "넣음": len(rows)}
    if stats is not None:
        stats.update(cnt)
    log(f"  DB 원본 {src.name}({src.key}): " + " · ".join(f"{k} {v:,}" for k, v in cnt.items()))
    role_index, warnings = core_sources._resolve_roles(schema["name"], WEATHER_HEADS, schema["roles"], src.name,
                                                       schema.get("assert_headers", []))
    start = schema.get("data_start_row", 2)
    return core_sources.Table(schema["name"], Path(src.name), src.screen, list(WEATHER_HEADS), rows,
                              list(range(start, start + len(rows))), role_index, warnings)


def _g2_rows(con, plan, order, scope, cnt, seq_index=None):
    """G2 줄 → 정렬된 tuple 행. build_table 의 일반 길(to_row · _sort_val · 안정 정렬)과 같은 값 · 같은 차례를 낸다.
    다른 점은 메모리뿐 — 칸마다 (서버 글자 → 바꾼 값) · (서버 글자 → 정렬 값) 을 캐시해 같은 값 객체를 함께 쓴다."""
    conv = [dict() for _ in plan]
    sortc = {k: {} for k in order}
    keyed = []
    for d in _rows(con):
        if not scope(d):
            cnt["범위밖"] += 1
            continue
        row = []
        for i, p in enumerate(plan):
            if p is None:
                row.append(None)
                continue
            col, kind, remap, _head = p
            v = d.get(col)
            c = conv[i]
            try:
                row.append(c[v])
                continue
            except KeyError:
                pass
            except TypeError:                     # 해시 안 되는 값(없을 일) — 일반 길로
                w = remap.get(v, v) if remap and not _blank(v) else v
                row.append(convert(w, kind))
                continue
            w = remap.get(v, v) if remap and not _blank(v) else v
            c[v] = out = convert(w, kind)
            row.append(out)
        sk = []
        for k in order:
            v = d.get(k)
            cache = sortc[k]
            try:
                sk.append(cache[v])
            except KeyError:
                cache[v] = sv = _sort_val(v)
                sk.append(sv)
        keyed.append((tuple(sk), row))
        del d
    del conv, sortc
    keyed.sort(key=lambda x: x[0])
    rows = []
    for n, (_k, row) in enumerate(keyed, start=1):
        if seq_index is not None:
            row[seq_index] = str(n)             # 엑셀 SEQ 는 글자 '1' 꼴 — 일반 길과 같다
        rows.append(tuple(row))
        keyed[n - 1] = None                      # 다 쓴 짝은 바로 놓는다(목록 · tuple 이 동시에 다 서지 않게)
    del keyed
    return rows


def _g1_project(heads, rows, cnt):
    """1c 표 → G1 혼련 조건 양식(42열): 배치 머리행만 · G1 머리글 순서. core/knead_from_usage.to_g1_rows 와 같은 규칙."""
    from analysis_pipeline.core import knead_from_usage as kfu
    g1 = core_sources.combine_headers([kfu.G1_TOP, kfu.G1_SUB])
    missing = [h for h in g1 if h not in heads]
    if missing:
        raise ValueError(f"1c 대응표에 G1 열이 없다: {missing}")
    pick = [heads.index(h) for h in g1]
    i_s, i_w = heads.index("혼련시작시각"), heads.index("총중량")
    out = []
    for r in rows:
        if _blank(r[i_s]) and _blank(r[i_w]):
            continue
        out.append([r[i] for i in pick])
    for i, r in enumerate(out, start=1):      # G1 SEQ 를 배치 순번으로 다시 매김
        r[0] = str(i)
    cnt["G1_배치"] = len(out)
    return g1, out


def _sort_val(v):
    if v is None:
        return (0, "")
    try:
        return (1, float(v), "")
    except (TypeError, ValueError):
        return (2, 0.0, str(v))


def _material_records(con, cols, scope, cnt):
    """원료 입고: 머리 표(rows) + 값 표(set_findValResult) → Lot · 검사번호 한 줄. 항목 코드가 둘인 칸은 있는 쪽 값."""
    vals = defaultdict(dict)
    for (j,) in con.execute("SELECT data_json FROM set_findValResult"):
        v = json.loads(j)
        vals[(v["LOT_NO"], str(v["INSPT_SEQ"]))][v["INSPT_ITEM_CD"]] = v.get("INSPT_VAL")
    recs = []
    for d in _rows(con):
        if not scope(d):
            cnt["범위밖"] += 1
            continue
        d = {k.split(".", 1)[-1]: x for k, x in d.items()}
        vv = vals.get((d["LOT_NO"], str(d["INSPT_SEQ"])), {})
        for h, c in cols.items():
            if "항목코드" not in c:
                continue
            ids = c["항목코드"] if isinstance(c["항목코드"], list) else [c["항목코드"]]
            got = [vv[i] for i in ids if not _blank(vv.get(i))]
            if len(got) > 1:
                raise ValueError(f"원료 {d['LOT_NO']}/{d['INSPT_SEQ']} 「{h}」 항목 코드 {ids} 가 둘 다 값이 있다 — 대응 확인 필요")
            d["__item__" + h] = got[0] if got else None
        recs.append(d)
    # 대응표의 머리 표 열 이름은 「rows.X」 — 꺼내기 쉽게 접두를 떼어 둔다
    for c in cols.values():
        if c["db"].startswith("rows."):
            c["db"] = c["db"][5:]
    return recs




def _usage_batches(recs, cnt, stats):
    """1c 배치 규칙 (가): 배치 첫 줄만 머리행(HEAD_ONLY 칸 채움), 나머지는 자재행(HEAD_ONLY 비움). 정렬 = 설비 · 혼련시작 · ROW_NUM."""
    groups = defaultdict(list)
    keyorder = []
    for d in recs:
        if _blank(d.get("LVL2_RCV_STRT_DT")):
            cnt["혼련시작_빈줄_제외"] += 1
            continue
        k = (d.get("EQP_CD"), d.get("LVL2_RCV_STRT_DT"))     # 사용자 결정 (가′) 12-09 — 한 배치가 Pallet 둘에 걸친 곳(121배치)을 한 배치로
        if k not in groups:
            keyorder.append(k)
        groups[k].append(d)
    out, diff = [], []
    for k in keyorder:
        g = sorted(groups[k], key=lambda d: (_sort_val(d.get("MTRL_NO")), _sort_val(d.get("ROW_NUM"))))
        pals = sorted({str(x.get("MTRL_NO")) for x in g})
        if len(pals) > 1:
            lots = sorted({str(x.get("WKLY_PLAN_LOT_NO")) for x in g})
            stats.setdefault("배치_Pallet둘", []).append({"설비": k[0], "혼련시작": k[1], "Pallet": pals, "성형Lot": lots})
        for col in BATCH_COMMON:
            if len({str(x.get(col)) for x in g}) > 1:
                diff.append({"설비": k[0], "혼련시작": k[1], "열": col,
                             "값": sorted({str(x.get(col)) for x in g})})
        for i, d in enumerate(g):
            if i:
                d = dict(d)
                d["__blank__"] = True
            out.append(d)
        cnt["배치"] += 1
    cnt["자재줄"] = len(out)
    cnt["배치_Pallet둘"] = len(stats.get("배치_Pallet둘", []))
    stats["배치공통값_다름"] = diff
    return out


# ── 1b 혼련물 입도 MES 규격(검사마다 하한 · 상한) — B2. 엑셀 All 의 위 행(규격 행)에 해당 ─────────────────
PSD_SPEC_CODE = {"3.35+": "R3P5N050", "2.80+": "R3P5N090", "1.00+": "R3P5N240", "0.300-": "R3P5N370", "0.075-": "R3P5N410"}


def psd_spec_rows(src: DbSource):
    """DB → [재질코드, 의뢰일시, 설비명, 검사차수, 생산LotNo, 채취일자, 관리점, 하한, 상한, 측정값, 출처] (psd_all.spec_rows 와 같은 꼴).
    범위는 knead_psd (가-1) 과 같다. 하한 · 상한이 둘 다 빈 관리점은 넣지 않는다."""
    def f(v):
        if _blank(v):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    out = []
    con = sqlite3.connect(f"file:{src.db}?mode=ro", uri=True)
    try:
        for d in _rows(con):
            if not _scope_psd(d):
                continue
            for point, code in PSD_SPEC_CODE.items():
                lo, hi = d.get(code + "_LOW"), d.get(code + "_UPR")
                if _blank(lo) and _blank(hi):
                    continue
                out.append([d.get("MTRL_CD") or "", d.get("INSPT_DT") or "", d.get("EQP_ASMBLY") or "",
                            convert(d.get("INSPT_SEQ"), "정수글자") or "", d.get("WKLY_PLAN_LOT_NO") or "",
                            d.get("SMPLNG_DT") or "", point, f(lo), f(hi), f(d.get(code + "_VAL")), src.name])
    finally:
        con.close()
    return out
