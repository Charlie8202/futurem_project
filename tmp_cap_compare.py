"""재고 상한 비교 (4h / 5h / 6h) — 제품 단위 연속 FIFO.

로트 경계로 재고를 끊지 않고, 같은 제품 안에서 배출시각 순으로 한 줄을 세운다.
2026년 데이터에서 성형 로트 37% 가 자기 혼련보다 먼저 시작하고, 그 99% 에서
직전 로트 혼련물이 이미 배출돼 있었다 — 로트 경계 가정이 공정 실제와 맞지 않다.

상한의 역할: 배출 후 상한을 넘긴 혼련물은 미소비 처리한다.
상한을 넘긴 재고를 큐에서 버리므로, 상한이 매칭률·대기시간 분포를 동시에 바꾼다.

미소비 물량은 폐기가 아니다. M-25FR 은 B7 혼련물이 B5·B6 성형기로 넘어가는
경우가 있고(사용자 확인), 현재 데이터로 이송과 폐기를 구분할 수 없다.

shape 해석: G2 는 알파벳 접미(11713A), G3·G4 는 숫자 접미(11713-10) 를 쓴다.
단순 구분자 치환으로는 단중을 못 찾으므로 본체 파이프라인이 G3·G4 공통로트
근거로 만든 매핑 테이블(lot_feature_pipeline.build_mapping)을 그대로 쓴다.

읽기 전용. 산출물은 stdout 요약뿐이고 파일을 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from analysis_pipeline import knead_wait_pipeline as kw  # noqa: E402
from analysis_pipeline import lot_feature_pipeline as lf  # noqa: E402
from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

CAPS = [2.0, 3.0, 4.0, 5.0, 6.0]


def load_shape_map(cfg):
    """G2 원본코드 → 표준shape. 본체 매핑(G3·G4 공통로트 근거)을 재사용한다."""
    g2 = lf.load_group2(cfg)[0]
    g3 = lf.load_inspections(cfg, "group3", "sample_time")
    g4 = lf.load_inspections(cfg, "group4", "sample_date")
    _rows, mapping, _unclear = lf.build_mapping(cfg, g2, g3, g4)
    return {code: info["shape"] for code, info in mapping.items() if info["shape"]}


def load_batches_by_product(cfg):
    """혼련 배치 → {제품: [(배출시각, 수량, 로트), ...]} (배출시각 순).

    제품은 혼련 재질코드로 판별한다. 로트 경계를 쓰지 않으므로 로트는 참고용.
    """
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema,
                                      log=lambda m: None)
    per = defaultdict(list)
    unknown = 0
    for table in tables:
        c_end, c_qty = table.index("end"), table.index("quantity")
        c_mat, c_lot = table.index("material"), table.index("lot")
        for _er, row in table.iter_rows():
            end = core_sources.to_datetime(row[c_end])
            qty = kw.num(row[c_qty])
            if end is None or qty is None or qty <= 0:
                continue
            # 혼련 재질코드(MM-25FR_2 등)는 자재코드 열에 있다
            product = core_products.product_of_knead(cfg, kw.txt(row[c_mat]))
            if not product:
                unknown += 1
                continue
            per[product].append((end, qty, kw.txt(row[c_lot])))
    for p in per:
        per[p].sort(key=lambda t: t[0])
    return per, unknown


def load_shots(cfg, unit_weight, shape_map):
    """성형 모니터링 → 타 목록. shape 은 매핑 테이블로 해석한다."""
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema,
                                      log=lambda m: None)
    merged = {}
    skipped = defaultdict(int)
    for table in tables:
        c_lot, c_eq, c_code = table.index("lot"), table.index("equipment"), table.index("code")
        c_time, c_seq = table.index("time"), table.index("mold_seq")
        c_depth = table.header_index("충진깊이")
        c_dim = table.header_index("성형치수")
        for _er, row in table.iter_rows():
            lot = kw.txt(row[c_lot])
            if not kw.LOT_PATTERN.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            when = core_sources.to_datetime(row[c_time])
            depth, dim = kw.num(row[c_depth]), kw.num(row[c_dim])
            if when is None or depth is None or dim is None:
                skipped["값없음"] += 1
                continue
            if depth <= 0 or dim <= 0:
                skipped["전체0행"] += 1
                continue
            code = kw.txt(row[c_code])
            product, raw_shape, _extra = core_products.split_recipe(cfg, code)
            # 매핑 테이블 우선, 없으면 구분자 치환으로 보조
            shape = shape_map.get(code) or raw_shape.replace("/", "-")
            w = unit_weight.get(shape)
            if w is None:
                skipped["단중없음"] += 1
                continue
            key = (lot, kw.txt(row[c_eq]), when)
            cell = merged.get(key)
            if cell is None:
                merged[key] = {
                    "로트번호": lot, "제품": product, "표준shape": shape,
                    "성형시각": when, "소비량": w, "제품수": 1,
                }
            else:
                cell["소비량"] += w
                cell["제품수"] += 1
    shots = sorted(merged.values(), key=lambda s: (s["로트번호"], s["성형시각"]))
    return shots, dict(skipped)


def simulate(shots, batches, cap_h):
    """제품 단위 연속 FIFO + 상한 미소비. 제품별로 독립 큐를 돌린다."""
    by_product = defaultdict(list)
    for s in shots:
        by_product[s["제품"]].append(s)

    result = {}
    for product, group in by_product.items():
        bat = batches.get(product)
        if not bat:
            continue
        group = sorted(group, key=lambda s: s["성형시각"])
        queue = deque(bat)
        ages = []
        no_stock = 0
        unused_qty = 0.0
        supplied_qty = sum(q for _t, q, _l in bat)

        for s in group:
            need, when = s["소비량"], s["성형시각"]
            # 상한 초과 재고는 쓰지 않는다 (배출 후 cap 시간 경과)
            while queue:
                end, remain, _lot = queue[0]
                if (when - end).total_seconds() / 3600 > cap_h:
                    unused_qty += remain
                    queue.popleft()
                else:
                    break
            weighted, got = 0.0, 0.0
            while need > 1e-9 and queue:
                end, remain, lot = queue[0]
                if end > when:
                    break                      # 아직 배출 안 된 배치
                take = min(remain, need)
                weighted += (when - end).total_seconds() / 3600 * take
                got += take
                need -= take
                if remain - take <= 1e-9:
                    queue.popleft()
                else:
                    queue[0] = (end, remain - take, lot)
            if got > 1e-9:
                ages.append(weighted / got)
            else:
                ages.append(None)
                no_stock += 1

        leftover = sum(r for _t, r, _l in queue)
        matched = [a for a in ages if a is not None]
        result[product] = {
            "성형타": len(group),
            "매칭": len(matched),
            "재고부족": no_stock,
            "대기": sorted(matched),
            "미소비량": unused_qty + leftover,
            "투입량": supplied_qty,
        }
    return result


def pct(vals, p):
    if not vals:
        return None
    i = min(len(vals) - 1, max(0, int(round(p / 100 * (len(vals) - 1)))))
    return vals[i]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    shape_map = load_shape_map(cfg)
    batches, unknown = load_batches_by_product(cfg)
    unit_weight = kw.load_unit_weight(cfg)
    shots, skipped = load_shots(cfg, unit_weight, shape_map)

    print(json.dumps({
        "shape매핑_코드수": len(shape_map),
        "혼련배치_제품별": {p: len(v) for p, v in batches.items()},
        "혼련_제품미해석행": unknown,
        "성형타_전체": len(shots),
        "제외행": skipped,
    }, ensure_ascii=False, indent=2))

    out = {}
    for cap in CAPS:
        out[cap] = simulate(shots, batches, cap)

    products = sorted({p for r in out.values() for p in r})
    for product in products:
        print(f"\n===== {product} =====")
        hdr = ["상한", "성형타", "매칭", "매칭%", "재고부족", "미소비%",
               "대기중앙", "대기95%", "2h초과%", "1h초과%"]
        print(" | ".join(hdr))
        for cap in CAPS:
            r = out[cap].get(product)
            if not r:
                continue
            w = r["대기"]
            n = r["매칭"]
            over2 = sum(1 for a in w if a > 2.0) / n * 100 if n else 0
            over1 = sum(1 for a in w if a > 1.0) / n * 100 if n else 0
            row = [
                f"{cap:g}h",
                f"{r['성형타']:,}",
                f"{n:,}",
                f"{n / r['성형타'] * 100:.1f}" if r["성형타"] else "-",
                f"{r['재고부족']:,}",
                f"{r['미소비량'] / r['투입량'] * 100:.1f}" if r["투입량"] else "-",
                f"{pct(w, 50):.2f}" if w else "-",
                f"{pct(w, 95):.2f}" if w else "-",
                f"{over2:.1f}",
                f"{over1:.1f}",
            ]
            print(" | ".join(row))

    print("\n===== 구간 분포 (제품 합산) =====")
    bins = [0, 0.5, 1, 2, 3, 4, 5, 6]
    labels = ["≤30분", "30-60분", "1-2h", "2-3h", "3-4h", "4-5h", "5-6h"]
    print("상한 | " + " | ".join(labels))
    for cap in CAPS:
        allw = []
        for r in out[cap].values():
            allw.extend(r["대기"])
        n = len(allw)
        cells = []
        for i in range(len(labels)):
            lo, hi = bins[i], bins[i + 1]
            c = sum(1 for a in allw if lo <= a < hi)
            cells.append(f"{c / n * 100:.1f}" if n else "-")
        print(f"{cap:g}h | " + " | ".join(cells))

    # 상한을 성형타 전체(미매칭 포함) 기준으로 다시 본다.
    # 위 표는 '매칭된 타 중의 비율'이라 상한마다 분모가 달라 비교가 왜곡된다.
    print("\n===== 성형타 전체 기준 누적 (제품별) =====")
    print("제품 | 상한 | 성형타 | 매칭% | 2h이내%(전체분모) | 3h이내%(전체분모)")
    for product in products:
        for cap in CAPS:
            r = out[cap].get(product)
            if not r:
                continue
            w, total = r["대기"], r["성형타"]
            le2 = sum(1 for a in w if a <= 2.0)
            le3 = sum(1 for a in w if a <= 3.0)
            print(f"{product} | {cap:g}h | {total:,} | {len(w) / total * 100:.1f} | "
                  f"{le2 / total * 100:.1f} | {le3 / total * 100:.1f}")

    # 상한이 낮을 때 버려지는 타가 어떤 타인지 — 충진깊이 분석 대상이 치우치는지 점검
    print("\n===== 상한별 매칭 타 수 차이 (6h 대비 손실) =====")
    print("제품 | 상한 | 매칭 타 | 6h대비 손실 타 | 손실%")
    for product in products:
        base = out[max(CAPS)].get(product)
        if not base:
            continue
        for cap in CAPS:
            r = out[cap].get(product)
            if not r:
                continue
            lost = base["매칭"] - r["매칭"]
            print(f"{product} | {cap:g}h | {r['매칭']:,} | {lost:,} | "
                  f"{lost / base['매칭'] * 100:.2f}")


if __name__ == "__main__":
    main()
