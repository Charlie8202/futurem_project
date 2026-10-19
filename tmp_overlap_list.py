"""혼련물 중첩 로트 목록 — 생산부서 공유용.

같은 로트에서 혼련 배출시각이 최초 성형시각보다 늦은 로트를 찾는다.
성형 로트번호는 바뀌었는데 혼련은 이전 로트번호로 계속 배출돼 생기는
현장 기록 미스매칭이다. 즉 그 성형은 실제로는 직전 로트의 혼련물을 쓴 것이다.

목적: 어떤 제품·어떤 로트가·언제 이런 중첩을 일으켰는지, 그리고 로트 변경 전
어떤 로트로 성형하고 있었는지를 생산부서가 원본 엑셀에서 바로 찾게 한다.
데이터에 문제가 있으니 향후 개선하라는 근거 자료다.

원본 추적 정보를 함께 낸다 — 파일명·엑셀 행번호·설비명·Pallet No.
읽기 전용. 원본을 고치지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis_pipeline import knead_wait_pipeline as kw  # noqa: E402
from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402


def load_knead(cfg):
    """혼련 → {로트: [배치, ...]}. 원본 추적 정보를 함께 담는다."""
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema,
                                      log=lambda m: None)
    per = defaultdict(list)
    for table in tables:
        idx = {r: table.index(r) for r in
               ("lot", "start", "end", "quantity", "total_weight", "material",
                "equipment", "pallet")}
        for excel_row, row in table.iter_rows():
            end = core_sources.to_datetime(row[idx["end"]])
            if end is None:
                continue
            for lot in kw._lot_tokens(row[idx["lot"]]):
                per[lot].append({
                    "파일": Path(table.file).name,
                    "엑셀행": excel_row,
                    "혼련시작": core_sources.to_datetime(row[idx["start"]]),
                    "배출시각": end,
                    "수량": kw.num(row[idx["quantity"]]),
                    "총중량": kw.num(row[idx["total_weight"]]),
                    "자재코드": kw.txt(row[idx["material"]]),
                    "설비명": kw.txt(row[idx["equipment"]]),
                    "PalletNo": kw.txt(row[idx["pallet"]]),
                })
    for lot in per:
        per[lot].sort(key=lambda b: b["배출시각"])
    return per


def load_forming(cfg):
    """성형 → {로트: [타, ...]}. 원본 추적 정보를 함께 담는다."""
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema,
                                      log=lambda m: None)
    per = defaultdict(list)
    for table in tables:
        idx = {r: table.index(r) for r in
               ("lot", "time", "code", "equipment", "equipment_name", "pallet")}
        for excel_row, row in table.iter_rows():
            lot = kw.txt(row[idx["lot"]])
            if not kw.LOT_PATTERN.fullmatch(lot):
                continue
            when = core_sources.to_datetime(row[idx["time"]])
            if when is None:
                continue
            product, shape, _extra = core_products.split_recipe(cfg, kw.txt(row[idx["code"]]))
            per[lot].append({
                "파일": Path(table.file).name,
                "엑셀행": excel_row,
                "성형시각": when,
                "제품": product,
                "shape": shape,
                "ERP자재코드": kw.txt(row[idx["code"]]),
                "설비코드": kw.txt(row[idx["equipment"]]),
                "설비명": kw.txt(row[idx["equipment_name"]]),
                "PalletNo": kw.txt(row[idx["pallet"]]),
            })
    for lot in per:
        per[lot].sort(key=lambda s: s["성형시각"])
    return per


def build(cfg):
    knead = load_knead(cfg)
    forming = load_forming(cfg)

    # 제품별로 성형 시작 시각 순서를 세워 '직전 로트'를 찾는다
    lots_by_product = defaultdict(list)
    for lot, shots in forming.items():
        product = next((s["제품"] for s in shots if s["제품"]), "")
        lots_by_product[product].append((shots[0]["성형시각"], lot))
    prev_lot = {}
    for product, items in lots_by_product.items():
        items.sort()
        for i, (_t, lot) in enumerate(items):
            prev_lot[lot] = items[i - 1][1] if i > 0 else ""

    rows = []
    for lot, shots in forming.items():
        bat = knead.get(lot)
        if not bat:
            continue
        first_shot = shots[0]
        first_end = bat[0]["배출시각"]
        if first_end <= first_shot["성형시각"]:
            continue                      # 정상 — 혼련이 성형보다 먼저
        gap_h = (first_end - first_shot["성형시각"]).total_seconds() / 3600
        # 중첩 구간 안에 들어간 성형 타 수 (혼련물 없이 돌아간 타)
        shots_before = [s for s in shots if s["성형시각"] < first_end]
        prev = prev_lot.get(lot, "")
        prev_last = ""
        if prev and knead.get(prev):
            prev_last = knead[prev][-1]["배출시각"].strftime("%Y-%m-%d %H:%M")
        rows.append({
            "제품": first_shot["제품"],
            "로트번호": lot,
            "shape": first_shot["shape"],
            "최초성형시각": first_shot["성형시각"].strftime("%Y-%m-%d %H:%M"),
            "혼련최초배출시각": first_end.strftime("%Y-%m-%d %H:%M"),
            "시간차_h": round(gap_h, 1),
            "시간차_분": max(1, int(round(gap_h * 60))),   # 초 단위 차이도 1분으로 올려 0 을 피한다
            "중첩구간_성형타수": len(shots_before),
            "로트_전체성형타수": len(shots),
            "직전로트": prev,
            "직전로트_혼련최종배출": prev_last,
            "성형_설비명": first_shot["설비명"],
            "성형_ERP자재코드": first_shot["ERP자재코드"],
            "성형_파일": first_shot["파일"],
            "성형_엑셀행": first_shot["엑셀행"],
            "혼련_설비명": bat[0]["설비명"],
            "혼련_자재코드": bat[0]["자재코드"],
            "혼련_PalletNo": bat[0]["PalletNo"],
            "혼련_파일": bat[0]["파일"],
            "혼련_엑셀행": bat[0]["엑셀행"],
        })
    rows.sort(key=lambda r: -r["시간차_h"])
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--output-csv", default=None)
    parser.add_argument("--top", type=int, default=0, help="0 = 전체")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    rows = build(cfg)
    print(f"중첩 로트 {len(rows)}건")
    by_p = defaultdict(int)
    for r in rows:
        by_p[r["제품"]] += 1
    for p, n in sorted(by_p.items()):
        print(f"  {p}: {n}건")

    show = rows[:args.top] if args.top else rows
    if args.output_csv:
        out = Path(args.output_csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(show)
        print(f"저장: {out} ({len(show)}건)")
    else:
        for r in show:
            print(r)


if __name__ == "__main__":
    main()
