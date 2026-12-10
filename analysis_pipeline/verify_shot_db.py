"""성형 1타 조회용 SQLite 독립 검증 (C1).

shot_db_build 를 import 하지 않는다. JSON 두 개를 따로 읽어 DB 와 줄마다 · 칸마다 대조하고,
상대충진(타) · 이상치를 pandas 없이(파이썬 statistics.median) 다시 계산해 대조한다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path

CAP = 1.3


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        while b := f.read(1 << 24):
            h.update(b)
    return h.hexdigest()


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) or isinstance(b, float):
        return float(a) == float(b)
    return a == b and type(a) is type(b)


def check_table(con, name, headers, rows, n_extra=0):
    cur = con.execute(f'SELECT * FROM "{name}" ORDER BY rowid')
    cols = [d[0] for d in cur.description]
    if cols[:len(headers)] != list(headers):
        return [f"{name} 열 이름 다름: {cols[:len(headers)]}"], []
    bad, n, extras = [], 0, []
    for i, (db, js) in enumerate(zip(cur, rows)):
        n += 1
        for h, x, y in zip(headers, db, js):
            if not same(x, y):
                if len(bad) < 10:
                    bad.append(f"{name} {i + 1}줄 {h}: DB {x!r} ≠ JSON {y!r}")
                else:
                    break
        if n_extra:
            extras.append(db[len(headers):])
    rest = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
    if rest != len(rows):
        bad.append(f"{name} 줄 수 DB {rest:,} ≠ JSON {len(rows):,}")
    return bad, extras


def main():
    ap = argparse.ArgumentParser(description="성형 1타 조회용 SQLite 독립 검증")
    ap.add_argument("--shot-fill-json", required=True)
    ap.add_argument("--shot-wait-json", required=True)
    ap.add_argument("--db", required=True)
    a = ap.parse_args()
    fj, wj = Path(a.shot_fill_json), Path(a.shot_wait_json)
    con = sqlite3.connect(f"file:{Path(a.db).as_posix()}?mode=ro", uri=True)
    sf = json.loads(fj.read_text(encoding="utf-8"))
    sw = json.loads(wj.read_text(encoding="utf-8"))
    checks, fails = [], []

    meta = {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM meta")}
    src = meta.get("source", {})
    ok = (src.get("shot_fill.json", {}).get("sha256") == sha256(fj)
          and src.get("shot_wait.json", {}).get("sha256") == sha256(wj))
    checks.append(("근거 JSON 해시", ok))
    for part, d in (("shot_fill", sf), ("shot_wait", sw)):
        same_meta = meta.get(part) == {k: v for k, v in d.items() if k != "shots"}
        checks.append((f"{part} 표 밖 정보(scope · 목록)", same_meta))

    fh, fr = sf["shot_headers"], sf["shots"]
    bad, extras = check_table(con, "shot_fill", fh, fr, n_extra=2)
    checks.append((f"shot_fill 줄 · 칸 대조 {len(fr):,}타", not bad)); fails += bad
    bad, _ = check_table(con, "shot_wait", sw["shot_headers"], sw["shots"])
    checks.append((f"shot_wait 줄 · 칸 대조 {len(sw['shots']):,}타", not bad)); fails += bad

    # 상대충진 다시 계산 — (제품, 표준shape) 마다 충진비율 중앙값(빈값 제외)
    ip, ish, ir = fh.index("제품"), fh.index("표준shape"), fh.index("충진비율")
    groups = defaultdict(list)
    for r in fr:
        v = r[ir]
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[(r[ip], r[ish])].append(float(v))
    med = {k: statistics.median(v) for k, v in groups.items()}
    nbad = 0
    for i, (r, (rel_db, flag_db)) in enumerate(zip(fr, extras)):
        m = med.get((r[ip], r[ish]))
        v = r[ir]
        rel = (float(v) / m) if (v is not None and m is not None and m > 0) else None
        flag = int(rel is not None and (rel > CAP or rel < 1 / CAP))
        ok_rel = (rel is None and rel_db is None) or (rel is not None and rel_db is not None
                                                      and math.isclose(rel, rel_db, rel_tol=1e-12))
        if not ok_rel or flag != flag_db:
            nbad += 1
            if len(fails) < 20:
                fails.append(f"shot_fill {i + 1}줄 상대충진 다시 계산 {rel!r}/{flag} ≠ DB {rel_db!r}/{flag_db}")
    checks.append(("상대충진(타) · 이상치 다시 계산", nbad == 0))

    for c, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {c}")
    for f in fails[:20]:
        print("  ", f)
    allok = all(ok for _, ok in checks)
    print(json.dumps({"검증": len(checks), "PASS": sum(ok for _, ok in checks),
                      "이상치_타": sum(e[1] for e in extras)}, ensure_ascii=False))
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
