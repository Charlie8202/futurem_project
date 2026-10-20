"""ML 발전의 병목 진단 — 검사 단위가 정말 핵심 제약인가.

사용자 가설: 원료·혼련·성형 데이터는 충분하고, 제품검사 단위가 핵심이다.

검증 방법 — 의견 대신 분산 분해로 답한다.
 1) 품질 변동이 로트 '간' 에 있나 로트 '안' 에 있나.
    로트 안에 있으면 로트 평균으로 집계하는 현 방식이 신호를 버리고 있다는
    뜻이고, 검사를 세분해도 그 신호를 살릴 단위가 없으면 소용이 없다.
 2) 현재 모델의 표본 수를 무엇이 제약하나 — 검사 커버리지인가 연결 실패인가.
 3) 검사를 세분하면 표본이 실제로 늘어나는가.

소지비중(G3)은 로트당 채취가 여러 번이라 로트 내 분산을 실측할 수 있다.
이것이 '검사를 세분하면 얻을 것이 있는가' 에 대한 직접 증거다.

읽기 전용.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as stats
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tmp_sampling_density as sd  # noqa: E402
from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT = re.compile(r"^\d{6}P\d{4}$")


def txt(v):
    return "" if v is None else str(v).strip()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def q(vals, p):
    v = sorted(vals)
    if not v:
        return None
    i = min(len(v) - 1, max(0, int(round(p / 100 * (len(v) - 1)))))
    return v[i]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--run", default=None)
    args = ap.parse_args()
    cfg = core_config.load_config(args.config)
    run = args.run or Path("outputs/current.txt").read_text(encoding="utf-8").strip()

    # ── 1. 소지비중 로트 내 vs 로트 간 분산 ────────────────────────────
    print("=" * 92)
    print("=== 1. 품질 변동은 로트 '간' 에 있나 로트 '안' 에 있나 (소지비중 실측)")
    print("=" * 92)
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                      log=lambda m: None)
    per_lot = defaultdict(list)
    for t in tables:
        c_mat, c_lot = t.index("material"), t.index("lot")
        c_gd = t.index("green_density")
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            gd = num(row[c_gd])
            if product and gd and gd > 0:
                per_lot[(lot, product, shape)].append(gd)

    for product in ("M-25FR", "MY-H53"):
        groups = {k: v for k, v in per_lot.items() if k[1] == product and len(v) >= 4}
        if not groups:
            continue
        all_v = [x for v in groups.values() for x in v]
        grand = stats.mean(all_v)
        # 로트 내 분산(풀드) vs 로트 간 분산(로트 평균의 분산)
        within = []
        for v in groups.values():
            m = stats.mean(v)
            within.extend((x - m) ** 2 for x in v)
        means = [stats.mean(v) for v in groups.values()]
        var_within = sum(within) / max(len(all_v) - len(groups), 1)
        var_between = stats.variance(means) if len(means) > 1 else 0.0
        total = var_within + var_between
        print(f"\n  [{product}] 로트 {len(groups):,}개 · 측정 {len(all_v):,}건 "
              f"(로트당 4건 이상만)")
        print(f"    전체 평균 {grand:.4f}")
        print(f"    로트 내 분산 {var_within:.6f}  →  {var_within / total * 100:5.1f} %")
        print(f"    로트 간 분산 {var_between:.6f}  →  {var_between / total * 100:5.1f} %")
        rng = [max(v) - min(v) for v in groups.values()]
        print(f"    로트 내 (최대−최소) 중앙 {q(rng, 50):.4f} · P90 {q(rng, 90):.4f}")
        # 규격폭 대비
        specs = json.loads(Path("analysis_pipeline/quality_specs.json")
                           .read_text(encoding="utf-8"))
        sp = core_products.resolve_specs(specs, product).get("소지비중_평균") or {}
        if sp.get("min") is not None and sp.get("max") is not None:
            width = sp["max"] - sp["min"]
            print(f"    규격폭 {width:.3f} · 로트 내 변동폭이 규격폭의 "
                  f"{q(rng, 50) / width * 100:.0f}% (중앙) / {q(rng, 90) / width * 100:.0f}% (P90)")

    # ── 2. 로트 내 변동이 규격 판정을 가르는가 ─────────────────────────
    print("\n" + "=" * 92)
    print("=== 2. 로트 내 변동 때문에 판정이 갈리는 로트가 얼마나 되나")
    print("=" * 92)
    specs = json.loads(Path("analysis_pipeline/quality_specs.json").read_text(encoding="utf-8"))
    for product in ("M-25FR", "MY-H53"):
        sp = core_products.resolve_specs(specs, product).get("소지비중_평균") or {}
        lo, hi = sp.get("min"), sp.get("max")
        if lo is None or hi is None:
            continue
        groups = {k: v for k, v in per_lot.items() if k[1] == product and len(v) >= 2}
        all_in = all_out = mixed = 0
        for v in groups.values():
            oks = [lo <= x <= hi for x in v]
            if all(oks):
                all_in += 1
            elif not any(oks):
                all_out += 1
            else:
                mixed += 1
        n = len(groups)
        print(f"\n  [{product}] 로트 {n:,}개 (규격 {lo}~{hi})")
        print(f"    전부 적합      {all_in:>5,} ({all_in / n * 100:5.1f}%)")
        print(f"    전부 이탈      {all_out:>5,} ({all_out / n * 100:5.1f}%)")
        print(f"    ★ 섞여 있음    {mixed:>5,} ({mixed / n * 100:5.1f}%)"
              f"  ← 한 로트 안에서 적합·이탈이 공존")

    # ── 3. 현재 모델 표본을 무엇이 제약하나 ────────────────────────────
    print("\n" + "=" * 92)
    print("=== 3. 모델 표본 수의 제약 요인")
    print("=" * 92)
    d = json.loads((Path(run) / "dataset" / "analysis_dataset.json").read_text(encoding="utf-8"))
    h = {n: i for i, n in enumerate(d["dataset_headers"])}
    rows = [r for r in d["dataset"] if r[h["통계제외"]] != "Y"]
    print(f"  Dataset 행(로트+제품+shape) {len(rows):,}")
    for label, cols in (
            ("G4 최종물성 있음", ["부피비중_평균", "기공률_평균", "압축강도_평균"]),
            ("  + 혼련(G1) 연결", None),
            ("  + 혼련입도 있음", ["혼련입도_1.00mm이상_평균"]),
            ("  + 원료(CFMG) 있음", ["원료_부피비중_가중"]),
            ("  + 건조로 있음", ["건조로_전체_평균"]),
            ("제품화학 있음", ["제품_MgO_평균"]),
            ("열간곡강도 있음", ["열간곡강도_평균"])):
        if cols is None:
            c = sum(1 for r in rows
                    if r[h["G1연결"]] == "Y"
                    and all(r[h[x]] is not None for x in
                            ["부피비중_평균", "기공률_평균", "압축강도_평균"]))
        else:
            c = sum(1 for r in rows if all(r[h[x]] is not None for x in cols))
        print(f"  {label:<22} {c:>6,}  ({c / len(rows) * 100:5.1f}%)")

    # 모델이 실제로 쓴 n
    mr = json.loads((Path(run) / "models" / "model_results.json").read_text(encoding="utf-8"))
    print("\n  [학습에 쓰인 표본]")
    for k, v in mr["targets"].items():
        print(f"    {k:<16} n={v['n_train']:>5,}  확장창 홀드아웃 R² "
              f"{v['holdout']['holdout_expanding_R2']:+.3f}  "
              f"일반화 {'O' if v['generalizes'] else 'X'}")

    # ── 4. 검사를 세분하면 표본이 늘어나는가 ───────────────────────────
    print("\n" + "=" * 92)
    print("=== 4. 검사 단위를 세분하면 표본이 얼마나 늘어나나")
    print("=" * 92)
    uw = sd.load_unit_weight(cfg)
    smap = sd.load_shape_map(cfg)
    forming, _ = sd.load_forming(cfg, uw, smap)
    g4 = sd.load_inspections(cfg, "group4", "sample_date")
    linked = [k for k in g4 if k in forming and forming[k]["개수"]]
    print(f"  현재: G4 검사가 있는 (로트,제품,shape) {len(g4):,} → 모델 표본 약 557~565")
    print(f"        성형 물량과 연결되는 그룹 {len(linked):,}")
    tot_n = sum(forming[k]["개수"] for k in linked)
    tot_w = sum(forming[k]["중량"] for k in linked)
    print(f"        그 물량 {tot_n:,}개 / {tot_w / 1000:,.0f}톤")
    print("\n  [가정] 검사를 'N개당 1건' 으로 바꾸면 생기는 표본 수")
    print(f"    {'기준':<14}{'검사건수':>10}{'현재대비':>10}{'비고'}")
    cur = sum(len(g4[k]) for k in linked)
    for step in (2000, 1000, 500, 250, 125):
        cnt = sum(max(2, forming[k]["개수"] // step * 2) for k in linked)
        print(f"    {step:>5,}개당 2건{cnt:>10,}{cnt / cur:>9.1f}배"
              f"   {'현재 중앙(136개/건)과 비슷' if step == 125 else ''}")
    print(f"    현재          {cur:>10,}      1.0배")

    # ── 5. 로트 내 세분이 가능한 키가 있는가 ───────────────────────────
    print("\n" + "=" * 92)
    print("=== 5. 로트를 더 쪼갤 키가 데이터에 있는가 (세분의 전제)")
    print("=" * 92)
    # G4 대차번호 · G3 채취시각 단위
    schema4 = core_config.load_schema("group4")
    cart_per_lot = defaultdict(set)
    for t in core_sources.load_source(core_config.source_files(cfg, "group4"), schema4,
                                      log=lambda m: None):
        c_lot, c_cart = t.index("lot"), t.index("cart_no")
        c_mat = t.index("material")
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            cart = txt(row[c_cart])
            if cart:
                cart_per_lot[(lot, product, shape)].add(cart)
    cc = Counter(len(v) for v in cart_per_lot.values())
    print(f"  G4 대차번호: 그룹 {len(cart_per_lot):,} · 그룹당 대차 수 "
          f"{dict(sorted(cc.items())[:6])}")
    multi_cart = sum(1 for v in cart_per_lot.values() if len(v) > 1)
    print(f"    대차가 2개 이상인 그룹 {multi_cart:,} "
          f"({multi_cart / max(len(cart_per_lot), 1) * 100:.1f}%)")
    g3_times = defaultdict(set)
    for k, v in per_lot.items():
        pass
    tables3 = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                       log=lambda m: None)
    for t in tables3:
        c_mat, c_lot, c_s = t.index("material"), t.index("lot"), t.index("sample_time")
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            tm = core_sources.to_datetime(row[c_s])
            if product and tm:
                g3_times[(lot, product, shape)].add(tm)
    tc = [len(v) for v in g3_times.values()]
    print(f"\n  G3 채취시각: 그룹 {len(g3_times):,} · 그룹당 시각 수 "
          f"중앙 {q(tc, 50):.0f} · P90 {q(tc, 90):.0f} · 최대 {max(tc)}")
    print(f"    시각이 2개 이상인 그룹 {sum(1 for x in tc if x > 1):,} "
          f"({sum(1 for x in tc if x > 1) / len(tc) * 100:.1f}%)")
    print("\n  성형(G2)은 타마다 시각이 있어 어떤 단위로도 쪼갤 수 있다.")
    print("  혼련(G1)은 배치마다 배출시각이 있다.")


if __name__ == "__main__":
    main()
