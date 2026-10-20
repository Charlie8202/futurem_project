"""검사 샘플링 규칙 검증 — 사용자 가설.

가설
 A) 소지비중(G3)은 로트가 변경될 때 또는 일정 시간 주기(예: 2시간)로 검사한다.
 B) 후공정(G4)은 물량과 무관하게 로트당 2건만 검사한다.

앞선 분석에서 연속 검사 간격 중앙값이 0h 로 나온 이유를 먼저 가른다 —
같은 채취시각에 여러 건을 기록하기 때문으로 보인다(상하 구분·차수).
그래서 '채취시각 단위' 로 묶은 뒤 그 사이 간격을 재야 주기가 드러난다.

읽기 전용.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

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


def show(label, vals, unit=""):
    if not vals:
        print(f"  {label}: 없음")
        return
    print(f"  {label:<26} n={len(vals):>6,}  P10 {q(vals, 10):>7.2f}  "
          f"P25 {q(vals, 25):>7.2f}  중앙 {q(vals, 50):>7.2f}{unit}  "
          f"P75 {q(vals, 75):>7.2f}  P90 {q(vals, 90):>8.2f}  최대 {max(vals):>9.1f}")


def load_g3(cfg):
    """G3 원본 → 행 목록. 채취시각·차수·상하구분·검사유형을 보존한다."""
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                      log=lambda m: None)
    rows = []
    for t in tables:
        idx = {r: t.index(r) for r in
               ("material", "lot", "sample_time", "round", "updown",
                "inspect_type", "molder", "green_density", "unit_weight")}
        for er, row in t.iter_rows():
            lot = txt(row[idx["lot"]])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[idx["material"]]))
            rows.append({
                "lot": lot, "product": product, "shape": shape,
                "t": core_sources.to_datetime(row[idx["sample_time"]]),
                "round": num(row[idx["round"]]),
                "updown": txt(row[idx["updown"]]),
                "type": txt(row[idx["inspect_type"]]),
                "molder": txt(row[idx["molder"]]),
                "gd": num(row[idx["green_density"]]),
                "uw": num(row[idx["unit_weight"]]),
                "row": er,
            })
    return rows


def load_g4(cfg):
    schema = core_config.load_schema("group4")
    tables = core_sources.load_source(core_config.source_files(cfg, "group4"), schema,
                                      log=lambda m: None)
    rows = []
    for t in tables:
        idx = {r: t.index(r) for r in
               ("material", "lot", "sample_date", "round", "cart_no",
                "inspect_type", "retest", "evaluation")}
        for er, row in t.iter_rows():
            lot = txt(row[idx["lot"]])
            if not LOT.fullmatch(lot):
                continue
            product, shape = core_products.split_material(cfg, txt(row[idx["material"]]))
            rows.append({
                "lot": lot, "product": product, "shape": shape,
                "t": core_sources.to_datetime(row[idx["sample_date"]]),
                "round": num(row[idx["round"]]),
                "cart": txt(row[idx["cart_no"]]),
                "type": txt(row[idx["inspect_type"]]),
                "retest": txt(row[idx["retest"]]),
                "eval": txt(row[idx["evaluation"]]),
                "row": er,
            })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    g3 = load_g3(cfg)
    g4 = load_g4(cfg)

    # ─────────────────────────────────────────────────────────────────
    print("=" * 96)
    print("=== 가설 A-1: 한 채취시각에 몇 건을 기록하는가 (간격 0h 의 원인)")
    print("=" * 96)
    per_time = defaultdict(list)
    for r in g3:
        if r["t"]:
            per_time[(r["lot"], r["product"], r["shape"], r["t"])].append(r)
    sizes = Counter(len(v) for v in per_time.values())
    print(f"  G3 행 {len(g3):,} · 고유 채취시각(로트+제품+shape+시각) {len(per_time):,}")
    print(f"  한 시각당 행 수 분포: {dict(sorted(sizes.items())[:10])}")
    ud = Counter(r["updown"] for r in g3)
    print(f"  상하 구분: {dict(ud.most_common(6))}")
    multi = [v for v in per_time.values() if len(v) > 1]
    if multi:
        ex = multi[0]
        print(f"  같은 시각 여러 건 예시 — {ex[0]['lot']} {ex[0]['t']}:")
        for r in ex[:4]:
            print(f"    차수 {r['round']} · 상하 {r['updown']!r} · 소지비중 {r['gd']}")

    # ─────────────────────────────────────────────────────────────────
    print("\n" + "=" * 96)
    print("=== 가설 A-2: 채취시각 '단위' 간격 — 시간 주기가 있는가")
    print("=" * 96)
    # 로트+제품+shape 안에서 고유 시각만 모아 간격을 잰다
    by_group = defaultdict(set)
    for r in g3:
        if r["t"]:
            by_group[(r["lot"], r["product"], r["shape"])].add(r["t"])
    gaps = []
    gaps_by_product = defaultdict(list)
    for k, ts in by_group.items():
        s = sorted(ts)
        for a, b in zip(s, s[1:]):
            h = (b - a).total_seconds() / 3600
            gaps.append(h)
            gaps_by_product[k[1]].append(h)
    show("G3 채취시각 간격(h)", gaps, "h")
    for p in sorted(gaps_by_product):
        show(f"  {p}", gaps_by_product[p], "h")

    print("\n  [간격 구간 분포]")
    bins = [(0, 0.5), (0.5, 1), (1, 1.5), (1.5, 2.5), (2.5, 3.5), (3.5, 4.5),
            (4.5, 6.5), (6.5, 12), (12, 24), (24, 1e9)]
    labels = ["<30분", "30-60분", "1-1.5h", "1.5-2.5h", "2.5-3.5h", "3.5-4.5h",
              "4.5-6.5h", "6.5-12h", "12-24h", ">24h"]
    n = len(gaps)
    for (lo, hi), lab in zip(bins, labels):
        c = sum(1 for g in gaps if lo <= g < hi)
        bar = "#" * max(0, int(c / max(n, 1) * 60))
        print(f"    {lab:<10} {c:>6,} ({c / n * 100:>5.1f}%) {bar}")

    # 2시간 주기 가설 검정 — 간격이 2h 부근에 몰리는가
    near2 = sum(1 for g in gaps if 1.5 <= g <= 2.5)
    print(f"\n  1.5~2.5h 구간: {near2:,} / {n:,} ({near2 / n * 100:.1f}%)")
    print(f"  중앙값 {q(gaps, 50):.2f}h · 최빈 구간 확인은 위 분포 참조")

    # ─────────────────────────────────────────────────────────────────
    print("\n" + "=" * 96)
    print("=== 가설 A-3: 로트 변경 시 검사하는가 (로트 첫 검사와 생산 시작의 관계)")
    print("=" * 96)
    # 로트별 최초 채취시각 vs 그 로트 성형 시작 — G2 에서 생산시작을 가져온다
    schema2 = core_config.load_schema("group2")
    first_form = {}
    for t in core_sources.load_source(core_config.source_files(cfg, "group2"), schema2,
                                      log=lambda m: None):
        c_lot, c_time = t.index("lot"), t.index("time")
        c_pallet = t.index("pallet")
        c_depth, c_dim = t.header_index("충진깊이"), t.header_index("성형치수")
        for _er, row in t.iter_rows():
            lot = txt(row[c_lot])
            if not LOT.fullmatch(lot) or not txt(row[c_pallet]):
                continue
            d, dm = num(row[c_depth]), num(row[c_dim])
            if not d or not dm or d <= 0 or dm <= 0:
                continue
            when = core_sources.to_datetime(row[c_time])
            if when and (lot not in first_form or when < first_form[lot]):
                first_form[lot] = when
    lags = []
    for k, ts in by_group.items():
        lot = k[0]
        if lot in first_form and ts:
            lags.append((min(ts) - first_form[lot]).total_seconds() / 3600)
    show("최초검사 − 성형시작(h)", lags, "h")
    if lags:
        within2 = sum(1 for x in lags if 0 <= x <= 2)
        before = sum(1 for x in lags if x < 0)
        print(f"  성형 시작 후 2h 이내 첫 검사: {within2:,} / {len(lags):,} "
              f"({within2 / len(lags) * 100:.1f}%)")
        print(f"  성형 시작 전에 검사(기록 불일치): {before:,} "
              f"({before / len(lags) * 100:.1f}%)")

    # 로트당 검사 '시각' 수 (건수 아님)
    print()
    tcount = [len(v) for v in by_group.values()]
    show("로트당 채취시각 수", tcount, "회")
    tc_by_p = defaultdict(list)
    for k, v in by_group.items():
        tc_by_p[k[1]].append(len(v))
    for p in sorted(tc_by_p):
        show(f"  {p}", tc_by_p[p], "회")

    # ─────────────────────────────────────────────────────────────────
    print("\n" + "=" * 96)
    print("=== 가설 B: 후공정(G4)은 로트당 2건 고정인가")
    print("=" * 96)
    g4_by = defaultdict(list)
    for r in g4:
        g4_by[(r["lot"], r["product"], r["shape"])].append(r)
    cnt = Counter(len(v) for v in g4_by.values())
    print(f"  G4 행 {len(g4):,} · 그룹 {len(g4_by):,}")
    print(f"  그룹당 검사 건수 분포: {dict(sorted(cnt.items()))}")
    exactly2 = cnt.get(2, 0)
    print(f"  정확히 2건: {exactly2:,} / {len(g4_by):,} "
          f"({exactly2 / len(g4_by) * 100:.1f}%)")
    # 2건 아닌 경우의 성격
    odd = {k: v for k, v in g4_by.items() if len(v) != 2}
    print(f"\n  2건이 아닌 그룹 {len(odd):,}개의 성격:")
    rt = Counter()
    for k, v in odd.items():
        rt[(len(v), any(x["retest"] for x in v))] += 1
    for (k, has_retest), c in sorted(rt.items()):
        print(f"    {k}건 · 재검사기록 {'있음' if has_retest else '없음'}: {c:,}개")
    print("\n  차수(round) 분포:", dict(Counter(r['round'] for r in g4).most_common(6)))
    print("  검사유형 분포:", dict(Counter(r['type'] for r in g4).most_common(6)))

    # 물량과 무관한지 — 로트 크기별 검사 건수
    print("\n  [물량 무관성] 로트 생산량 구간별 G4 검사 건수")
    import tmp_sampling_density as sd
    uw = sd.load_unit_weight(cfg)
    forming, _ = sd.load_forming(cfg, uw)
    buckets = [(0, 100), (100, 300), (300, 600), (600, 1500), (1500, 5000), (5000, 1e9)]
    blabels = ["<100", "100-300", "300-600", "600-1500", "1500-5000", ">5000"]
    print(f"    {'생산개수':<12}{'그룹수':>7}{'검사 중앙':>10}{'검사 평균':>10}{'1건당 개수 중앙':>16}")
    for (lo, hi), lab in zip(buckets, blabels):
        ks = [k for k in g4_by if k in forming and lo <= forming[k]["개수"] < hi]
        if not ks:
            continue
        c = [len(g4_by[k]) for k in ks]
        per = [forming[k]["개수"] / len(g4_by[k]) for k in ks]
        print(f"    {lab:<12}{len(ks):>7,}{q(c, 50):>10.0f}{sum(c) / len(c):>10.2f}"
              f"{q(per, 50):>16,.0f}")

    # G3 도 같은 표로 — 물량에 따라 늘어나는지
    print("\n  [대조] 로트 생산량 구간별 G3 검사 '시각' 수")
    print(f"    {'생산개수':<12}{'그룹수':>7}{'시각 중앙':>10}{'시각 평균':>10}{'1시각당 개수 중앙':>18}")
    for (lo, hi), lab in zip(buckets, blabels):
        ks = [k for k in by_group if k in forming and lo <= forming[k]["개수"] < hi]
        if not ks:
            continue
        c = [len(by_group[k]) for k in ks]
        per = [forming[k]["개수"] / len(by_group[k]) for k in ks]
        print(f"    {lab:<12}{len(ks):>7,}{q(c, 50):>10.0f}{sum(c) / len(c):>10.2f}"
              f"{q(per, 50):>18,.0f}")


if __name__ == "__main__":
    main()
