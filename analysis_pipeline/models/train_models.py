"""기초 예측 모델 (기획서 AI Model A·B).

- Model A: 혼련·성형·환경 조건 → 소지비중
- Model B: 위 + 소지비중 → 부피비중 / 기공률 / 압축강도 (각각 별도)

Ridge · RandomForest · GradientBoosting 비교, 5-fold CV + 시간순 홀드아웃.
규격 확정 전이므로 정확도 목표를 고정하지 않고 탐색적으로 해석한다.

사용:
  python -m analysis_pipeline.models.train_models --config analysis_pipeline/config.json \
      --dataset-json outputs/.../analysis_dataset.json --output-json outputs/.../model_results.json \
      --artifact-dir outputs/.../artifacts
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

RANDOM_STATE = 42

# B-1 (2026-09-10): 물리적 인과 후보만. 응답 변수(총혼련시간·혼련물온도)·
# 데이터 상태 지표(NG율·전체0행수)·shape 대리(소지부피)·계절 중복 컬럼 제거.
# 빠진 변수는 대시보드 '읽기 전용' 로 유지(모델 입력 아님).
CORE_NUMERIC = [
    # 성형 조건 (조절 노브)
    "고압측정_평균", "진공도_평균", "충진깊이_평균", "성형시간_평균",
    # 혼련 조건 (조절 가능 / 점도 대리)
    "바인더온도_평균", "원료투입_소요시간_평균", "액상투입_소요시간_평균",
    # 측정 공정 상태 (부분 응답이나 로터 부하 실측 대리 — 유지 결정)
    "Mixer모터전류_평균",
    # 원료(CFMG) 입고 물성 (2026-10-07: 화학성분 3개 → 물성 3개로 교체).
    # 화학성분을 뺀 이유: 시간창(t-90~t-30일) 추정 연결이라 같은 날짜면 값이 같고
    # (로트 특성이 아니라 날짜 특성), 시기와 강하게 교락한다(Fe2O3 ↔ 시간 r=-0.80).
    # 모터전류 분석에서 Fe2O3 단순상관 +0.55 가 시간 통제 후 -0.10 으로 소멸했다.
    # 물성도 같은 시간창을 쓰므로 한계는 동일하나, 흡수율·기공율은 바인더 흡수와
    # 물리적 연결이 뚜렷해 사용자 지시로 시험 투입한다.
    "원료_부피비중_가중", "원료_기공율_가중", "원료_흡수율_가중",
    # 혼련물 미분율
    "혼련입도_0.075mm이하_평균",
    # 계절 대리 1개 (성형_기온_범위·공장습도와 중복 제거)
    "공장온도_종합",
]
# 공장(B5·B6·B7)은 범주형에 넣지 않는다 — 2026-10-21 실측 후 되돌림(C-3 → C-2).
# B5·B6 후공정 검사가 들어와 최종물성 라벨이 784 → 2,001 행으로 늘었지만, 그 공장은
# 혼련·성형 데이터가 사실상 없어(B6 G1연결 1.4% · G2연결 0% / B5 20.6% · 0%) 모델
# 입력이 비어 학습에서 탈락한다. 결과적으로 표본은 565 로 그대로인데 희소 범주만
# 늘어 성능이 떨어졌다 — 기공률 +0.192 → +0.102, 압축강도 +0.085 → -0.037(일반화 상실).
# 모델 선택이 GradientBoosting → Ridge_strong 으로 바뀐 것도 규제가 더 필요해진 신호다.
# 공장별 차이를 학습하려면 B5·B6 의 혼련·성형 데이터가 먼저 필요하다.
# 그때까지 모델은 B7 기준으로 두고, 공장 간 비교는 기술통계로 한다.
CATEGORICAL = ["제품", "배합", "바인더유형"]
DATE_COL = "생산시작"
ONEHOT_MIN_FREQ = 15  # B-1: 10 → 15 (희소 배합을 조금 더 묶음)

# 건조는 소지비중 측정(성형 직후) 이후 공정 → 소지비중 예측에 넣으면 시간 누출. Model B 전용.
DRY_EXTRA = ["건조로_피크_평균"]  # B-1: 전체평균 제거(피크와 상관 높음)
MODEL_B = CORE_NUMERIC + ["소지비중_평균"] + DRY_EXTRA

MODEL_SPECS = {
    "소지비중_평균": {"numeric": CORE_NUMERIC, "label": "Model A · 소지비중"},
    "부피비중_평균": {"numeric": MODEL_B, "label": "Model B · 부피비중"},
    "기공률_평균": {"numeric": MODEL_B, "label": "Model B · 기공률"},
    "압축강도_평균": {"numeric": MODEL_B, "label": "Model B · 압축강도"},
}


def _estimators():
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import ElasticNet, Ridge
    return {
        "Ridge": Ridge(alpha=1.0),
        "Ridge_strong": Ridge(alpha=10.0),
        "ElasticNet": ElasticNet(alpha=0.1, l1_ratio=0.5, random_state=RANDOM_STATE, max_iter=10000),
        "RandomForest": RandomForestRegressor(
            n_estimators=300, min_samples_leaf=5, random_state=RANDOM_STATE, n_jobs=-1),
        "GradientBoosting": GradientBoostingRegressor(
            n_estimators=200, max_depth=2, learning_rate=0.03, subsample=0.8,
            random_state=RANDOM_STATE),
    }


def _pipeline(estimator, numeric, categorical):
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    pre = ColumnTransformer([
        ("num", StandardScaler(), numeric),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=ONEHOT_MIN_FREQ,
                              sparse_output=False), categorical),
    ])
    return Pipeline([("pre", pre), ("model", estimator)])


def _metrics(y_true, y_pred):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    return {
        "MAE": float(mean_absolute_error(y_true, y_pred)),
        "RMSE": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "R2": float(r2_score(y_true, y_pred)),
    }


def _time_holdout(data, numeric, categorical, target, est_name, frac=0.8):
    """단일 시간순 홀드아웃 (최근 1-frac). → dict 또는 {}."""
    ordered = data.sort_values(DATE_COL, na_position="first")
    cut = int(len(ordered) * frac)
    tr_idx, te_idx = ordered.index[:cut], ordered.index[cut:]
    if len(te_idx) < 10:
        return {}
    p = _pipeline(dict(_estimators())[est_name], numeric, categorical)
    p.fit(data.loc[tr_idx, numeric + categorical], data.loc[tr_idx, target].to_numpy(float))
    pred = p.predict(data.loc[te_idx, numeric + categorical])
    return {"n_test": len(te_idx), "cutoff_date": str(ordered.loc[te_idx, DATE_COL].min()),
            **{k: round(v, 4) for k, v in _metrics(data.loc[te_idx, target].to_numpy(float), pred).items()}}


def _expanding_holdout(data, numeric, categorical, target, est_name):
    """확장창 홀드아웃: 60/73/87% 시점까지 학습 → 각 다음 구간 테스트 → 평균 R²·MAE.
    단일 20% 분할보다 시점 우연에 덜 좌우된다."""
    ordered = data.sort_values(DATE_COL, na_position="first")
    n = len(ordered)
    cuts = [int(n * 0.60), int(n * 0.733), int(n * 0.867), n]
    r2s, maes, ntot = [], [], 0
    for i in range(3):
        tr, te = ordered.index[:cuts[i]], ordered.index[cuts[i]:cuts[i + 1]]
        if len(te) < 8 or len(tr) < 40:
            continue
        p = _pipeline(dict(_estimators())[est_name], numeric, categorical)
        p.fit(data.loc[tr, numeric + categorical], data.loc[tr, target].to_numpy(float))
        m = _metrics(data.loc[te, target].to_numpy(float), p.predict(data.loc[te, numeric + categorical]))
        r2s.append(m["R2"]); maes.append(m["MAE"]); ntot += len(te)
    if not r2s:
        return {}
    return {"folds": len(r2s), "n_test_total": ntot,
            "R2": round(float(np.mean(r2s)), 4), "R2_folds": [round(x, 3) for x in r2s],
            "MAE": round(float(np.mean(maes)), 4)}


def train_target(df: pd.DataFrame, target: str, spec: dict, artifact_dir: Path | None):
    from sklearn.inspection import permutation_importance
    from sklearn.model_selection import KFold, cross_val_predict

    numeric = [c for c in spec["numeric"] if c in df.columns and c != target]
    categorical = [c for c in CATEGORICAL if c in df.columns]
    cols = numeric + categorical + [target, DATE_COL]
    data = df[cols].copy()
    data = data.dropna(subset=numeric + [target])
    for cc in categorical:
        data[cc] = data[cc].replace("", pd.NA).fillna("(미상)")
    n = len(data)
    if n < 40:
        return {"skipped": f"학습 행 {n} < 40, 모델 생략"}

    X = data[numeric + categorical]
    y = data[target].to_numpy(dtype=float)
    kf = KFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)

    # B-2: 모든 estimator 의 CV + 확장창 홀드아웃 → 홀드아웃 R² 기준 선택 (CV 는 tiebreak)
    comparison = []
    oof_by_name = {}
    for name, est in _estimators().items():
        oof = cross_val_predict(_pipeline(est, numeric, categorical), X, y, cv=kf)
        oof_by_name[name] = oof
        m = _metrics(y, oof)
        r2_folds = []
        for tr, te in kf.split(X):
            p = _pipeline(dict(_estimators())[name], numeric, categorical).fit(X.iloc[tr], y[tr])
            r2_folds.append(_metrics(y[te], p.predict(X.iloc[te]))["R2"])
        exp = _expanding_holdout(data, numeric, categorical, target, name)
        comparison.append({"model": name, "CV_R2": round(m["R2"], 4), "CV_MAE": round(m["MAE"], 4),
                           "CV_RMSE": round(m["RMSE"], 4), "CV_R2_std": round(float(np.std(r2_folds)), 4),
                           "홀드아웃_R2": exp.get("R2"), "홀드아웃_MAE": exp.get("MAE")})

    def _key(c):
        return (c["홀드아웃_R2"] if c["홀드아웃_R2"] is not None else -9.9, c["CV_R2"])
    best = max(comparison, key=_key)
    best_name = best["model"]
    best_oof = oof_by_name[best_name]
    best_pipe = _pipeline(dict(_estimators())[best_name], numeric, categorical)

    # 단일 20% 홀드아웃 (기존 검증·표시 호환) + 확장창 결과
    holdout = _time_holdout(data, numeric, categorical, target, best_name, frac=0.8)
    exp_best = _expanding_holdout(data, numeric, categorical, target, best_name)
    if holdout:
        holdout["holdout_expanding_R2"] = exp_best.get("R2")
        holdout["holdout_expanding_folds"] = exp_best.get("R2_folds")
    gen_r2 = exp_best.get("R2")
    generalizes = gen_r2 is not None and gen_r2 > 0.05  # 확장창 평균 R² > 0.05 이면 '미래 예측 가능'

    # 최종 적합 + permutation importance
    best_pipe.fit(X, y)
    perm = permutation_importance(best_pipe, X, y, n_repeats=10, random_state=RANDOM_STATE, scoring="r2")
    imp = sorted(
        [[str(f), float(perm.importances_mean[i]), float(perm.importances_std[i])]
         for i, f in enumerate(numeric + categorical)],
        key=lambda r: r[1], reverse=True,
    )

    residual_std = float(np.std(y - best_oof, ddof=1))
    band = 1.96 * float(np.sqrt(_metrics(y, best_oof)["RMSE"] ** 2))
    preds = []
    idx = data.index
    for i, ridx in enumerate(idx):
        m_val, p_val = float(y[i]), float(best_oof[i])
        preds.append([
            df.loc[ridx, "로트번호"], df.loc[ridx, "표준shape"],
            round(m_val, 4), round(p_val, 4), round(m_val - p_val, 4),
            round(p_val - band, 4), round(p_val + band, 4),
        ])

    if artifact_dir is not None:
        import joblib
        artifact_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"pipeline": best_pipe, "numeric": numeric, "categorical": categorical, "target": target},
            artifact_dir / f"{target}.joblib",
        )

    cv_of_best = next(c for c in comparison if c["model"] == best_name)
    ordered = data.sort_values(DATE_COL, na_position="first")
    return {
        "label": spec["label"],
        "n_train": n,
        "features_numeric": numeric,
        "features_categorical": categorical,
        "model_comparison": comparison,
        "best_model": best_name,
        "best_select_by": "확장창 홀드아웃 R² (CV tiebreak)",
        "generalizes": bool(generalizes),
        "cv": {"model": best_name, "R2": cv_of_best["CV_R2"], "MAE": cv_of_best["CV_MAE"],
               "RMSE": cv_of_best["CV_RMSE"], "R2_std": cv_of_best["CV_R2_std"]},
        "holdout": holdout,
        "feature_importance": imp,
        "residual_std": round(residual_std, 4),
        "interval_halfwidth": round(band, 4),
        "predictions": preds,
        "date_range": [str(ordered[DATE_COL].min()), str(ordered[DATE_COL].max())],
    }


def main():
    parser = argparse.ArgumentParser(description="기초 예측 모델 학습")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--dataset-json", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--artifact-dir")
    args = parser.parse_args()

    raw = json.loads(Path(args.dataset_json).read_text(encoding="utf-8"))
    df = pd.DataFrame(raw["dataset"], columns=raw["dataset_headers"])

    # 통계제외 제품(확인필요)은 학습에서 뺀다. 어떤 제품으로 학습했는지는 결과에 기록한다.
    if "통계제외" in df.columns:
        df = df[df["통계제외"] != "Y"].reset_index(drop=True)
    # 모델 범위는 config.model_products 로 고정한다(2026-11-25 — 분석 대상 확대와 분리).
    from analysis_pipeline.core import config as core_config, products as core_products
    allowed = core_products.model_products(core_config.load_config(args.config))
    if "제품" in df.columns and allowed:
        df = df[df["제품"].isin(allowed)].reset_index(drop=True)
    trained_products = (sorted(df["제품"].dropna().unique().tolist())
                        if "제품" in df.columns else [])

    for c in df.columns:
        if not (str(c).startswith(("판정_", "고객판정_")) or (str(c).startswith("규격_") and str(c).endswith("_출처"))) and c not in (CATEGORICAL + ["로트번호", "제품", "통계제외", "표준shape", "연결상태", "온습도_출처", "재질",
                                    "G1연결", "G2연결", "G3연결", "G4연결", "4그룹완비", "미수집변수",
                                    "G2설비코드", "G2원본코드", "혼련최초시작", "혼련최종배출",
                                    # 공장·성형기는 문자열이다. 모델 변수로 쓰지 않지만
                                    # 숫자 변환하면 전부 NaN 이 되므로 제외한다.
                                    "공장", "성형기",
                                    "생산시작", "생산종료", "G3최초채취", "G4최초채취"]):
            df[c] = pd.to_numeric(df[c], errors="coerce")

    artifact_dir = Path(args.artifact_dir) if args.artifact_dir else None
    results = {}
    for target, spec in MODEL_SPECS.items():
        results[target] = train_target(df, target, spec, artifact_dir)

    out = {
        "model_version": date.today().isoformat(),
        "trained_products": trained_products,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "random_state": RANDOM_STATE,
        "algorithm_pool": list(_estimators().keys()),
        "cv": "KFold(5, shuffle, random_state=42) — 각 행이 고유 로트+shape 이므로 로트 단위 CV",
        "select_criterion": "확장창 시간 홀드아웃 R² 최고 (동률이면 CV R²). generalizes = 확장창 R² > 0.05",
        "targets": results,
        "notes": [
            "B-1: feature 를 물리적 인과 후보로 축소(응답변수·데이터상태지표·계절중복 제거). 배합 one-hot min_freq 15.",
            "B-2: 모델 선택 기준을 CV → 확장창 시간 홀드아웃 R². Ridge_strong·ElasticNet 추가.",
            "generalizes=false 인 지표는 미래 시점 예측력이 없음(평균 예측 수준) — 탐색·방향성으로만.",
            "예측 신뢰구간은 CV RMSE 기반 경험적 구간(±1.96·RMSE), 정식 예측구간 아님.",
            "혼련 변수는 일부 로트에만 존재 → 해당 모델의 n_train 이 줄어든다.",
            "압축강도는 원본 단위(kgf/cm² 계열 추정).",
            "trained_products 에 없는 제품은 예측 범위 밖 — 대시보드가 경고를 표시한다.",
            "통계제외=Y (확인필요 제품) 행은 학습에서 제외한다.",
        ],
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    summary = {t: (r.get("skipped") or {
        "best": r["best_model"], "n": r["n_train"], "cv_R2": r["cv"]["R2"],
        "holdout_R2": (r.get("holdout") or {}).get("holdout_expanding_R2"),
        "generalizes": r.get("generalizes")})
        for t, r in results.items()}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
