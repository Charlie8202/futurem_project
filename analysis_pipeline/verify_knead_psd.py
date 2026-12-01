"""혼련물 입도(PSD) 로트 특성 독립 재현 검증.

원본 xlsx 를 파이프라인과 무관하게 다시 읽어 로트별 5개 관리점 통계·평가·검사유형을 재계산하고
knead_psd_lot_features.json 과 대조한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import products as core_products  # noqa: E402

LOT_RE = re.compile(r"^\d{6}P\d{4}$")
# 원본 열 인덱스 (0-base) — schemas/knead_psd.json 과 동일
C = {"material": 1, "equipment": 3, "recipe": 5, "lot": 7,
     "p335": 14, "p280": 15, "p100": 19, "p0300": 22, "p0075": 25,
     "itype": 27, "eval": 28, "sample": 32}
POINTS = [("p335", "혼련입도_3.35mm이상"), ("p280", "혼련입도_2.80mm이상"),
          ("p100", "혼련입도_1.00mm이상"), ("p0300", "혼련입도_0.300mm이하"),
          ("p0075", "혼련입도_0.075mm이하")]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def txt(v):
    return "" if v is None else str(v).strip()


def read_raw(cfg):
    files = core_config.source_files(cfg, "knead_psd")
    linked, unlinked, invalid = defaultdict(list), 0, 0
    for fp in files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        ws = wb.active
        width = max(C.values()) + 1
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue
            if len(row) < width:   # 다시 쓴 사본은 끝쪽 빈 칸이 잘린다(2026-12-01) — None 으로 채운다
                row = tuple(row) + (None,) * (width - len(row))
            product = core_products.product_of_psd(cfg, txt(row[C["material"]]))
            if not product:
                invalid += 1
                continue
            lot = txt(row[C["lot"]])
            rec = {"lot": lot, "recipe": txt(row[C["recipe"]]), "equipment": txt(row[C["equipment"]]),
                   "itype": txt(row[C["itype"]]), "eval": txt(row[C["eval"]])}
            for k, _ in POINTS:
                rec[k] = num(row[C[k]])
            if LOT_RE.fullmatch(lot):
                linked[(lot, product)].append(rec)
            else:
                unlinked += 1
    return linked, unlinked, invalid


def main():
    ap = argparse.ArgumentParser(description="혼련물 입도 독립 재현 검증")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    h = {name: i for i, name in enumerate(data["summary_headers"])}
    pipe = {(row[h["로트번호"]], row[h["제품"]]): row for row in data["summary"]}

    linked, unlinked, invalid = read_raw(cfg)
    checks = []

    # 1. scope
    scope = data["scope"]
    ok = (scope["linked_rows"] == sum(len(v) for v in linked.values())
          and scope["unlinked_rows"] == unlinked
          and scope["invalid"].get("재질코드", 0) == invalid
          and scope["lot_keys"] == len(linked) == len(pipe))
    checks.append(["scope 재현", "PASS" if ok else "FAIL",
                   f"연결행 {sum(len(v) for v in linked.values())}, 미연결 {unlinked}, 무효 {invalid}, 로트+제품 {len(linked)}"])

    # 2. 로트별 5개 관리점 평균·표준편차 + 검사행수·불합격 + 검사유형
    bad = []
    for lot, recs in linked.items():
        pr = pipe.get(lot)
        if pr is None:
            bad.append((lot, "결과에 없음"))
            continue
        if pr[h["혼련입도_검사행수"]] != len(recs):
            bad.append((lot, f"검사행수 {pr[h['혼련입도_검사행수']]} != {len(recs)}"))
        fail_n = sum(1 for r in recs if r["eval"] == "불합격")
        if pr[h["불합격건수"]] != fail_n:
            bad.append((lot, f"불합격 {pr[h['불합격건수']]} != {fail_n}"))
        gen = sum(1 for r in recs if r["itype"] == "일반검사")
        test = sum(1 for r in recs if r["itype"] == "TEST")
        exp_type = "혼재" if gen and test else ("일반검사" if gen else ("TEST" if test else ""))
        if pr[h["혼련입도_검사유형"]] != exp_type:
            bad.append((lot, f"검사유형 {pr[h['혼련입도_검사유형']]} != {exp_type}"))
        for key, prefix in POINTS:
            arr = np.asarray([r[key] for r in recs if r[key] is not None], dtype=float)
            exp_n = int(arr.size)
            exp_mean = float(arr.mean()) if arr.size else None
            exp_std = (float(arr.std(ddof=1)) if arr.size > 1 else 0.0) if arr.size else None
            if pr[h[f"{prefix}_유효행수"]] != exp_n:
                bad.append((lot, f"{prefix} 유효행수"))
            for label, got, exp in ((f"{prefix}_평균", pr[h[f"{prefix}_평균"]], exp_mean),
                                    (f"{prefix}_표준편차", pr[h[f"{prefix}_표준편차"]], exp_std)):
                if exp is None:
                    if got is not None:
                        bad.append((lot, f"{label} {got} != None"))
                elif got is None or abs(got - exp) > 1e-6:
                    bad.append((lot, f"{label} {got} != {exp}"))
        if len(bad) > 20:
            break
    checks.append(["로트별 관리점 통계·평가·검사유형 재현", "PASS" if not bad else "FAIL",
                   "전체 로트 일치" if not bad else f"불일치 {bad[:5]}"])

    # 3. 검사행 곱 방지: 로트별 검사행수 합 == 연결 원본행수
    row_sum = sum(pr[h["혼련입도_검사행수"]] for pr in pipe.values())
    raw = sum(len(v) for v in linked.values())
    checks.append(["검사행 곱 방지", "PASS" if row_sum == raw else "FAIL",
                   f"결과 합 {row_sum} / 원본 {raw}"])

    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 일치" if overall else "불일치 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    Path(args.input_json).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    main()
