"""검사 샘플링 밀도 분석 — 검사 1건이 제품 몇 개·몇 kg 을 대표하는가.

배경: 성형은 타마다, 혼련은 배치마다 기록이 남는데 검사(G3 소지비중 · G4 물성·
화학)는 표본을 뽑아 기록한다. 검사 1건이 대표하는 물량을 알아야
 (1) 로트 단위 집계가 서로 다른 밀도의 데이터를 섞고 있는지 판단할 수 있고
 (2) 검사 빈도·샘플링 단위 개선을 검토할 수 있다.

물량은 개수와 중량을 함께 센다 — 벽돌 1매마다 단중이 달라 개수만으로는
물량을 비교할 수 없다(2026-10-20 사용자 확인).

세는 방법
- 성형 생산량: G2 성형 모니터링의 타 수 × 제품수(MY-H53 1타 2개) = 개수.
  중량은 G3 단중(shape 별 중앙값)을 곱해 환산한다.
  비가동 0행과 조정품(재료번호 공백)은 제외한다 — 실제 생산물이 아니다.
- 검사 건수: G3·G4 원본 행 수(차수·상하 구분을 그대로 센다).
- 대표 물량 = 성형 생산량 / 검사 건수. 로트+제품+shape 단위로 낸다.

읽기 전용. 산출물은 stdout 요약뿐이다.
"""
from __future__ import annotations

import argparse
import re
import statistics as stats
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT = re.compile(r"^\d{6}P\d{4}$")


def txt(v) -> str:
    return "" if v is None else str(v).strip()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_unit_weight(cfg):
    """G3 → {(제품, shape): 단중 중앙값}. 개수 → 중량 환산에 쓴다."""
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                      log=lambda m: None)
    buckets = defaultdict(list)
    for t in tables:
        c_mat, c_uw = t.index("material"), t.index("unit_weight")
        for _er, row in t.iter_rows():
            product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            w = num(row[c_uw])
            if product and shape and w and w > 0:
                buckets[(product, shape)].append(w)
    return {k: stats.median(v) for k, v in buckets.items()}


def load_shape_map(cfg):
    """G2 원본코드 → 표준shape. 본체 매핑(G3·G4 공통로트 근거)을 재사용한다.

    G2 는 알파벳 접미(11713A), G3·G4 는 숫자 접미(11713-10) 를 쓴다. 구분자만
    치환하면 단중을 못 찾아 M-25FR 의 9% 가 중량 환산에서 빠진다.
    """
    from analysis_pipeline import lot_feature_pipeline as lf
    g2 = lf.load_group2(cfg)[0]
    g3 = lf.load_inspections(cfg, "group3", "sample_time")
    g4 = lf.load_inspections(cfg, "group4", "sample_date")
    _rows, mapping, _unclear = lf.build_mapping(cfg, g2, g3, g4)
    return {code: info["shape"] for code, info in mapping.items() if info["shape"]}


def load_forming(cfg, unit_weight, shape_map=None):
    """G2 → {(로트, 제품, shape): {개수, 중량kg, 타수}}.

    타 단위로 합친다(같은 로트·설비·시각은 1타). 조정품·0행은 제외한다.
    """
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema,
                                      log=lambda m: None)
    merged = {}
    skipped = Counter()
    for t in tables:
        c_lot, c_eq, c_code = t.index("lot"), t.index("equipment"), t.index("code")
        c_time, c_pallet = t.index("time"), t.index("pallet")
        c_depth = t.header_index("충진깊이")
        c_dim = t.header_index("성형치수")
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            depth, dim = num(row[c_depth]), num(row[c_dim])
            when = core_sources.to_datetime(row[c_time])
            if when is None or depth is None or dim is None:
                skipped["값없음"] += 1
                continue
            if depth <= 0 or dim <= 0:
                skipped["비가동0행"] += 1
                continue
            if not txt(row[c_pallet]):
                skipped["조정품"] += 1
                continue
            code = txt(row[c_code])
            product, raw_shape, _e = core_products.split_recipe(cfg, code)
            # 매핑 테이블 우선, 없으면 구분자 치환으로 보조
            shape = (shape_map or {}).get(code) or raw_shape.replace("/", "-")
            key = (lot, txt(row[c_eq]), when)
            cell = merged.get(key)
            if cell is None:
                merged[key] = {"lot": lot, "product": product, "shape": shape, "n": 1}
            else:
                cell["n"] += 1            # 1타 2개
    out = defaultdict(lambda: {"개수": 0, "중량": 0.0, "타수": 0})
    for cell in merged.values():
        k = (cell["lot"], cell["product"], cell["shape"])
        w = unit_weight.get((cell["product"], cell["shape"]))
        e = out[k]
        e["개수"] += cell["n"]
        e["타수"] += 1
        if w:
            e["중량"] += w * cell["n"]
    return out, dict(skipped)


def load_inspections(cfg, schema_name, sample_role):
    """G3·G4 → {(로트, 제품, shape): [채취시각, ...]}."""
    schema = core_config.load_schema(schema_name)
    tables = core_sources.load_source(core_config.source_files(cfg, schema_name), schema,
                                      log=lambda m: None)
    out = defaultdict(list)
    for t in tables:
        c_mat, c_lot = t.index("material"), t.index("lot")
        c_s = t.index(sample_role)
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            if not product:
                continue
            out[(lot, product, shape)].append(core_sources.to_datetime(row[c_s]))
    return out


def q(vals, p):
    v = sorted(vals)
    if not v:
        return None
    i = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return v[i]


def describe(label, vals, unit=""):
    if not vals:
        print(f"  {label}: 데이터 없음")
        return
    print(f"  {label:<22} n={len(vals):>5,}  "
          f"중앙 {q(vals, 50):>9,.0f}{unit}  평균 {sum(vals) / len(vals):>9,.0f}{unit}  "
          f"P10 {q(vals, 10):>8,.0f}  P90 {q(vals, 90):>9,.0f}  "
          f"최소 {min(vals):>7,.0f}  최대 {max(vals):>9,.0f}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    unit_weight = load_unit_weight(cfg)
    shape_map = load_shape_map(cfg)
    forming, skipped = load_forming(cfg, unit_weight, shape_map)
    g3 = load_inspections(cfg, "group3", "sample_time")
    g4 = load_inspections(cfg, "group4", "sample_date")

    print("=" * 94)
    print("=== 집계 범위")
    print("=" * 94)
    tot_n = sum(e["개수"] for e in forming.values())
    tot_w = sum(e["중량"] for e in forming.values())
    print(f"  성형 (로트,제품,shape) 그룹 {len(forming):,} · 생산 {tot_n:,}개 · "
          f"{tot_w / 1000:,.1f}톤")
    print(f"  성형 제외행: {skipped}")
    print(f"  G3 그룹 {len(g3):,} · 검사 {sum(len(v) for v in g3.values()):,}건")
    print(f"  G4 그룹 {len(g4):,} · 검사 {sum(len(v) for v in g4.values()):,}건")
    print(f"  단중 기준(shape별 중앙값) {len(unit_weight):,}개")

    for name, insp in (("G3 성형 검사 (소지비중)", g3), ("G4 후공정 검사 (물성·화학)", g4)):
        print("\n" + "=" * 94)
        print(f"=== {name} — 검사 1건이 대표하는 물량")
        print("=" * 94)
        per_n, per_w, cnt, lot_n, lot_w = [], [], [], [], []
        matched = 0
        by_product = defaultdict(lambda: {"개수": [], "중량": [], "건수": []})
        for key, times in insp.items():
            f = forming.get(key)
            if not f or not f["개수"]:
                continue
            matched += 1
            k = len(times)
            cnt.append(k)
            lot_n.append(f["개수"])
            lot_w.append(f["중량"])
            per_n.append(f["개수"] / k)
            per_w.append(f["중량"] / k)
            bp = by_product[key[1]]
            bp["개수"].append(f["개수"] / k)
            bp["중량"].append(f["중량"] / k)
            bp["건수"].append(k)
        print(f"  성형 기록과 연결된 그룹 {matched:,} / {len(insp):,}")
        print()
        describe("그룹당 검사 건수", cnt, "건")
        describe("그룹당 생산 개수", lot_n, "개")
        describe("그룹당 생산 중량", [w for w in lot_w if w], "kg")
        print()
        print("  ★ 검사 1건당 대표 물량")
        describe("  개수", per_n, "개")
        describe("  중량", [w for w in per_w if w], "kg")

        print("\n  [제품별]")
        for p in sorted(by_product):
            b = by_product[p]
            w = [x for x in b["중량"] if x]
            print(f"    {p:<9} 그룹 {len(b['개수']):>4,} · 검사 중앙 {q(b['건수'], 50):>3.0f}건 · "
                  f"1건당 중앙 {q(b['개수'], 50):>6,.0f}개"
                  + (f" / {q(w, 50):>7,.0f}kg" if w else ""))

        # 검사 간격 — 채취시각 사이에 몇 개가 생산됐나 (연속 검사 간 밀도)
        gaps = []
        for key, times in insp.items():
            ts = sorted(t for t in times if t)
            if len(ts) < 2:
                continue
            for a, b in zip(ts, ts[1:]):
                gaps.append((b - a).total_seconds() / 3600)
        if gaps:
            print()
            describe("  연속 검사 시간 간격", gaps, "h")

    # 두 검사의 밀도 차이 — 같은 그룹에서 비교
    print("\n" + "=" * 94)
    print("=== G3 vs G4 밀도 비교 (같은 (로트,제품,shape) 에서)")
    print("=" * 94)
    both = [k for k in g3 if k in g4 and k in forming and forming[k]["개수"]]
    print(f"  G3·G4·성형 모두 있는 그룹 {len(both):,}")
    if both:
        r3 = [forming[k]["개수"] / len(g3[k]) for k in both]
        r4 = [forming[k]["개수"] / len(g4[k]) for k in both]
        describe("G3 1건당 개수", r3, "개")
        describe("G4 1건당 개수", r4, "개")
        ratio = [len(g3[k]) / len(g4[k]) for k in both if g4[k]]
        describe("G3건수 / G4건수", ratio, "배")

    # 성형 타 1건당 — 성형 데이터와 검사 데이터의 밀도 격차
    print("\n" + "=" * 94)
    print("=== 공정별 데이터 밀도 — 1행이 대표하는 제품 개수")
    print("=" * 94)
    shots = [e["타수"] for e in forming.values() if e["타수"]]
    per_shot = [e["개수"] / e["타수"] for e in forming.values() if e["타수"]]
    describe("성형 1타당 개수", per_shot, "개")
    g3r = [forming[k]["개수"] / len(g3[k]) for k in g3 if k in forming and forming[k]["개수"]]
    g4r = [forming[k]["개수"] / len(g4[k]) for k in g4 if k in forming and forming[k]["개수"]]
    describe("G3 1건당 개수", g3r, "개")
    describe("G4 1건당 개수", g4r, "개")
    if per_shot and g3r:
        print(f"\n  밀도 격차: 성형 1행 = {q(per_shot, 50):.0f}개 vs "
              f"G3 1행 = {q(g3r, 50):,.0f}개 "
              f"({q(g3r, 50) / q(per_shot, 50):,.0f}배) vs "
              f"G4 1행 = {q(g4r, 50):,.0f}개 "
              f"({q(g4r, 50) / q(per_shot, 50):,.0f}배)")


if __name__ == "__main__":
    main()
