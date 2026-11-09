"""성형 타 단위 충진 산출물 (별도 산출물, Dataset 미포함).

충진깊이·성형치수는 성형 모니터링(Group 2)이 성형 1타마다 기록하는 측정값이다.
지금까지는 로트 평균(Dataset)과 혼련물 대기시간 산출물(대기시간을 추정할 수 있었던
타만, 전체의 67%)에만 들어 있었다. 이 산출물은 대기시간 추정과 무관하게 성형 원본의
모든 유효 타를 담는다(2026-11-09 사용자 지시).

규칙
- 제외: 비가동 0행(18개 공정값 전부 0) · 조정품(재료번호 공백 = 로트 전환 치수 조정 후 폐기품).
  Group 2 집계(lot_feature_pipeline)와 같은 판정이다. 건수는 scope 에 남긴다.
- 표준shape: Group 2 집계가 만든 대응표(G2 원본코드 → 표준shape)를 그대로 쓴다. 새 규칙을 세우지 않는다.
- 1타 = 성형 원본 1행. MY-H53 처럼 1타에 2개가 찍혀도 행을 합치지 않는다(측정값이 행마다 있다).
- 로트전환후_순번: 같은 성형기에서 직전 유효 타와 로트가 다르면 1 부터 다시 센다.
  로트 전환 직후 몇 타는 조정품을 빼도 충진깊이가 안정값에서 2.8~3.0% 벗어난다(21번째 이후 1.4%).
  빼지 않고 이 열로 걸러 볼 수 있게 한다(사용자 승인).
- 충진비율 = 충진깊이 / 성형치수. 성형치수가 0 이하면 비운다(메우지 않는다).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline import lot_feature_pipeline as lfp  # noqa: E402

HEADERS = ["로트번호", "제품", "표준shape", "설비코드", "설비명", "성형시각", "성형순번",
           "충진깊이", "성형치수", "충진비율", "고압측정", "로트전환후_순번", "원본파일", "엑셀행"]
# 원본파일은 파일 목록(files)의 번호로 저장한다 — 49만 행에 같은 파일명이 반복돼 산출물이 92MB 가 됐다.


def build(cfg, group2_json: Path):
    g2, _headers = lfp.load_group2(cfg)
    n_all = len(g2)
    g2j = json.loads(Path(group2_json).read_text(encoding="utf-8"))
    mh = {h: i for i, h in enumerate(g2j["map_headers"])}
    shape_of = {r[mh["G2_원본코드"]]: r[mh["표준shape"]] for r in g2j["mapping"]}
    product_of = {r[mh["G2_원본코드"]]: r[mh["표준제품명"]] for r in g2j["mapping"]}

    skipped = Counter()
    lot_ok = g2["_lot"].str.fullmatch(lfp.LOT_PATTERN.pattern)
    skipped["로트형식"] = int((~lot_ok).sum())
    skipped["시각없음"] = int((lot_ok & g2["_time"].isna()).sum())
    skipped["전체0행"] = int((lot_ok & g2["_time"].notna() & g2["_all_zero"]).sum())
    skipped["조정품"] = int((lot_ok & g2["_time"].notna() & ~g2["_all_zero"] & g2["_adjust"]).sum())
    keep = lot_ok & g2["_time"].notna() & ~g2["_all_zero"] & ~g2["_adjust"]
    v = g2.loc[keep].copy()

    depth = pd.to_numeric(v["충진깊이"], errors="coerce")
    dim = pd.to_numeric(v["성형치수"], errors="coerce")
    press = pd.to_numeric(v["고압출력압__측정값"], errors="coerce")
    out = pd.DataFrame({
        "로트번호": v["_lot"], "제품": v["_code"].map(product_of).fillna(""),
        "표준shape": v["_code"].map(shape_of).fillna(""),
        "설비코드": v["_equipment"].astype(str), "설비명": v["_equipment_name"].astype(str),
        "성형시각": v["_time"], "성형순번": v["_seq"],
        "충진깊이": depth, "성형치수": dim,
        "충진비율": (depth / dim.where(dim > 0)),
        "고압측정": press, "원본파일": v["_file"], "엑셀행": v["_excel_row"],
    })
    out = out.sort_values(["설비코드", "성형시각", "성형순번", "엑셀행"], kind="mergesort").reset_index(drop=True)
    changed = out["로트번호"] != out.groupby("설비코드")["로트번호"].shift()
    seg = changed.groupby(out["설비코드"]).cumsum()
    out["로트전환후_순번"] = out.groupby([out["설비코드"], seg]).cumcount() + 1
    out = out[HEADERS]

    scope = {
        "성형원본_행": n_all, "산출_타": int(len(out)),
        "제외": dict(skipped),
        "충진비율_있음": int(out["충진비율"].notna().sum()),
        "표준shape_없음": int((out["표준shape"] == "").sum()),
        "제품별": out["제품"].value_counts().to_dict(),
        "로트수": int(out["로트번호"].nunique()), "성형기수": int(out["설비코드"].nunique()),
        "로트전환_수": int(changed.sum()),
        # 충진깊이 0 인데 성형치수는 정상 — 센서 누락 의심. 계측실패로 볼지 사용자 결정 전이라 값은 그대로 둔다.
        "충진깊이0_치수정상": int(((out["충진깊이"] <= 0) & (out["성형치수"] > 0)).sum()),
        "성형치수0이하_충진비율비움": int((out["성형치수"] <= 0).sum()),
    }
    return out, scope


def to_json(out: pd.DataFrame, scope: dict) -> dict:
    t = out.copy()
    t["성형시각"] = t["성형시각"].dt.strftime("%Y-%m-%d %H:%M:%S")
    files = sorted(t["원본파일"].astype(str).unique())
    t["원본파일"] = t["원본파일"].astype(str).map({f: i for i, f in enumerate(files)})
    t["설비명"] = t["설비명"].astype(str)
    names = sorted(t["설비명"].unique())
    t["설비명"] = t["설비명"].map({n: i for i, n in enumerate(names)})
    rows = []
    for r in t.itertuples(index=False):
        rows.append([None if (isinstance(x, float) and np.isnan(x)) else
                     (round(x, 6) if isinstance(x, float) else (int(x) if isinstance(x, (np.integer,)) else x))
                     for x in r])
    return {
        "shot_headers": HEADERS, "shots": rows, "scope": scope,
        "files": files, "equipment_names": names,   # 원본파일·설비명 열은 이 목록의 번호
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 단위", "성형 원본 1행 = 1타. 행을 합치지 않는다(MY-H53 1타 2개도 측정값이 행마다 있다)"],
            ["제외", "비가동 0행(18개 공정값 전부 0)·조정품(재료번호 공백) — Group 2 집계와 같은 판정. 건수는 scope.제외"],
            ["표준shape", "Group 2 집계의 대응표(G2 원본코드 → 표준shape) 그대로"],
            ["충진비율", "충진깊이 / 성형치수. 성형치수 0 이하는 비움"],
            ["로트전환후_순번", "같은 성형기에서 직전 유효 타와 로트가 다르면 1부터. 전환 직후 몇 타는 충진깊이가 덜 안정(빼지 않음)"],
            ["Dataset 미포함", "타 단위 별도 산출물. 혼련 배치와 1:1 로 짝짓지 않는다(대기시간 산출물과 다름)"],
        ],
    }


def main():
    ap = argparse.ArgumentParser(description="성형 타 단위 충진 산출")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--group2-json", required=True)
    ap.add_argument("--output-json", required=True)
    args = ap.parse_args()
    cfg = core_config.load_config(args.config)
    out, scope = build(cfg, Path(args.group2_json))
    data = to_json(out, scope)
    p = Path(args.output_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in scope.items()}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
