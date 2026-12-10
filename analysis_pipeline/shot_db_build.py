"""성형 1타 조회용 SQLite (C1, 2026-12-10 사용자 승인).

shot_fill.json(성형 원본 유효 타 전부) · shot_wait.json(혼련물 대기시간 추정 타)을 한 SQLite 로 옮긴다.
대시보드가 고른 로트의 타만 꺼내 읽게 하려는 것이다(지금은 JSON 전체를 읽고 거른다).

- 값은 JSON 그대로 넣는다(반올림 · 결측 대체 · 줄 빼기 없음). 로트번호 등 글자 칸은 TEXT(앞자리 0 보존).
- 줄 순서 = JSON 순서(rowid). 대시보드가 rowid 순으로 읽어 지금과 같은 순서를 낸다.
- shot_fill 의 설비명 · 원본파일은 JSON 처럼 번호로 두고 meta 의 목록으로 되돌린다.
- 상대충진(타) = 충진비율 / 같은 (제품 · 표준shape) **전체 타** 충진비율 중앙값(필터 전 기준 — 지금 대시보드와 같다).
  이상치 = 상대충진 > 1.3 또는 < 1/1.3(그래프에서만 숨김). 필터 뒤에 계산하면 중앙값이 바뀌므로 미리 적는다.
- meta 에 근거 JSON 두 개의 SHA-256 을 적는다(verify_shot_db 가 대조).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd

FILL_REL_CAP = 1.3   # dashboard/data_access.FILL_REL_CAP 과 같은 값(2026-11-09 사용자 지시)
SQL_TYPE = {"int": "INTEGER", "float": "REAL", "str": "TEXT"}


def sha256(fp: Path) -> str:
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        while b := f.read(1 << 24):
            h.update(b)
    return h.hexdigest()


def _col_types(headers, rows):
    """칸마다 JSON 값 꼴 → SQLite 꼴. 한 칸에 여러 꼴이 섞이면 멈춘다(None 은 빼고 본다)."""
    kinds = [set() for _ in headers]
    for r in rows:
        for i, v in enumerate(r):
            if v is not None:
                kinds[i].add(type(v).__name__)
    out = []
    for h, k in zip(headers, kinds):
        if k <= {"int"}:
            out.append("INTEGER")
        elif k <= {"int", "float"}:
            out.append("REAL")       # 정수 · 실수 섞임 — REAL 로 넣어도 값은 같다(읽을 때 float)
        elif k == {"str"}:
            out.append("TEXT")
        else:
            raise SystemExit(f"중단: 칸 {h} 에 꼴이 섞여 있다 {sorted(k)}")
    return out


def relative_fill(headers, rows):
    """상대충진(타) · 이상치 — 대시보드 load_shot_points 와 같은 계산(pandas groupby median)."""
    df = pd.DataFrame(rows, columns=headers)
    ratio = pd.to_numeric(df["충진비율"], errors="coerce")
    med = ratio.groupby([df["제품"], df["표준shape"]]).transform("median")
    rel = ratio / med.where(med > 0)
    bad = ((rel > FILL_REL_CAP) | (rel < 1 / FILL_REL_CAP)).fillna(False)
    return [None if pd.isna(x) else float(x) for x in rel], [int(b) for b in bad]


def _table(con, name, headers, types, rows, extra=None):
    cols = list(headers) + [c for c, _ in (extra or [])]
    ctypes = list(types) + [t for _, t in (extra or [])]
    con.execute(f'CREATE TABLE "{name}" ({", ".join(f"{chr(34)}{c}{chr(34)} {t}" for c, t in zip(cols, ctypes))})')
    ph = ", ".join("?" * len(cols))
    con.executemany(f'INSERT INTO "{name}" VALUES ({ph})', rows)


def build(fill_json: Path, wait_json: Path, out_db: Path) -> dict:
    t0 = time.time()
    sf = json.loads(fill_json.read_text(encoding="utf-8"))
    sw = json.loads(wait_json.read_text(encoding="utf-8"))
    tmp = out_db.with_suffix(".db.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")

    fh, fr = sf["shot_headers"], sf["shots"]
    rel, bad = relative_fill(fh, fr)
    _table(con, "shot_fill", fh, _col_types(fh, fr), (list(r) + [a, b] for r, a, b in zip(fr, rel, bad)),
           extra=[("상대충진(타)", "REAL"), ("_무효_충진비율(타)", "INTEGER")])
    wh, wr = sw["shot_headers"], sw["shots"]
    _table(con, "shot_wait", wh, _col_types(wh, wr), wr)
    con.execute('CREATE INDEX ix_fill_lot ON shot_fill("로트번호")')
    con.execute('CREATE INDEX ix_wait_lot ON shot_wait("로트번호", "혼련물대기시간h")')

    # JSON 의 표 밖 부분(scope · rules · 목록 · 검증표) — shots 만 빼고 그대로 둔다
    meta = {
        "shot_fill": {k: v for k, v in sf.items() if k != "shots"},
        "shot_wait": {k: v for k, v in sw.items() if k != "shots"},
        "source": {"shot_fill.json": {"sha256": sha256(fill_json), "rows": len(fr)},
                   "shot_wait.json": {"sha256": sha256(wait_json), "rows": len(wr)}},
        "rules": {"상대충진(타)": "충진비율 / 같은 (제품 · 표준shape) 전체 타 충진비율 중앙값(중앙값 0 이하는 비움)",
                  "_무효_충진비율(타)": f"상대충진 > {FILL_REL_CAP} 또는 < 1/{FILL_REL_CAP} (그래프에서만 숨김)",
                  "줄 순서": "rowid = JSON 순서"},
    }
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO meta VALUES (?, ?)",
                    [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()])
    con.commit()
    con.close()
    tmp.replace(out_db)
    return {"shot_fill_타": len(fr), "shot_wait_타": len(wr), "이상치_타": sum(bad),
            "상대충진_빈칸": sum(x is None for x in rel),
            "MB": round(out_db.stat().st_size / 2**20, 1), "초": round(time.time() - t0, 1)}


def main():
    ap = argparse.ArgumentParser(description="성형 1타 조회용 SQLite")
    ap.add_argument("--shot-fill-json", required=True)
    ap.add_argument("--shot-wait-json", required=True)
    ap.add_argument("--output-db", required=True)
    a = ap.parse_args()
    out = Path(a.output_db)
    out.parent.mkdir(parents=True, exist_ok=True)
    info = build(Path(a.shot_fill_json), Path(a.shot_wait_json), out)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
