"""치수·깊이 0 샷(비가동)의 빈도와 성격.

현재 파이프라인은 두 가지 0 개념을 쓴다. 섞어 보면 오해가 생기므로 나눠 센다.
- 전체0행 : 18개 공정값이 모두 0 (lot_feature_pipeline 의 _all_zero)
- 치수·깊이 0 : 성형치수 또는 충진깊이가 0 이하 (knead_wait_pipeline 의 제외 조건)

재료번호 공백 여부와 교차해 네 칸으로 가른다. 제외 규칙을 정하려면
'조정품'과 '비가동'이 얼마나 겹치는지 알아야 한다.

읽기 전용. 원본을 고치지 않는다.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tmp_blank_pallet as bp  # noqa: E402
from analysis_pipeline.core import config as core_config  # noqa: E402

# lot_feature_pipeline 과 같은 18개 공정값
from analysis_pipeline.lot_feature_pipeline import PROCESS_NUMERIC  # noqa: E402


def load_with_zero(cfg):
    """tmp_blank_pallet.load 에 18개 공정값 0 여부를 덧붙인다."""
    from analysis_pipeline.core import config as cc
    from analysis_pipeline.core import sources as cs
    from analysis_pipeline.core import products as cp
    import re

    LOT = re.compile(r"^\d{6}P\d{4}$")
    schema = cc.load_schema("group2")
    tables = cs.load_source(cc.source_files(cfg, "group2"), schema, log=lambda m: None)
    rows = []
    for table in tables:
        idx = {r: table.index(r) for r in ("lot", "pallet", "time", "code", "ng")}
        c_depth = table.header_index("충진깊이")
        c_dim = table.header_index("성형치수")
        proc_cols = []
        for name in PROCESS_NUMERIC:
            try:
                proc_cols.append(table.header_index(name))
            except Exception:
                pass
        for excel_row, row in table.iter_rows():
            lot = bp.txt(row[idx["lot"]])
            if not LOT.fullmatch(lot):
                continue
            product, shape, _e = cp.split_recipe(cfg, bp.txt(row[idx["code"]]))
            depth, dim = bp.num(row[c_depth]), bp.num(row[c_dim])
            vals = [bp.num(row[c]) for c in proc_cols]
            all_zero = bool(vals) and all((v or 0) == 0 for v in vals)
            rows.append({
                "파일": Path(table.file).name,
                "엑셀행": excel_row,
                "로트": lot,
                "재료번호": bp.txt(row[idx["pallet"]]),
                "시각": cs.to_datetime(row[idx["time"]]),
                "제품": product,
                "shape": shape,
                "NG구분": bp.txt(row[idx["ng"]]),
                "충진깊이": depth,
                "성형치수": dim,
                "전체0행": all_zero,
                "치수0": (dim or 0) <= 0,
                "깊이0": (depth or 0) <= 0,
            })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    rows = load_with_zero(cfg)
    n = len(rows)
    print(f"성형 모니터링 유효 로트 행 {n:,}개\n")

    both0 = [r for r in rows if r["치수0"] and r["깊이0"]]
    any0 = [r for r in rows if r["치수0"] or r["깊이0"]]
    only_dim = [r for r in rows if r["치수0"] and not r["깊이0"]]
    only_dep = [r for r in rows if r["깊이0"] and not r["치수0"]]
    allz = [r for r in rows if r["전체0행"]]
    blank = [r for r in rows if not r["재료번호"]]

    print("=" * 72)
    print("=== 0 샷 빈도")
    print("=" * 72)
    for label, grp in (("치수·깊이 동시 0 (비가동 샷)", both0),
                       ("치수 또는 깊이 중 하나 0", any0),
                       ("  └ 치수만 0", only_dim),
                       ("  └ 깊이만 0", only_dep),
                       ("18개 공정값 전부 0 (전체0행)", allz),
                       ("재료번호 공백 (조정품 추정)", blank)):
        print(f"  {label:<34} {len(grp):>8,}  ({len(grp) / n * 100:.3f}%)")

    print("\n" + "=" * 72)
    print("=== 두 개념의 관계 — '비가동' 과 '전체0행' 은 같은 것인가")
    print("=" * 72)
    s_both = {(r["파일"], r["엑셀행"]) for r in both0}
    s_allz = {(r["파일"], r["엑셀행"]) for r in allz}
    print(f"  치수·깊이 0 ∩ 전체0행 : {len(s_both & s_allz):,}")
    print(f"  치수·깊이 0 만        : {len(s_both - s_allz):,}")
    print(f"  전체0행 만            : {len(s_allz - s_both):,}")

    print("\n" + "=" * 72)
    print("=== 재료번호 ✕ 0 샷 교차")
    print("=" * 72)
    cell = Counter()
    for r in rows:
        k = ("공백" if not r["재료번호"] else "있음",
             "0샷" if (r["치수0"] and r["깊이0"]) else "정상")
        cell[k] += 1
    print(f"  {'':<8}{'0샷':>10}{'정상':>12}{'합':>12}")
    for pid in ("공백", "있음"):
        z, ok = cell[(pid, "0샷")], cell[(pid, "정상")]
        print(f"  {pid:<8}{z:>10,}{ok:>12,}{z + ok:>12,}")
    print(f"  {'합':<8}{len(both0):>10,}{n - len(both0):>12,}{n:>12,}")
    if blank:
        print(f"\n  공백 행 중 0샷 비율: {cell[('공백', '0샷')] / len(blank) * 100:.1f}%")
    filled_n = n - len(blank)
    print(f"  있음 행 중 0샷 비율: {cell[('있음', '0샷')] / filled_n * 100:.3f}%")

    print("\n" + "=" * 72)
    print("=== 0 샷의 성격")
    print("=" * 72)
    print("\n[제품별]")
    per = defaultdict(lambda: [0, 0])
    for r in rows:
        c = per[r["제품"] or "(미해석)"]
        c[0] += 1
        if r["치수0"] and r["깊이0"]:
            c[1] += 1
    for p, (tot, z) in sorted(per.items()):
        print(f"  {p:<12} {z:>7,} / {tot:>8,}  ({z / tot * 100:.3f}%)")

    print("\n[NG구분]")
    ng_z = Counter(r["NG구분"] or "(없음)" for r in both0)
    print(f"  0샷:   {ng_z.most_common(5)}")
    ng_ok = Counter(r["NG구분"] or "(없음)" for r in rows
                    if not (r["치수0"] and r["깊이0"]))
    print(f"  정상:  {ng_ok.most_common(3)}")
    has_ng = sum(1 for r in both0 if r["NG구분"])
    print(f"  0샷 중 NG 기록 있음: {has_ng:,}/{len(both0):,} "
          f"({has_ng / max(len(both0), 1) * 100:.1f}%)")

    print("\n[로트 내 위치] 0샷이 로트 어디에 있는가")
    by_lot = defaultdict(list)
    for r in rows:
        by_lot[r["로트"]].append(r)
    pos_hist = Counter()
    lots_with_z = head_z = 0
    for lot, grp in by_lot.items():
        grp.sort(key=lambda r: r["엑셀행"])
        zi = [i for i, r in enumerate(grp) if r["치수0"] and r["깊이0"]]
        if not zi:
            continue
        lots_with_z += 1
        if zi[0] == 0:
            head_z += 1
        for i in zi:
            # 로트 내 상대 위치 10분위
            pos_hist[min(int(i / max(len(grp), 1) * 10), 9)] += 1
    print(f"  0샷 있는 로트 {lots_with_z:,}개 (전체 {len(by_lot):,}) · "
          f"로트 선두가 0샷인 로트 {head_z:,}개")
    print("  로트 내 상대 위치 분포(10분위):")
    for d in sorted(pos_hist):
        bar = "#" * max(1, int(pos_hist[d] / max(pos_hist.values()) * 40))
        print(f"    {d * 10:>3}~{d * 10 + 10:>3}%  {pos_hist[d]:>6,} {bar}")

    print("\n[연속 구간] 0샷이 몰려 있는가")
    runs = Counter()
    for lot, grp in by_lot.items():
        grp.sort(key=lambda r: r["엑셀행"])
        run = 0
        for r in grp:
            if r["치수0"] and r["깊이0"]:
                run += 1
            else:
                if run:
                    runs[min(run, 10)] += 1
                run = 0
        if run:
            runs[min(run, 10)] += 1
    print(f"  연속 구간 {sum(runs.values()):,}개 · 길이 분포(10=10 이상): "
          f"{dict(sorted(runs.items()))}")

    print("\n[현재 처리] 파이프라인이 이 행들을 어떻게 다루는가")
    print(f"  knead_wait_pipeline: 치수·깊이 0 이하 → 제외 "
          f"({len(any0):,}행 대상)")
    print(f"  lot_feature_pipeline: 18개 공정값 전부 0 → 수치통계 제외, 건수 기록 "
          f"({len(allz):,}행 대상)")
    print(f"  재료번호 공백: 어느 쪽도 제외하지 않음 "
          f"({len(blank) - cell[('공백', '0샷')]:,}행이 0샷 아니면서 통계에 포함)")


if __name__ == "__main__":
    main()
