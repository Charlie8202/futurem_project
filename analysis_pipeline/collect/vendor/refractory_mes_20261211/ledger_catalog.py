"""원장 목록 — 받아 둔 원장마다 한 줄이 무엇 하나인가(키) · 받은 날 · 열마다 꼴 · 빈 칸 몫 · 값 수와 다른 원장으로 잇는 열을 뽑아,
모델이 SQL 을 짜기 전에 읽는 글 한 장을 짓는다. 품질관리(``qm.py catalog``)와 MES(``mes.py catalog``)가 같은 손으로 짓는다. 망에 닿지 않는다.

부르는 꼴::

    text = render(path, specs, traces, title, maker)   # 원장 파일 · 원장 정의 · 추적 갈래 · 글 제목 · 짓는 명령 → 마크다운 한 장

키는 원장 정의가 대지 않는다 — 받은 줄에서 ``KEYS`` 의 후보 가운데 한 날 안에서 줄 하나로 서는 가장 짧은 것을 잰다. 못 찾으면 그렇게
적는다(그 원장은 어느 열로 붙어도 줄이 분다). 원장 정의의 ``note`` 는 재서 안 문제(두 동작의 값이 어긋난다 따위)라 그대로 싣는다.
"""

from __future__ import annotations

import pathlib
import re
import sqlite3

from day_ledger import DAYS, quoted, read_only

# 키 후보 — 짧은 것부터 잰다. 받은 원장에서 줄 하나로 선 꼴들이다(품질관리: 원부재료는 로트 × 항목, 배합은 의뢰 × 원료, 선별은 팔레트 ×
# 줄 번호 · MES: 자재 · 팔레트 · 주문 · 설비 × 공정 따위)
KEYS = tuple(sorted((("RQST_NO",), ("LOT_NO",), ("MTRL_NO",), ("PLAN_NO",), ("RQST_NO", "INSPT_SEQ"), ("RQST_NO", "ITEM_CD"),
                     ("RQST_NO", "ROW_MTRL_CD"), ("LOT_NO", "INSPT_ITEM_CD"), ("MTRL_NO", "ROW_NUM"), ("RQST_NO", "INSPT_SEQ", "ITEM_CD"),
                     ("LOT_NO", "INSPT_SEQ", "INSPT_ITEM_CD"),
                     ("MTRL_CD",), ("ERP_MTRL_CD",), ("ORD_HD_NO",), ("PROD_GR_CD",), ("MTRL_CD", "PRTNR"), ("MTRL_CD", "MKG_OP_CD"),
                     ("EQP_CD", "PRDN_FAC_CD"), ("PRDN_FAC_CD", "MKG_OP_CD", "EQP_CD"), ("WK_INDT_NO", "SEQ_NO"),
                     ("WKLY_PLAN_NO", "WKLY_PLAN_LOT_NO"), ("EQP_CD", "EQP_NONOP_DT", "FROM_HOUR"), ("ERP_MTRL_CD", "STR_WRHS_CD"),
                     ("ERP_MTRL_CD", "STR_WRHS_CD", "CUSTDY_LOC"), ("SEQ",), ("SEQ_NO",), ("ROW_ID",), ("MTRL_NO", "LD_NO"),
                     ("MTRL_NO", "PRG_RT_CD"), ("WKLY_PLAN_LOT_NO", "ERP_MTRL_CD")), key=len))
JOINS = ("RQST_NO", "WKLY_PLAN_LOT_NO", "WKLY_PLAN_NO", "MTRL_CD", "ERP_MTRL_CD", "LOT_NO", "MTRL_NO", "PLT_NO", "MAX_RQST_NO",
         "ORD_HD_NO", "EQP_CD", "EQP_PTRN_CSF", "STR_WRHS_CD", "PRTNR", "DELVG_ADDR")   # 원장끼리 잇는 열 — 둘 넘는 원장에 든 열을 싣는다
FEW = 12               # 값 보기를 다는 열의 값 수 끝 — 넘으면 값 수만 싣는다
SAMPLES = 3
PRIVATE = re.compile(r"PRSN|PRTNR|ADDR|RMRK|USER|EMP|CUST|CAR_NO|TEL")   # 사람 · 거래처 · 주소 · 자유 글을 드는 열 — 이 글은 배포본에 실려 값 보기를 안 단다

def grain(db: sqlite3.Connection, ledger: str, cols: list[str]) -> tuple[str, ...] | None:
    """한 날 안에서 줄 하나로 서는 가장 짧은 키 후보 — 없거나 줄이 없어 못 재면 None."""
    if db.execute(f"SELECT 1 FROM {quoted(ledger)} LIMIT 1").fetchone() is None:
        return None
    for key in KEYS:
        if all(k in cols for k in key):
            names = ", ".join(quoted(k) for k in ("_day", *key))
            if db.execute(f"SELECT 1 FROM {quoted(ledger)} GROUP BY {names} HAVING COUNT(*) > 1 LIMIT 1").fetchone() is None:
                return key
    return None


def profile(db: sqlite3.Connection, ledger: str) -> dict | None:
    """원장 하나 — 받은 날 · 줄 수 · 키 · 열마다 (이름, 꼴, 빈 칸 몫, 값 수, 보기). 받은 날이 없으면 None."""
    days = [d for (d,) in db.execute(f"SELECT day FROM {DAYS} WHERE ledger = ? ORDER BY day", (ledger,))]
    info = list(db.execute(f"PRAGMA table_info({quoted(ledger)})"))[1:]
    if not days or not info:
        return None
    rows = db.execute(f"SELECT COUNT(*) FROM {quoted(ledger)}").fetchone()[0]
    cols = []
    for _, name, kind, *_ in info:
        q = quoted(name)
        filled, n = db.execute(f"SELECT COUNT(NULLIF({q}, '')), COUNT(DISTINCT NULLIF({q}, '')) FROM {quoted(ledger)}").fetchone()
        seen = [] if kind == "REAL" or n > FEW or PRIVATE.search(name) else [str(v) for (v,) in db.execute(
            f"SELECT DISTINCT {q} FROM {quoted(ledger)} WHERE NULLIF({q}, '') IS NOT NULL ORDER BY 1 LIMIT {SAMPLES}")]
        cols.append((name, "값" if kind == "REAL" else "글", 1 - filled / rows if rows else 0, n, seen))
    return {"days": days, "rows": rows, "key": grain(db, ledger, [c[0] for c in cols]), "columns": cols}


def _column(name, kind, empty, n, seen) -> str:
    gap = f" · 빈 칸 {empty:.0%}" if empty >= 0.05 else ""
    look = f"({' · '.join(seen)}{' …' if n > len(seen) else ''})" if seen else ""
    return f"`{name}` {kind} {n:,}{look}{gap}"


HEAD = """# {title}

SQL 을 짜기 전에 읽는다 — 고를 원장의 「한 줄」과 키부터 보고, 다른 원장과 이을 때는 「잇는 열」에서 그 열이 든 원장을 찾는다. 키는 받은
줄에서 잰 것이라, 키보다 적은 열로 이으면 줄이 곱으로 분다. 빈 칸 몫은 5% 이상인 열만 적는다. 이 글은 `{maker}` 가 받아 둔 원장에서
짓는다 — 손으로 고치지 않는다.
"""


def render(path: pathlib.Path, specs: dict, traces: dict, title: str, maker: str) -> str:
    """원장 목록 한 장 — 원장마다(메뉴 · 공정 추적 갈래 · 받은 날 · 한 줄 · 재서 안 문제 · 열)와 잇는 열 → 원장."""
    with read_only(path) as db:
        profiles = {name: profile(db, name) for name in specs}
    out = [HEAD.format(title=title, maker=maker), "## 원장", ""]
    for name, spec in specs.items():
        p = profiles[name]
        out.append(f"### `{name}` — {spec['menu']}" + (f" · 공정 추적 「{traces[name]['step']}」" if name in traces else ""))
        out.append("")
        if p is None:
            out += ["- 이 PC 에 안 받음 — 열 · 키는 받은 뒤에 안다", ""]
            continue
        key = (" + ".join(f"`{k}`" for k in p["key"]) if p["key"] else "못 잼 — 받은 줄이 없다" if not p["rows"]
               else "못 찾음 — 어느 후보 열로도 한 날 안의 줄이 하나로 안 선다. 이 원장의 줄로 잇거나 더하기 전에 겹친 줄을 먼저 본다")
        again = f" · 받은 날 가운데 오늘부터 {spec['again']} 날 안은 검사가 아직 붙는다" if spec.get("again") else ""
        kind = " · 날 = 받은 날(그날의 모습 한 벌)" if spec.get("kind") == "snapshot" else ""
        out.append(f"- 받은 날 {p['days'][0]} ~ {p['days'][-1]}({len(p['days'])} 날 · {p['rows']:,} 줄){kind}{again}")
        out.append(f"- 한 줄 = 날 + {key}")
        if spec.get("note"):
            out.append(f"- 알려진 문제: {spec['note']}")
        out.append("- 열: " + " · ".join(_column(*c) for c in p["columns"]))
        out.append("")
    out += ["## 잇는 열", ""]
    for col in JOINS:
        have = [f"`{n}`" for n, p in profiles.items() if p and any(c[0] == col for c in p["columns"])]
        if len(have) > 1:
            out.append(f"- `{col}` — " + " · ".join(have))
    return "\n".join(out).rstrip() + "\n"
