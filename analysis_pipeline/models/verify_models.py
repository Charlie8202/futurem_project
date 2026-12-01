"""예측 모델 결과 검증.

ML은 원본 재계산 대신 (a) 결정성 재현 (b) 구조 무결성 을 확인한다.

1. Target 누출 없음 (target 이 feature 에 없음)
2. feature 목록이 Dataset 컬럼의 부분집합 / n_train == 완비 행 수
3. 예측 잔차 = 측정 - 예측, 신뢰구간 = 예측 ± 반폭 (재계산)
4. 시간순 홀드아웃: test 행이 최근 20%, train 과 겹침 없음
5. B-2: best_model = 확장창 홀드아웃 R² 최고 / generalizes = (확장창 R² > 0.05)
6. random_state 고정 → 한 target 재학습 시 best_model·CV 지표 재현
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from analysis_pipeline.models.train_models import (  # noqa: E402
    CATEGORICAL, DATE_COL, MODEL_SPECS, train_target,
)


def close(a, b, tol=1e-6):
    return abs(float(a) - float(b)) <= tol + tol * abs(float(b))


def main():
    parser = argparse.ArgumentParser(description="예측 모델 검증")
    parser.add_argument("--dataset-json", required=True)
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--reproduce-target", default="소지비중_평균")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()

    raw = json.loads(Path(args.dataset_json).read_text(encoding="utf-8"))
    df = pd.DataFrame(raw["dataset"], columns=raw["dataset_headers"])
    dataset_cols = set(df.columns)
    # 학습과 같은 범위로 검증한다(2026-12-01) — train_models 가 통계제외 행을 빼고 config.model_products(M-25FR · MY-H53)만
    # 학습한다. 범위 없이 전 재질로 세면, 다른 재질에 입력이 생긴 순간(2026-01~08 혼련 조건 반영) 행 수 · 분할 · 재현이 어긋난다.
    if "통계제외" in df.columns:
        df = df[df["통계제외"] != "Y"].reset_index(drop=True)
    from analysis_pipeline.core import config as core_config, products as core_products
    allowed = core_products.model_products(core_config.load_config(args.config))
    if "제품" in df.columns and allowed:
        df = df[df["제품"].isin(allowed)].reset_index(drop=True)
    for c in df.columns:
        if not (str(c).startswith(("판정_", "고객판정_")) or (str(c).startswith("규격_") and str(c).endswith("_출처"))) and c not in (CATEGORICAL + ["로트번호", "표준shape", "연결상태", "온습도_출처", "재질",
                                    "G1연결", "G2연결", "G3연결", "G4연결", "4그룹완비", "미수집변수",
                                    "G2설비코드", "G2원본코드", "혼련최초시작", "혼련최종배출",
                                    "생산시작", "생산종료", "G3최초채취", "G4최초채취"]):
            df[c] = pd.to_numeric(df[c], errors="coerce")

    res = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    checks = []

    # 1. target 누출 + 2. feature ⊆ columns + 3. n_train 재계산
    leak, notcol, ncnt = [], [], []
    for target, r in res["targets"].items():
        if "skipped" in r:
            continue
        feats = r["features_numeric"] + r["features_categorical"]
        if target in feats:
            leak.append(target)
        for f in feats:
            if f not in dataset_cols:
                notcol.append((target, f))
        need = [c for c in r["features_numeric"]] + [target]
        exp_n = int(df.dropna(subset=need).shape[0])
        if exp_n != r["n_train"]:
            ncnt.append((target, exp_n, r["n_train"]))
    checks.append(["Target 누출 없음", "PASS" if not leak else "FAIL", f"누출: {leak}" if leak else "target 이 feature 에 없음"])
    checks.append(["Feature ⊆ Dataset 컬럼", "PASS" if not notcol else "FAIL", str(notcol[:3]) if notcol else "전부 존재"])
    checks.append(["n_train 재계산", "PASS" if not ncnt else "FAIL", str(ncnt) if ncnt else "완비 행 수 일치"])

    # 4. 예측 잔차 / 신뢰구간 재계산
    bad_resid = bad_band = 0
    for target, r in res["targets"].items():
        if "skipped" in r:
            continue
        half = r["interval_halfwidth"]
        for lot, shape, meas, pred, resid, lo, hi in r["predictions"]:
            if not close(resid, meas - pred, 1e-3):
                bad_resid += 1
            if not (close(lo, pred - half, 1e-3) and close(hi, pred + half, 1e-3)):
                bad_band += 1
    checks.append(["예측 잔차 = 측정 − 예측", "PASS" if bad_resid == 0 else "FAIL", f"불일치 {bad_resid}"])
    checks.append(["신뢰구간 = 예측 ± 반폭", "PASS" if bad_band == 0 else "FAIL", f"불일치 {bad_band}"])

    # 5. 홀드아웃 시간순
    ho_bad = []
    for target, r in res["targets"].items():
        if "skipped" in r or not r.get("holdout"):
            continue
        spec = MODEL_SPECS[target]
        numeric = [c for c in spec["numeric"] if c in df.columns and c != target]
        categorical = [c for c in CATEGORICAL if c in df.columns]
        data = df[numeric + categorical + [target, DATE_COL]].dropna(subset=numeric + [target])
        ordered = data.sort_values(DATE_COL, na_position="first")
        cut = int(len(ordered) * 0.8)
        exp_test_n = len(ordered) - cut
        exp_cut = str(ordered[DATE_COL].iloc[cut:].min())
        if exp_test_n != r["holdout"]["n_test"] or exp_cut != r["holdout"]["cutoff_date"]:
            ho_bad.append((target, exp_test_n, r["holdout"]["n_test"]))
    checks.append(["홀드아웃 시간순 분할", "PASS" if not ho_bad else "FAIL", str(ho_bad) if ho_bad else "test = 최근 20%, 겹침 없음"])

    # 6. B-2: 선택 기준·generalizes 플래그 일관성
    sel_bad, gen_bad = [], []
    for target, r in res["targets"].items():
        if "skipped" in r:
            continue
        comp = r.get("model_comparison", [])
        rated = [c for c in comp if c.get("홀드아웃_R2") is not None]
        if rated:
            top = max(rated, key=lambda c: (c["홀드아웃_R2"], c["CV_R2"]))
            if top["model"] != r["best_model"]:
                sel_bad.append((target, r["best_model"], top["model"]))
        exp = (r.get("holdout") or {}).get("holdout_expanding_R2")
        if exp is not None and bool(exp > 0.05) != bool(r.get("generalizes")):
            gen_bad.append((target, exp, r.get("generalizes")))
    checks.append(["모델 선택 = 확장창 홀드아웃 R² 최고", "PASS" if not sel_bad else "FAIL",
                   "전부 일치" if not sel_bad else str(sel_bad)])
    checks.append(["generalizes 플래그 = (확장창 R² > 0.05)", "PASS" if not gen_bad else "FAIL",
                   "전부 일치" if not gen_bad else str(gen_bad)])

    # 7. 결정성 재현 (한 target 재학습)
    tgt = args.reproduce_target
    if tgt in res["targets"] and "skipped" not in res["targets"][tgt]:
        rerun = train_target(df, tgt, MODEL_SPECS[tgt], artifact_dir=None)
        orig = res["targets"][tgt]
        same = (rerun["best_model"] == orig["best_model"]
                and close(rerun["cv"]["R2"], orig["cv"]["R2"], 1e-4)
                and close(rerun["cv"]["MAE"], orig["cv"]["MAE"], 1e-4)
                and rerun["n_train"] == orig["n_train"])
        checks.append([f"결정성 재현 ({tgt})", "PASS" if same else "FAIL",
                       f"재실행 best={rerun['best_model']} R2={rerun['cv']['R2']} / 원본 {orig['best_model']} R2={orig['cv']['R2']}"])
    else:
        checks.append(["결정성 재현", "SKIP", f"{tgt} 없음"])

    overall = all(c[1] in ("PASS", "SKIP") for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL", "결정성·구조 확인 완료" if overall else "불일치 확인 필요"])

    res["verification_headers"] = ["검증항목", "결과", "상세"]
    res["verification"] = checks
    Path(args.input_json).write_text(json.dumps(res, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    raise SystemExit(0 if overall else 1)


if __name__ == "__main__":
    main()
