"""성형 타 단위 충진 산출물 독립 재현 검증.

shot_fill_pipeline 의 결과를 성형 원본에서 다시 계산해 대조한다. 본체(및 본체가 쓰는
lot_feature_pipeline)를 import 하지 않고 같은 규칙을 여기에 따로 적는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT = re.compile(r"^\d{6}P\d{4}$")
PROCESS = ["저압__1", "저압__2", "저압__3", "저압__4", "저압__5", "저압__6", "고압출력압__설정치",
           "고압출력압__측정값", "진공도", "성형치수", "충진깊이",
           "차저시간(Sec)__제품 취출", "차저시간(Sec)__Charger 전진", "차저시간(Sec)__Charger 후진",
           "진공 시간 (Sec)", "가압 시간 (Sec)", "탈형 및 제품 취출 시간 (Sec)", "성형시간 (sec)"]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def txt(v):
    return "" if v is None else str(v).strip()


def recompute(cfg):
    sch = core_config.load_schema("group2")
    recs, skipped = [], Counter()
    for t in core_sources.load_source(core_config.source_files(cfg, "group2"), sch, log=lambda m: None):
        cl, ct, ce, cs, cp = t.index("lot"), t.index("time"), t.index("equipment"), t.index("mold_seq"), t.index("pallet")
        cproc = [t.header_index(h) for h in PROCESS]
        cd, cm = t.header_index("충진깊이"), t.header_index("성형치수")
        for er, row in t.iter_rows():
            lot = txt(row[cl])
            if not LOT.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            when = core_sources.to_datetime(row[ct])
            if when is None:
                skipped["시각없음"] += 1
                continue
            vals = [num(row[i]) for i in cproc]
            if all(v == 0 for v in vals):          # 18개 공정값 전부 0 (None 이 하나라도 있으면 0행 아님)
                skipped["전체0행"] += 1
                continue
            if txt(row[cp]) in ("", "nan", "None"):
                skipped["조정품"] += 1
                continue
            d, m = num(row[cd]), num(row[cm])
            recs.append({"lot": lot, "eq": txt(row[ce]), "t": when, "seq": num(row[cs]),
                         "file": t.file, "row": er, "depth": d, "dim": m,
                         "ratio": (d / m) if (d is not None and m is not None and m > 0) else None})
    recs.sort(key=lambda r: (r["eq"], r["t"], r["seq"] if r["seq"] is not None else float("inf"), r["row"]))
    prev_eq, prev_lot, k = None, None, 0
    for r in recs:
        if r["eq"] != prev_eq or r["lot"] != prev_lot:
            k = 1
        else:
            k += 1
        r["k"] = k
        prev_eq, prev_lot = r["eq"], r["lot"]
    return recs, skipped


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= 1e-5 * max(1.0, abs(float(b)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()
    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    H = {h: i for i, h in enumerate(data["shot_headers"])}
    files = data.get("files")
    fname = (lambda i: files[i]) if files else (lambda x: x)
    got = {(fname(r[H["원본파일"]]), r[H["엑셀행"]]): r for r in data["shots"]}
    recs, skipped = recompute(cfg)
    ref = {(r["file"], r["row"]): r for r in recs}

    checks = []
    checks.append(["타 키 집합 (원본파일+엑셀행)", "PASS" if set(got) == set(ref) else "FAIL",
                   f"결과 {len(got):,}, 재계산 {len(ref):,}, 결과에만 {len(set(got) - set(ref))}, 재계산에만 {len(set(ref) - set(got))}"])
    sc = data["scope"]["제외"]
    ex_ok = all(sc.get(k, 0) == skipped.get(k, 0) for k in ("로트형식", "시각없음", "전체0행", "조정품"))
    checks.append(["제외 건수 재현 (로트형식·시각없음·전체0행·조정품)", "PASS" if ex_ok else "FAIL",
                   f"결과 {sc} / 재계산 {dict(skipped)}"])
    bad_v, bad_k = [], []
    for key, r in ref.items():
        g = got.get(key)
        if g is None:
            continue
        for col, val in (("로트번호", r["lot"]), ("충진깊이", r["depth"]), ("성형치수", r["dim"]), ("충진비율", r["ratio"])):
            gv = g[H[col]]
            if col == "로트번호":
                if gv != val:
                    bad_v.append((key, col))
            elif not close(gv, val):
                bad_v.append((key, col))
        if g[H["로트전환후_순번"]] != r["k"]:
            bad_k.append(key)
    checks.append(["값 재현 (로트·충진깊이·성형치수·충진비율)", "PASS" if not bad_v else "FAIL",
                   "전부 일치" if not bad_v else f"불일치 {len(bad_v)} {bad_v[:3]}"])
    checks.append(["로트전환후_순번 재현", "PASS" if not bad_k else "FAIL",
                   "전부 일치" if not bad_k else f"불일치 {len(bad_k)} {bad_k[:3]}"])
    # 충진깊이 0 · 성형치수 정상 = 센서 누락 의심. 판정 규칙이 정해지기 전이라 실패로 보지 않고 건수만 대조한다.
    zero_ref = sum(1 for r in recs if r["depth"] is not None and r["depth"] <= 0 and r["dim"] is not None and r["dim"] > 0)
    zero_got = data["scope"].get("충진깊이0_치수정상")
    checks.append(["충진깊이 0 · 성형치수 정상 건수 (판정 보류, 값 보존)", "PASS" if zero_got == zero_ref else "FAIL",
                   f"결과 {zero_got} · 재계산 {zero_ref}"])
    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL", "원본 독립 재계산 일치" if overall else "불일치 있음"])
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    main()
