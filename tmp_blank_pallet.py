"""재료번호(Pallet No) 없는 성형품 — 사용자 가설 검정.

사용자 가설: 주간계획번호(로트)는 있으나 재료번호가 없는 성형품은
로트 변경 등으로 치수 조정을 하며 성형 후 폐기된 것이다.
근거 사례: 260707P0023 로트의 처음 2매가 뒤 성형품과 성형치수·충진깊이가 다르다.

검정 방법
1. 지목 로트의 행을 순번대로 그대로 보여준다(가공 없이).
2. 전체에서 재료번호 공백 행이 로트 '앞쪽'에 몰리는지 센다.
3. 공백 행과 비공백 행의 성형치수·충진깊이를 로트·shape 안에서 비교한다.
   (형상이 다르면 치수가 다른 것이 당연하므로 같은 그룹 안에서만 본다)
4. 현재 파이프라인이 이 행들을 어떻게 다루는지 확인한다.

읽기 전용. 원본을 고치지 않는다.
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

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")


def txt(v) -> str:
    return "" if v is None else str(v).strip()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load(cfg):
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema,
                                      log=lambda m: None)
    rows = []
    for table in tables:
        idx = {r: table.index(r) for r in
               ("lot", "pallet", "time", "code", "equipment", "equipment_name",
                "mold_seq", "seq", "ng")}
        c_depth = table.header_index("충진깊이")
        c_dim = table.header_index("성형치수")
        for excel_row, row in table.iter_rows():
            lot = txt(row[idx["lot"]])
            if not LOT_PATTERN.fullmatch(lot):
                continue
            product, shape, _e = core_products.split_recipe(cfg, txt(row[idx["code"]]))
            rows.append({
                "파일": Path(table.file).name,
                "엑셀행": excel_row,
                "로트": lot,
                "재료번호": txt(row[idx["pallet"]]),
                "시각": core_sources.to_datetime(row[idx["time"]]),
                "제품": product,
                "shape": shape,
                "ERP자재코드": txt(row[idx["code"]]),
                "설비코드": txt(row[idx["equipment"]]),
                "성형순번": num(row[idx["mold_seq"]]),
                "SEQ": num(row[idx["seq"]]),
                "NG구분": txt(row[idx["ng"]]),
                "충진깊이": num(row[c_depth]),
                "성형치수": num(row[c_dim]),
            })
    return rows


def show_lot(rows, lot):
    print(f"\n{'=' * 78}")
    print(f"=== 지목 로트 {lot} — 원본 순서 그대로")
    print("=" * 78)
    sel = [r for r in rows if r["로트"] == lot]
    if not sel:
        print("  해당 로트 없음")
        return
    sel.sort(key=lambda r: (r["엑셀행"]))
    print(f"  총 {len(sel)}행 · 파일 {sel[0]['파일']}")
    print(f"  {'엑셀행':>7} {'재료번호':<12} {'시각':<17} {'shape':<9} "
          f"{'순번':>5} {'치수':>8} {'깊이':>8} {'NG':<4}")
    for r in sel[:18]:
        pid = r["재료번호"] or "(공백)"
        t = r["시각"].strftime("%Y-%m-%d %H:%M") if r["시각"] else "-"
        print(f"  {r['엑셀행']:>7} {pid:<12} {t:<17} {r['shape']:<9} "
              f"{(r['성형순번'] or 0):>5.0f} {(r['성형치수'] or 0):>8.2f} "
              f"{(r['충진깊이'] or 0):>8.2f} {r['NG구분']:<4}")
    if len(sel) > 18:
        print(f"  ... (이하 {len(sel) - 18}행 생략)")

    blank = [r for r in sel if not r["재료번호"]]
    filled = [r for r in sel if r["재료번호"]]
    print(f"\n  재료번호 공백 {len(blank)}행 / 있음 {len(filled)}행")
    if blank and filled:
        for label, grp in (("공백", blank), ("있음", filled)):
            dims = [r["성형치수"] for r in grp if r["성형치수"] is not None]
            deps = [r["충진깊이"] for r in grp if r["충진깊이"] is not None]
            if dims and deps:
                print(f"    {label}: 치수 {min(dims):.2f}~{max(dims):.2f} "
                      f"(평균 {sum(dims) / len(dims):.2f}) · "
                      f"깊이 {min(deps):.2f}~{max(deps):.2f} "
                      f"(평균 {sum(deps) / len(deps):.2f})")
        # 공백 행이 로트 앞쪽인지
        pos = [sel.index(r) + 1 for r in blank]
        print(f"    공백 행 위치(로트 내 순서): {pos[:12]}"
              f"{' ...' if len(pos) > 12 else ''}")


def overall(rows):
    print(f"\n{'=' * 78}")
    print("=== 전체 — 재료번호 공백 행의 성격")
    print("=" * 78)
    blank = [r for r in rows if not r["재료번호"]]
    print(f"  전체 {len(rows):,}행 · 재료번호 공백 {len(blank):,}행 "
          f"({len(blank) / len(rows) * 100:.2f}%)")

    # 제품별
    print("\n[제품별 공백]")
    per = defaultdict(lambda: [0, 0])
    for r in rows:
        cell = per[r["제품"] or "(미해석)"]
        cell[0] += 1
        if not r["재료번호"]:
            cell[1] += 1
    for p, (tot, bl) in sorted(per.items()):
        print(f"  {p:<12} {bl:>7,} / {tot:>8,}  ({bl / tot * 100:.2f}%)")

    # 로트 내 위치 — 앞쪽에 몰리는가
    print("\n[로트 내 위치] 공백 행이 로트 앞쪽에 몰리는지")
    by_lot = defaultdict(list)
    for r in rows:
        by_lot[r["로트"]].append(r)
    first_n = Counter()
    lots_with_blank = 0
    blank_at_head = 0
    head_counts = []
    for lot, grp in by_lot.items():
        grp.sort(key=lambda r: r["엑셀행"])
        bl = [i for i, r in enumerate(grp) if not r["재료번호"]]
        if not bl:
            continue
        lots_with_blank += 1
        # 선두 연속 공백 길이
        head = 0
        for r in grp:
            if not r["재료번호"]:
                head += 1
            else:
                break
        head_counts.append(head)
        if head > 0:
            blank_at_head += 1
        for i in bl:
            first_n[min(i + 1, 11)] += 1
    print(f"  공백 있는 로트 {lots_with_blank:,}개 중 "
          f"로트 선두가 공백인 로트 {blank_at_head:,}개 "
          f"({blank_at_head / max(lots_with_blank, 1) * 100:.1f}%)")
    if head_counts:
        hc = Counter(h for h in head_counts if h > 0)
        print(f"  선두 연속 공백 매수 분포: {dict(sorted(hc.items())[:10])}")
    print("  공백 행의 로트 내 순서 (11 = 11번째 이후 전부):")
    for pos in sorted(first_n):
        label = f"{pos}번째" if pos < 11 else "11번째 이후"
        print(f"    {label:<12} {first_n[pos]:>7,}")

    # 치수·깊이 비교 — 같은 로트+shape 안에서
    print("\n[치수·깊이] 같은 로트+shape 안에서 공백 vs 비공백")
    groups = defaultdict(lambda: {"b": [], "f": []})
    for r in rows:
        if r["성형치수"] is None or r["충진깊이"] is None:
            continue
        if r["성형치수"] <= 0 or r["충진깊이"] <= 0:
            continue
        key = (r["로트"], r["shape"])
        groups[key]["b" if not r["재료번호"] else "f"].append(r)
    diffs_dim, diffs_dep = [], []
    both = 0
    for key, g in groups.items():
        if not g["b"] or not g["f"]:
            continue
        both += 1
        bd = sum(x["성형치수"] for x in g["b"]) / len(g["b"])
        fd = sum(x["성형치수"] for x in g["f"]) / len(g["f"])
        bp = sum(x["충진깊이"] for x in g["b"]) / len(g["b"])
        fp = sum(x["충진깊이"] for x in g["f"]) / len(g["f"])
        diffs_dim.append(bd - fd)
        diffs_dep.append(bp - fp)
    print(f"  공백·비공백이 함께 있는 (로트, shape) 그룹 {both:,}개")
    if diffs_dim:
        def stat(v):
            v = sorted(v)
            n = len(v)
            return (sum(v) / n, v[n // 2], v[int(n * 0.1)], v[int(n * 0.9)])
        for label, vals in (("성형치수", diffs_dim), ("충진깊이", diffs_dep)):
            avg, med, p10, p90 = stat(vals)
            bigger = sum(1 for x in vals if x > 0)
            print(f"  {label} 차이 (공백 − 비공백): 평균 {avg:+.3f} · 중앙 {med:+.3f} "
                  f"· P10 {p10:+.3f} · P90 {p90:+.3f}")
            print(f"    공백이 더 큰 그룹 {bigger:,}/{len(vals):,} "
                  f"({bigger / len(vals) * 100:.1f}%)")

    # 0행 여부
    print("\n[0행 여부] 공백 행이 비가동(치수·깊이 동시 0)인가")
    z_b = sum(1 for r in blank
              if (r["성형치수"] or 0) <= 0 and (r["충진깊이"] or 0) <= 0)
    print(f"  공백 행 중 치수·깊이 동시 0: {z_b:,} / {len(blank):,} "
          f"({z_b / max(len(blank), 1) * 100:.1f}%)")

    # NG 구분
    print("\n[NG구분] 공백 행에 NG 기록이 있는가")
    ng_b = Counter(r["NG구분"] or "(없음)" for r in blank)
    ng_f = Counter(r["NG구분"] or "(없음)" for r in rows if r["재료번호"])
    print(f"  공백 행:   {ng_b.most_common(5)}")
    print(f"  비공백 행: {ng_f.most_common(5)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--lot", default="260707P0023")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    rows = load(cfg)
    show_lot(rows, args.lot)
    overall(rows)


if __name__ == "__main__":
    main()
