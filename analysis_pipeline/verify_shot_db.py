"""성형 1타 조회용 파일 독립 검증 (C1 · 12-11 Parquet).

shot_db_build 를 import 하지 않는다. JSON 두 개를 따로 읽어 Parquet 과 줄마다 · 칸마다 대조하고,
상대충진(타) · 이상치를 pandas 없이(파이썬 statistics.median) 다시 계산해 대조한다. 칸 꼴(글자 · 정수 · 실수)도 본다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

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


def check_table(path, headers, rows, n_extra=0):
    t = pq.read_table(path)
    cols = t.column_names
    want = ["_rowid"] + list(headers)
    if cols[:len(want)] != want:
        return [f"{path.name} 열 이름 다름: {cols[:len(want)]}"], []
    data = {c: t.column(c).to_pylist() for c in cols}
    bad = []
    if t.num_rows != len(rows):
        bad.append(f"{path.name} 줄 수 {t.num_rows:,} ≠ JSON {len(rows):,}")
    if data["_rowid"] != list(range(t.num_rows)):
        bad.append(f"{path.name} _rowid 가 0부터 차례가 아니다")
    for j, h in enumerate(headers):
        col = data[h]
        for i, (x, r) in enumerate(zip(col, rows)):
            if not same(x, r[j]):
                bad.append(f"{path.name} {i + 1}줄 {h}: 파일 {x!r} ≠ JSON {r[j]!r}")
                break
        if len(bad) > 10:
            break
    extras = list(zip(*[data[c] for c in cols[len(want):]])) if n_extra else []
    return bad, extras


def main():
    ap = argparse.ArgumentParser(description="성형 1타 조회용 파일 독립 검증")
    ap.add_argument("--shot-fill-json", required=True)
    ap.add_argument("--shot-wait-json", required=True)
    ap.add_argument("--dir", required=True, help="shot_fill.parquet · shot_wait.parquet · shot_points_meta.json 이 있는 폴더")
    a = ap.parse_args()
    fj, wj, d = Path(a.shot_fill_json), Path(a.shot_wait_json), Path(a.dir)
    sf = json.loads(fj.read_text(encoding="utf-8"))
    sw = json.loads(wj.read_text(encoding="utf-8"))
    meta = json.loads((d / "shot_points_meta.json").read_text(encoding="utf-8"))
    checks, fails = [], []

    src = meta.get("source", {})
    checks.append(("근거 JSON 해시", src.get("shot_fill.json", {}).get("sha256") == sha256(fj)
                   and src.get("shot_wait.json", {}).get("sha256") == sha256(wj)))
    for part, dd in (("shot_fill", sf), ("shot_wait", sw)):
        checks.append((f"{part} 표 밖 정보(scope · 목록)", meta.get(part) == {k: v for k, v in dd.items() if k != "shots"}))

    fh, fr = sf["shot_headers"], sf["shots"]
    bad, extras = check_table(d / "shot_fill.parquet", fh, fr, n_extra=2)
    checks.append((f"shot_fill 줄 · 칸 대조 {len(fr):,}타", not bad)); fails += bad
    bad, _ = check_table(d / "shot_wait.parquet", sw["shot_headers"], sw["shots"])
    checks.append((f"shot_wait 줄 · 칸 대조 {len(sw['shots']):,}타", not bad)); fails += bad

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
                fails.append(f"shot_fill {i + 1}줄 상대충진 다시 계산 {rel!r}/{flag} ≠ 파일 {rel_db!r}/{flag_db}")
    checks.append(("상대충진(타) · 이상치 다시 계산", nbad == 0 and len(extras) == len(fr)))

    for c, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {c}")
    for f in fails[:20]:
        print("  ", f)
    print(json.dumps({"검증": len(checks), "PASS": sum(ok for _, ok in checks),
                      "이상치_타": sum(e[1] for e in extras)}, ensure_ascii=False))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
