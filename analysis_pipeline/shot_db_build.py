"""성형 1타 조회용 파일 (C1, 2026-12-10 사용자 승인 · 2026-12-11 저장 형식 SQLite → Parquet, 사용자 승인 (가)).

shot_fill.json(성형 원본 유효 타 전부) · shot_wait.json(혼련물 대기시간 추정 타)을 Parquet 두 개로 옮긴다.
대시보드가 고른 로트의 타만 꺼내 읽게 하려는 것이다(지금은 JSON 전체를 읽고 거른다). Parquet 은 열 단위 압축이라
전 제품을 다 꺼내도 빠르다(137만 타 0.6초 · SQLite 4.6초 실측 12-10).

- 값은 JSON 그대로 넣는다(반올림 · 결측 대체 · 줄 빼기 없음). 로트번호 등 글자 칸은 글자(앞자리 0 보존).
- 칸 꼴은 JSON 값 꼴로 고정한다: 정수만 = int64 · 정수 · 실수 섞임 = float64 · 글자 = string · 한 칸에 글자와 수가 섞이면 멈춘다.
- 줄 순서 = JSON 순서. 칸 `_rowid`(0부터)를 두어 대시보드가 거른 뒤 이 순서로 되돌린다.
- shot_fill 의 설비명 · 원본파일은 JSON 처럼 번호로 두고 meta 의 목록으로 되돌린다.
- 상대충진(타) = 충진비율 / 같은 (제품 · 표준shape) **전체 타** 충진비율 중앙값(필터 전 기준 — 지금 대시보드와 같다).
  이상치 = 상대충진 > 1.3 또는 < 1/1.3(그래프에서만 숨김). 필터 뒤에 계산하면 중앙값이 바뀌므로 미리 적는다.
- meta(shot_points_meta.json)에 근거 JSON 두 개의 SHA-256 · 표 밖 정보(scope · 목록 · rules)를 적는다(verify_shot_db 가 대조).
산출: <out-dir>/shot_fill.parquet · shot_wait.parquet · shot_points_meta.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd

FILL_REL_CAP = 1.3   # dashboard/data_access.FILL_REL_CAP 과 같은 값(2026-11-09 사용자 지시)
META_NAME = "shot_points_meta.json"


def sha256(fp: Path) -> str:
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        while b := f.read(1 << 24):
            h.update(b)
    return h.hexdigest()


def _col_types(headers, rows):
    """칸마다 JSON 값 꼴 → Parquet 꼴. 한 칸에 글자와 수가 섞이면 멈춘다(None 은 빼고 본다)."""
    import pyarrow as pa
    kinds = [set() for _ in headers]
    for r in rows:
        for i, v in enumerate(r):
            if v is not None:
                kinds[i].add(type(v).__name__)
    out = []
    for h, k in zip(headers, kinds):
        if k <= {"int"}:
            out.append(pa.int64())
        elif k <= {"int", "float"}:
            out.append(pa.float64())   # 정수 · 실수 섞임 — 실수로 넣어도 값은 같다(읽을 때 float)
        elif k == {"str"}:
            out.append(pa.string())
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


def _write(path: Path, headers, types, rows, extra=None):
    """줄 목록 → Parquet 하나(칸마다 꼴 고정 · _rowid = JSON 순서)."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    cols = list(zip(*rows)) if rows else [[] for _ in headers]
    arrays = [pa.array(list(range(len(rows))), type=pa.int64())]
    names = ["_rowid"]
    for h, t, c in zip(headers, types, cols):
        arrays.append(pa.array(list(c), type=t))
        names.append(h)
    for name, (t, vals) in (extra or {}).items():
        arrays.append(pa.array(vals, type=t))
        names.append(name)
    tmp = path.with_suffix(".parquet.tmp")
    pq.write_table(pa.Table.from_arrays(arrays, names=names), tmp, compression="zstd")
    tmp.replace(path)


def build(fill_json: Path, wait_json: Path, out_dir: Path) -> dict:
    import pyarrow as pa
    t0 = time.time()
    sf = json.loads(fill_json.read_text(encoding="utf-8"))
    sw = json.loads(wait_json.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    fh, fr = sf["shot_headers"], sf["shots"]
    rel, bad = relative_fill(fh, fr)
    _write(out_dir / "shot_fill.parquet", fh, _col_types(fh, fr), fr,
           extra={"상대충진(타)": (pa.float64(), rel), "_무효_충진비율(타)": (pa.int64(), bad)})
    wh, wr = sw["shot_headers"], sw["shots"]
    _write(out_dir / "shot_wait.parquet", wh, _col_types(wh, wr), wr)
    meta = {
        "shot_fill": {k: v for k, v in sf.items() if k != "shots"},
        "shot_wait": {k: v for k, v in sw.items() if k != "shots"},
        "source": {"shot_fill.json": {"sha256": sha256(fill_json), "rows": len(fr)},
                   "shot_wait.json": {"sha256": sha256(wait_json), "rows": len(wr)}},
        "rules": {"상대충진(타)": "충진비율 / 같은 (제품 · 표준shape) 전체 타 충진비율 중앙값(중앙값 0 이하는 비움)",
                  "_무효_충진비율(타)": f"상대충진 > {FILL_REL_CAP} 또는 < 1/{FILL_REL_CAP} (그래프에서만 숨김)",
                  "줄 순서": "_rowid = JSON 순서"},
    }
    (out_dir / META_NAME).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    size = sum((out_dir / n).stat().st_size for n in ("shot_fill.parquet", "shot_wait.parquet", META_NAME))
    return {"shot_fill_타": len(fr), "shot_wait_타": len(wr), "이상치_타": sum(bad),
            "상대충진_빈칸": sum(x is None for x in rel), "MB": round(size / 2**20, 1), "초": round(time.time() - t0, 1)}


def main():
    ap = argparse.ArgumentParser(description="성형 1타 조회용 SQLite")
    ap.add_argument("--shot-fill-json", required=True)
    ap.add_argument("--shot-wait-json", required=True)
    ap.add_argument("--out-dir", required=True, help="Parquet 두 개 · meta 를 둘 폴더(run/shot_fill)")
    a = ap.parse_args()
    info = build(Path(a.shot_fill_json), Path(a.shot_wait_json), Path(a.out_dir))
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
