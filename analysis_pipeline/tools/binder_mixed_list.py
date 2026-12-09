"""바인더 혼재 로트 목록 보기 (2026-12-09 사용자 요청).

run 의 1c 산출물(material_usage.json · binder_mixed)과 통합 Dataset 을 합쳐 로트마다
제품 · 배합 · 표준shape · 공장 · 연결상태 · 혼련 배치 수(일액형 · 이액형 · 혼재 · 바인더 없음) · 이액형 배치비율 · 바인더 전환 횟수 ·
처음/마지막 혼련 · 설비 · 통계제외를 보여 준다. 읽기만 한다.

    python -X utf8 -m analysis_pipeline.tools.binder_mixed_list                 # outputs/current.txt 의 run
    python -X utf8 -m analysis_pipeline.tools.binder_mixed_list --run <run 폴더> --product M-25FR --csv <파일>
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]


def load(run: Path):
    mu = json.loads((run / "material_usage" / "material_usage.json").read_text(encoding="utf-8"))
    if not mu.get("binder_mixed_headers"):
        raise SystemExit(f"{run.name}: 바인더 혼재 목록이 없다(2026-12-09 이후 run 에서 생긴다)")
    ds = json.loads((run / "dataset" / "analysis_dataset.json").read_text(encoding="utf-8"))
    mh = {n: i for i, n in enumerate(mu["binder_mixed_headers"])}
    bh = {n: i for i, n in enumerate(mu["binder_headers"])}
    ratio = {(r[bh["로트번호"]], r[bh["제품"]]): r[bh["이액형_배치비율"]] for r in mu["binder_lots"]}
    dh = {n: i for i, n in enumerate(ds["dataset_headers"])}
    per_lot = {}
    for r in ds["dataset"]:
        k = (r[dh["로트번호"]], r[dh["제품"]])
        e = per_lot.setdefault(k, {"배합": set(), "표준shape": set(), "공장": set(), "연결상태": set(), "통계제외": set(),
                                   "바인더유형": set()})
        for c in e:
            if r[dh[c]] not in (None, ""):
                e[c].add(str(r[dh[c]]))
    out = []
    for r in mu["binder_mixed"]:
        k = (r[mh["로트번호"]], r[mh["제품"]])
        e = per_lot.get(k, {})
        j = lambda c: " | ".join(sorted(e.get(c, set())))
        out.append({"로트번호": k[0], "제품": k[1], "배합": j("배합"), "표준shape": j("표준shape"), "공장": j("공장"),
                    "연결상태": j("연결상태"), "Dataset_바인더유형": j("바인더유형"), "통계제외": j("통계제외"),
                    "혼련배치수": r[mh["혼련배치수"]], "일액형배치": r[mh["일액형배치"]], "이액형배치": r[mh["이액형배치"]],
                    "혼재배치": r[mh["혼재배치"]], "바인더없는배치": r[mh["바인더없는배치"]],
                    "이액형_배치비율%": ratio.get(k), "바인더전환횟수": r[mh["바인더전환횟수"]],
                    "처음혼련": r[mh["처음혼련"]], "마지막혼련": r[mh["마지막혼련"]], "설비": r[mh["설비"]],
                    "Dataset에있음": "Y" if k in per_lot else "N"})
    return out


def main():
    ap = argparse.ArgumentParser(description="바인더 혼재 로트 목록")
    ap.add_argument("--run", help="run 폴더(기본 outputs/current.txt)")
    ap.add_argument("--product", action="append", help="제품(여러 번 가능)")
    ap.add_argument("--dataset-only", action="store_true", help="Dataset 에 있는 로트만")
    ap.add_argument("--csv", help="CSV 로도 쓴다(utf-8-sig)")
    a = ap.parse_args()
    run = Path(a.run) if a.run else Path((PROJECT / "outputs" / "current.txt").read_text(encoding="utf-8").strip())
    rows = load(run)
    if a.product:
        rows = [r for r in rows if r["제품"] in set(a.product)]
    if a.dataset_only:
        rows = [r for r in rows if r["Dataset에있음"] == "Y"]
    rows.sort(key=lambda r: (r["제품"], r["처음혼련"] or ""))
    if a.csv:
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["로트번호"])
            w.writeheader()
            w.writerows(rows)
    print(f"run {run.name} · 바인더 혼재 로트 {len(rows)}")
    cols = ["로트번호", "제품", "배합", "공장", "연결상태", "혼련배치수", "일액형배치", "이액형배치", "혼재배치",
            "이액형_배치비율%", "바인더전환횟수", "처음혼련", "마지막혼련", "통계제외"]
    print("\t".join(cols))
    for r in rows:
        print("\t".join("" if r[c] is None else str(r[c]) for c in cols))
    return 0


if __name__ == "__main__":
    sys.exit(main())
