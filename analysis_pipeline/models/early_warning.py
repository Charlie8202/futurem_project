"""최종 불량 조기 경보 (분류).

'미래 로트의 품질 수치'를 맞히는 회귀가 현재 데이터로 안 되므로(train_models B-2),
'이 로트가 최종 불량 위험이 높은가'만 가려낸다. 정확한 예측이 아니라 **위험 로트 플래그**.
평가 기준: 단순 중간 관문 규칙 baseline 을 이기는가.

- Target: 최종 불량 = ① 원본 G4 평가 불합격(건수≥1) OR ② 물성 3축(부피비중·기공률·압축강도) 규격 이탈
- 대상: G4 검사 기록 있는 로트 (~716), 불량 ~31
- Feature: 공정 노브(train_models MODEL_B) + 중간 관문 이탈 플래그 + 바인더유형 + 겨울 플래그
- 모델: 관문 규칙 baseline / L2 로지스틱(balanced) / 얕은 GBM
- 평가: 시간순 홀드아웃(최근 20%) + 확장창. PR-AUC, recall@top20%/30%, 관문규칙 대비

사용:
  python -m analysis_pipeline.models.early_warning --config analysis_pipeline/config.json \
      --dataset-json .../analysis_dataset.json --output-json .../early_warning.json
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

from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.models.train_models import CORE_NUMERIC, DATE_COL, RANDOM_STATE  # noqa: E402

FINAL_PHYS = ["부피비중_평균", "기공률_평균", "압축강도_평균"]
# MES 가 물성 3개를 표본 2개·불량허용 0 으로 검사한다 → 2개 중 하나라도 규격을
# 벗어나면 이탈이다. 평균으로 판정하면 개별 이탈이 가려지므로 최악값을 쓴다
# (min 규격은 최솟값, max 규격은 최댓값). 2026-10-20 사용자 확인.
WORST_COLS = {
    "부피비중_평균": ("부피비중_최소", "부피비중_최대"),
    "기공률_평균": ("기공률_최소", "기공률_최대"),
    "압축강도_평균": ("압축강도_최소", "압축강도_최대"),
}
GATE_FIELDS = {
    "소지비중_규격이탈": "소지비중_평균",
    "입도_2.80mm_규격이탈": "혼련입도_2.80mm이상_평균",
    "입도_1.00mm_규격이탈": "혼련입도_1.00mm이상_평균",
    "입도_0.300mm_규격이탈": "혼련입도_0.300mm이하_평균",
}


def _verdict(v, sp):
    if v is None or pd.isna(v):
        return "미상"
    lo, hi = sp.get("min"), sp.get("max")
    if lo is not None and v < lo:
        return "이탈"
    if hi is not None and v > hi:
        return "이탈"
    return "적합"


def _verdict_worst(lo_v, hi_v, sp):
    """표본 중 최악값 판정. min/max 열이 없으면 호출하지 않는다."""
    if (lo_v is None or pd.isna(lo_v)) and (hi_v is None or pd.isna(hi_v)):
        return "미상"
    lo, hi = sp.get("min"), sp.get("max")
    if lo is not None and lo_v is not None and not pd.isna(lo_v) and lo_v < lo:
        return "이탈"
    if hi is not None and hi_v is not None and not pd.isna(hi_v) and hi_v > hi:
        return "이탈"
    return "적합"


def _prep(df, specs, spec_doc=None):
    d = df.copy()
    # 통계제외(확인필요) 제품은 학습·판정에서 뺀다
    if "통계제외" in d.columns:
        d = d[d["통계제외"] != "Y"].reset_index(drop=True)
    for c in d.columns:
        if not (str(c).startswith(("판정_", "고객판정_")) or (str(c).startswith("규격_") and str(c).endswith("_출처"))) and c not in ("로트번호", "제품", "통계제외", "표준shape", "배합", "바인더유형", "연결상태", "온습도_출처",
                     "재질", "G1연결", "G2연결", "G3연결", "G4연결", "4그룹완비", "미수집변수",
                     "G2설비코드", "G2원본코드", "혼련최초시작", "혼련최종배출",
                     "생산시작", "생산종료", "G3최초채취", "G4최초채취"):
            d[c] = pd.to_numeric(d[c], errors="coerce")

    # 행별 적용 규격 (제품별로 다를 수 있다)
    if spec_doc and "제품" in d.columns:
        row_specs = [core_products.resolve_specs(spec_doc, p) for p in d["제품"].fillna("")]
    else:
        row_specs = [specs] * len(d)

    def _col_verdict(field):
        """Dataset 의 판정 열(판정_<항목>, core/lot_specs — MES 규격 행 일원화 2026-11-30)이 있으면 그것을 쓴다.
        없을 때(예전 Dataset)만 예전처럼 quality_specs 로 직접 판정한다 — 물성 3개는 최악값, 그 밖은 평균."""
        vcol = "판정_" + field.replace("_평균", "")
        if vcol in d.columns:
            return d[vcol].fillna("미상").astype(str)
        cols = WORST_COLS.get(field)
        if cols and all(c in d.columns for c in cols):
            lo_s = pd.to_numeric(d[cols[0]], errors="coerce")
            hi_s = pd.to_numeric(d[cols[1]], errors="coerce")
            return pd.Series(
                [_verdict_worst(lo_v, hi_v, rs.get(field) or {}) if rs.get(field) else "미상"
                 for lo_v, hi_v, rs in zip(lo_s, hi_s, row_specs)],
                index=d.index)
        return pd.Series(
            [_verdict(v, rs.get(field) or {}) if rs.get(field) else "미상"
             for v, rs in zip(d[field], row_specs)],
            index=d.index)

    g4j = d["G4검사행수"].fillna(0) > 0
    g4d = (d["G4불합격건수"].fillna(0) > 0) & g4j
    verd = pd.DataFrame({c: _col_verdict(c) for c in FINAL_PHYS})
    core_judged = (verd != "미상").any(axis=1)
    core_defect = (verd == "이탈").any(axis=1) & core_judged

    d = d[g4j].copy()
    d["_불량"] = ((g4d | core_defect) & (g4j | core_judged))[g4j].astype(int)
    # g4j 로 행이 줄었으므로 규격 목록도 같은 행만 남긴다
    row_specs = [rs for rs, keep in zip(row_specs, g4j) if keep]

    # 중간 관문 이탈 플래그
    for flag, field in GATE_FIELDS.items():
        if field in d.columns and any(rs.get(field) for rs in row_specs):
            vals = [_verdict(v, rs.get(field) or {}) if rs.get(field) else "미상"
                    for v, rs in zip(d[field], row_specs)]
            d[flag] = pd.Series(vals, index=d.index).map({"이탈": 1.0, "적합": 0.0})
        else:
            d[flag] = np.nan

    # 겨울 플래그
    t = pd.to_datetime(d[DATE_COL], errors="coerce")
    t = t.fillna(pd.to_datetime(d["G3최초채취"], errors="coerce"))
    d["_겨울"] = t.dt.month.isin([12, 1, 2]).astype(float)
    d["_생산시각"] = t
    d["_바인더_이액"] = (d["바인더유형"] == "이액형").astype(float)
    return d


def _rule_eval(y, flag):
    """규칙(불리언) → recall, precision, 플래그수."""
    flag = flag.fillna(0).astype(bool).to_numpy()
    tp = int((flag & (y == 1)).sum())
    fp = int((flag & (y == 0)).sum())
    npos = int((y == 1).sum())
    rec = tp / npos if npos else None
    prec = tp / (tp + fp) if (tp + fp) else None
    return {"flag_n": int(flag.sum()), "TP": tp, "FP": fp, "recall": rec, "precision": prec}


def _score_metrics(y, score, ks=(0.20, 0.30)):
    """위험 점수 → PR-AUC + recall@top-k."""
    from sklearn.metrics import average_precision_score
    out = {}
    if len(set(y)) > 1:
        out["PR_AUC"] = round(float(average_precision_score(y, score)), 4)
    order = np.argsort(-score)
    npos = int((y == 1).sum())
    for k in ks:
        m = max(1, int(len(y) * k))
        topk = set(order[:m].tolist())
        caught = sum(1 for i in topk if y[i] == 1)
        out[f"recall@{int(k*100)}%"] = round(caught / npos, 3) if npos else None
        out[f"precision@{int(k*100)}%"] = round(caught / m, 3)
    return out


def _models():
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    return {
        "Logistic_L2": LogisticRegression(C=0.3, class_weight="balanced", max_iter=2000),
        "GBM_shallow": GradientBoostingClassifier(
            n_estimators=120, max_depth=2, learning_rate=0.05, subsample=0.8,
            random_state=RANDOM_STATE),
    }


def _pipe(est, numeric, categorical):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), numeric),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), categorical),
    ])
    return Pipeline([("pre", pre), ("m", est)])


def run(df, specs, spec_doc=None):
    d = _prep(df, specs, spec_doc)
    y_all = d["_불량"].to_numpy()
    numeric = [c for c in CORE_NUMERIC if c in d.columns] + ["소지비중_평균", "건조로_피크_평균"] \
        + list(GATE_FIELDS) + ["_겨울", "_바인더_이액"]
    numeric = [c for c in numeric if c in d.columns]
    categorical = [c for c in ["바인더유형"] if c in d.columns]
    d[categorical] = d[categorical].fillna("(미상)")

    # 시간 정렬
    d = d.sort_values("_생산시각", na_position="first").reset_index(drop=True)
    y = d["_불량"].to_numpy()
    n = len(d)
    cut = int(n * 0.8)
    tr, te = d.index[:cut], d.index[cut:]

    result = {"n": int(n), "불량": int(y.sum()), "불량률": round(float(y.mean()), 4),
              "홀드아웃": {"n_test": int(len(te)), "불량_test": int(y[te].sum())}}

    # --- 관문 규칙 baseline ---
    rules = {
        "R1 소지비중 관문이탈": d["소지비중_규격이탈"],
        "R2 입도2.80mm 관문이탈": d["입도_2.80mm_규격이탈"],
        "R3 (R1 or R2 or 입도1.00mm)": ((d["소지비중_규격이탈"].fillna(0) > 0)
                                        | (d["입도_2.80mm_규격이탈"].fillna(0) > 0)
                                        | (d["입도_1.00mm_규격이탈"].fillna(0) > 0)).astype(float),
        "R4 (R3 or 겨울&이액형)": (((d["소지비중_규격이탈"].fillna(0) > 0)
                                    | (d["입도_2.80mm_규격이탈"].fillna(0) > 0)
                                    | (d["입도_1.00mm_규격이탈"].fillna(0) > 0)
                                    | ((d["_겨울"] > 0) & (d["_바인더_이액"] > 0)))).astype(float),
    }
    result["규칙_전체"] = {name: _rule_eval(y, r) for name, r in rules.items()}
    result["규칙_홀드아웃"] = {name: _rule_eval(y[te], r.iloc[te]) for name, r in rules.items()}

    # --- ML: 시간순 홀드아웃 + 확장창 (Logistic·GBM 비교, 채택 = Logistic) ---
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    result["ML_비교"] = {}
    for name in _models():
        p = _pipe(dict(_models())[name], numeric, categorical)
        p.fit(d.loc[tr, numeric + categorical], y[tr])
        ho = _score_metrics(y[te], p.predict_proba(d.loc[te, numeric + categorical])[:, 1])
        cuts = [int(n * 0.60), int(n * 0.733), int(n * 0.867), n]
        exp = []
        for i in range(3):
            a, b = cuts[i], cuts[i + 1]
            if b - a < 8 or a < 40 or y[:a].sum() < 3:
                continue
            q = _pipe(dict(_models())[name], numeric, categorical)
            q.fit(d.loc[d.index[:a], numeric + categorical], y[:a])
            m = _score_metrics(y[a:b], q.predict_proba(d.loc[d.index[a:b], numeric + categorical])[:, 1],
                               ks=(0.30,))
            exp.append(m.get("recall@30%"))
        result["ML_비교"][name] = {"홀드아웃": ho,
                                   "확장창_recall@30%": [round(x, 3) for x in exp if x is not None]}

    CHOSEN = "Logistic_L2"
    skf = StratifiedKFold(5, shuffle=True, random_state=RANDOM_STATE)
    oof = cross_val_predict(_pipe(dict(_models())[CHOSEN], numeric, categorical),
                            d[numeric + categorical], y, cv=skf, method="predict_proba")[:, 1]
    p_full = _pipe(dict(_models())[CHOSEN], numeric, categorical).fit(d[numeric + categorical], y)
    risk_full = p_full.predict_proba(d[numeric + categorical])[:, 1]

    result["채택_모델"] = CHOSEN
    result["홀드아웃"].update({k: v for k, v in result["ML_비교"][CHOSEN]["홀드아웃"].items()})
    result["확장창_recall@30%"] = result["ML_비교"][CHOSEN]["확장창_recall@30%"]
    result["CV_OOF"] = _score_metrics(y, oof)
    result["규칙_채택"] = "R1 소지비중 관문 이탈"

    # 관찰 목록: 전 로트를 위험 점수(OOF) 순으로. 상위 60개.
    d = d.assign(위험점수=risk_full, 위험점수_OOF=oof)
    d["_관문이탈"] = ((d["소지비중_규격이탈"].fillna(0) > 0)
                    | (d["입도_2.80mm_규격이탈"].fillna(0) > 0)
                    | (d["입도_1.00mm_규격이탈"].fillna(0) > 0))
    wl = d.sort_values("위험점수_OOF", ascending=False).head(60)
    result["관찰목록"] = [
        {"로트번호": str(r["로트번호"]), "shape": str(r["표준shape"]), "배합": str(r["배합"]),
         "바인더유형": str(r["바인더유형"]),
         "위험점수": round(float(r["위험점수_OOF"]), 3),
         "관문이탈": bool(r["_관문이탈"]),
         "실제_최종불량": int(r["_불량"])}
        for _, r in wl.iterrows()
    ]
    result["관찰목록_설명"] = (
        f"위험 점수(교차검증 OOF) 상위 60. 홀드아웃에서 상위 30% 추적 시 최근 불량의 "
        f"{result['홀드아웃'].get('recall@30%')}, 나머지는 놓침. 규칙(소지비중 관문 이탈) 단독 recall "
        f"{result['규칙_홀드아웃']['R1 소지비중 관문이탈']['recall']:.2f}. **안전망 아님 — 검사 우선순위 참고용.**")
    result["feature"] = numeric + categorical
    return result


def main():
    ap = argparse.ArgumentParser(description="최종 불량 조기 경보")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--dataset-json", required=True)
    ap.add_argument("--specs-json", default="analysis_pipeline/quality_specs.json")
    ap.add_argument("--output-json", required=True)
    args = ap.parse_args()

    raw = json.loads(Path(args.dataset_json).read_text(encoding="utf-8"))
    df = pd.DataFrame(raw["dataset"], columns=raw["dataset_headers"])
    # 모델 범위는 config.model_products 로 고정한다(2026-11-25 — 분석 대상 확대와 분리).
    from analysis_pipeline.core import config as core_config
    allowed = core_products.model_products(core_config.load_config(args.config))
    if "제품" in df.columns and allowed:
        df = df[df["제품"].isin(allowed)].reset_index(drop=True)
    spec_doc = json.loads(Path(args.specs_json).read_text(encoding="utf-8"))
    specs = spec_doc["specs"]

    out = {"model_version": date.today().isoformat(),
           "generated_at": datetime.now().isoformat(timespec="seconds"),
           "random_state": RANDOM_STATE,
           "note": ("최종 불량 조기 경보(분류). 정확한 예측이 아니라 위험 로트 순위. "
                    "회귀 예측이 현재 데이터로 안 되므로(train_models B-2) 도입. "
                    "성능 약함 — 검사 우선순위 참고용, 안전망 아님."),
           **run(df, specs, spec_doc)}
    Path(args.output_json).write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False),
                                      encoding="utf-8")
    print(json.dumps({"n": out["n"], "불량": out["불량"], "채택": out["채택_모델"],
                      "홀드아웃": out["홀드아웃"], "확장창_recall@30%": out["확장창_recall@30%"],
                      "규칙_홀드아웃_recall": out["규칙_홀드아웃"]["R1 소지비중 관문이탈"]["recall"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
