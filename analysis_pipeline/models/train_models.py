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

NUMERIC_BASE = [
    "고압측정_평균", "진공도_평균", "성형치수_평균", "충진깊이_평균", "성형시간_평균",
    "공장온도_종합", "공장습도_종합", "성형_기온_범위", "성형_습도_범위",
    "소지부피_평균", "혼련물온도_평균", "총혼련시간_평균초", "Mixer모터전류_평균",
    "바인더온도_평균", "원료투입_소요시간_평균", "액상투입_소요시간_평균",
    "NG구분기록률", "전체0행수",
    # 혼련물 입도 (조립율·미분율) — 약 81% 로트에 존재, 결측 로트는 학습에서 제외됨
    "혼련입도_1.00mm이상_평균", "혼련입도_0.075mm이하_평균",
    # 원료(CFMG) 대표값 — 혼련 시각 이전 시간창 근사(ESTIMATED), 약 96% 로트에 존재
    "원료_MgO_가중", "원료_SiO2_가중", "원료_Fe2O3_가중",
]
CATEGORICAL = ["배합", "바인더유형"]
DATE_COL = "생산시작"

# 건조는 소지비중 측정(성형 직후) 이후 공정 → 소지비중 예측에 넣으면 시간 누출. Model B 전용.
DRY_EXTRA = ["건조로_피크_평균", "건조로_전체_평균"]
MODEL_B = NUMERIC_BASE + ["소지비중_평균"] + DRY_EXTRA

MODEL_SPECS = {
    "소지비중_평균": {"numeric": NUMERIC_BASE, "label": "Model A · 소지비중"},
    "부피비중_평균": {"numeric": MODEL_B, "label": "Model B · 부피비중"},
    "기공률_평균": {"numeric": MODEL_B, "label": "Model B · 기공률"},
    "압축강도_평균": {"numeric": MODEL_B, "label": "Model B · 압축강도"},
}


def _estimators():
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import Ridge
    return {
        "Ridge": Ridge(alpha=1.0, random_state=RANDOM_STATE),
        "RandomForest": RandomForestRegressor(
            n_estimators=300, min_samples_leaf=3, random_state=RANDOM_STATE, n_jobs=-1),
        "GradientBoosting": GradientBoostingRegressor(
            n_estimators=200, max_depth=2, learning_rate=0.05, subsample=0.9,
            random_state=RANDOM_STATE),
    }


def _pipeline(estimator, numeric, categorical):
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    pre = ColumnTransformer([
        ("num", StandardScaler(), numeric),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=10, sparse_output=False), categorical),
    ])
    return Pipeline([("pre", pre), ("model", estimator)])


def _metrics(y_true, y_pred):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    return {
        "MAE": float(mean_absolute_error(y_true, y_pred)),
        "RMSE": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "R2": float(r2_score(y_true, y_pred)),
    }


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

    comparison = []
    best_name, best_r2, best_pipe, best_oof = None, -1e9, None, None
    for name, est in _estimators().items():
        pipe = _pipeline(est, numeric, categorical)
        oof = cross_val_predict(pipe, X, y, cv=kf)
        m = _metrics(y, oof)
        r2_folds = []
        for tr, te in kf.split(X):
            p = _pipeline(dict(_estimators())[name], numeric, categorical).fit(X.iloc[tr], y[tr])
            r2_folds.append(_metrics(y[te], p.predict(X.iloc[te]))["R2"])
        m["R2_std"] = float(np.std(r2_folds))
        comparison.append({"model": name, **{k: round(v, 4) for k, v in m.items()}})
        if m["R2"] > best_r2:
            best_name, best_r2, best_oof = name, m["R2"], oof
            best_pipe = _pipeline(dict(_estimators())[name], numeric, categorical)

    # 시간순 홀드아웃 (최근 20%)
    ordered = data.sort_values(DATE_COL, na_position="first")
    cut = int(len(ordered) * 0.8)
    tr_idx, te_idx = ordered.index[:cut], ordered.index[cut:]
    holdout = {}
    if len(te_idx) >= 10:
        hp = _pipeline(dict(_estimators())[best_name], numeric, categorical)
        hp.fit(data.loc[tr_idx, numeric + categorical], data.loc[tr_idx, target].to_numpy(float))
        pred_te = hp.predict(data.loc[te_idx, numeric + categorical])
        holdout = {
            "n_test": len(te_idx),
            "cutoff_date": str(ordered.loc[te_idx, DATE_COL].min()),
            **{k: round(v, 4) for k, v in _metrics(data.loc[te_idx, target].to_numpy(float), pred_te).items()},
        }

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

    return {
        "label": spec["label"],
        "n_train": n,
        "features_numeric": numeric,
        "features_categorical": categorical,
        "model_comparison": comparison,
        "best_model": best_name,
        "cv": next(c for c in comparison if c["model"] == best_name),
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
    for c in df.columns:
        if c not in (CATEGORICAL + ["로트번호", "표준shape", "연결상태", "온습도_출처", "재질",
                                    "G1연결", "G2연결", "G3연결", "G4연결", "4그룹완비", "미수집변수",
                                    "G2설비코드", "G2원본코드", "혼련최초시작", "혼련최종배출",
                                    "생산시작", "생산종료", "G3최초채취", "G4최초채취"]):
            df[c] = pd.to_numeric(df[c], errors="coerce")

    artifact_dir = Path(args.artifact_dir) if args.artifact_dir else None
    results = {}
    for target, spec in MODEL_SPECS.items():
        results[target] = train_target(df, target, spec, artifact_dir)

    out = {
        "model_version": date.today().isoformat(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "random_state": RANDOM_STATE,
        "algorithm_pool": ["Ridge", "RandomForest", "GradientBoosting"],
        "cv": "KFold(5, shuffle, random_state=42) — 각 행이 고유 로트+shape 이므로 로트 단위 CV",
        "targets": results,
        "notes": [
            "규격·단위 확정 전 — 정확도 목표를 고정하지 않고 탐색적으로 해석",
            "학습 데이터가 적어(수백 행) 과적합 위험. CV 표준편차를 함께 본다",
            "예측 신뢰구간은 CV RMSE 기반 경험적 구간(±1.96·RMSE), 정식 예측구간 아님",
            "혼련 변수는 일부 로트에만 존재 → 해당 모델의 n_train 이 줄어든다",
            "압축강도는 원본 단위(kgf/cm² 계열 추정)",
        ],
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    summary = {t: (r.get("skipped") or {"best": r["best_model"], "n": r["n_train"], "cv_R2": r["cv"]["R2"]})
               for t, r in results.items()}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
