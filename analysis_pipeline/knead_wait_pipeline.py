"""혼련물 대기시간 (혼련 배출 → 성형 투입) 타 단위 산출.

혼련 배치를 배출시각 순으로 줄 세우고(선입선출), 성형 타가 제품 단중만큼
꺼내 쓰는 과정을 모사해 각 타가 쓴 혼련물의 대기시간을 구한다.

왜 로트 단위가 아니라 타 단위인가
- 대기시간 변동의 35%가 로트 '안'에서 생긴다(로트당 성형 타 중앙 341개).
- 충진깊이와의 관계는 그 로트 내 변동에서만 나타난다(로트 간은 무관).
  로트 평균으로 누르면 관계가 사라지므로 통합 Dataset 에 넣지 않고 따로 낸다.

가정과 한계
- 선입선출(FIFO). 2026-10-07 사용자 확인.
- 샷당 소비량은 G3 성형검사의 단중(제품 1개 중량)을 쓴다. shape 내 CV 0.67% 로 안정적.
- MY-H53 은 1타 2개 성형이라 같은 (로트,설비,시각) 2행이 같은 측정값을 갖는다.
  타 단위로 합쳐 깊이는 1개로, 소비량은 2개분으로 센다.
- 혼련 투입량과 성형 소비량이 맞지 않는 로트는 산출하지 않는다(재고 모사 불가).
- 재고 상한 4시간. 초과는 통계에서 빼고 건수만 남긴다. 2026-10-15 사용자 확정.
  2~6h 비교 결과(tmp_cap_compare.py): 4h 는 매칭 95%(M-25FR)·94%(MY-H53) 를
  지키면서 6h 대비 손실이 0.89% 뿐이다. 6h 는 매칭이 0.8%p 늘 뿐인데 95% 분위가
  3.21→4.77h 로 벌어져 B5·B6 이송·기록누락이 '장시간 대기'로 섞인다. 2h 는
  2h초과 표본이 0 이 되어 "2시간 이상 대기 시 바인더 마름" 가설 자체를 검증할 수
  없고 MY-H53 미소비가 0.9%→7.5% 로 튄다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")

WAIT_CAP_H = 4.0           # 이 시간을 넘는 타는 통계 제외, 건수만 기록
SHORT_MIN = -30.0          # 재고 정합성 허용 하한 (성형소비가 혼련투입보다 적음)
SHORT_MAX = 10.0           # 허용 상한 (성형소비가 더 많음 = 기록 누락)
BINS = [0, 0.5, 1, 2, 3, WAIT_CAP_H]
BIN_LABELS = ["≤30분", "30-60분", "1-2h", "2-3h", "3-4h"]


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def txt(value) -> str:
    return "" if value is None else str(value).strip()


def _lot_tokens(raw: str) -> list[str]:
    """성형 Lot No 를 로트 목록으로. 복수 로트는 쉼표로 적혀 있다."""
    raw = txt(raw)
    if LOT_PATTERN.fullmatch(raw):
        return [raw]
    if "," in raw:
        parts = [p.strip() for p in raw.split(",")]
        if all(LOT_PATTERN.fullmatch(p) for p in parts):
            return parts
    return []


def load_batches(cfg) -> dict[str, list[tuple]]:
    """혼련 배치 → {로트: [(배출시각, 수량), ...]} (배출시각 순)."""
    schema = core_config.load_schema("group1")
    tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema,
                                      log=lambda m: None)
    per: dict[str, list[tuple]] = defaultdict(list)
    for table in tables:
        c_lot, c_end, c_qty = table.index("lot"), table.index("end"), table.index("quantity")
        for _er, row in table.iter_rows():
            end = core_sources.to_datetime(row[c_end])
            qty = num(row[c_qty])
            if end is None or qty is None or qty <= 0:
                continue
            for lot in _lot_tokens(row[c_lot]):
                per[lot].append((end, qty))
    for lot in per:
        per[lot].sort(key=lambda t: t[0])
    return per


def load_unit_weight(cfg) -> dict[str, float]:
    """G3 성형검사 → {표준shape: 단중 중앙값}. 샷당 소비량 추정에 쓴다."""
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                      log=lambda m: None)
    buckets: dict[str, list[float]] = defaultdict(list)
    for table in tables:
        c_mat, c_uw = table.index("material"), table.index("unit_weight")
        for _er, row in table.iter_rows():
            _product, shape = core_products.split_material(cfg, txt(row[c_mat]))
            w = num(row[c_uw])
            if shape and w and w > 0:
                buckets[shape].append(w)
    out = {}
    for shape, vals in buckets.items():
        vals.sort()
        out[shape] = vals[len(vals) // 2]
    return out


def load_shots(cfg, unit_weight: dict[str, float]) -> list[dict]:
    """성형 모니터링 → 타 단위 목록. 같은 (로트,설비,시각) 은 1타로 합친다."""
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema,
                                      log=lambda m: None)
    merged: dict[tuple, dict] = {}
    skipped = defaultdict(int)
    for table in tables:
        c_lot, c_eq, c_code = table.index("lot"), table.index("equipment"), table.index("code")
        c_time, c_seq = table.index("time"), table.index("mold_seq")
        c_pallet = table.index("pallet")
        c_depth = table.header_index("충진깊이")
        c_dim = table.header_index("성형치수")
        for _er, row in table.iter_rows():
            lot = txt(row[c_lot])
            if not LOT_PATTERN.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            when = core_sources.to_datetime(row[c_time])
            depth, dim = num(row[c_depth]), num(row[c_dim])
            if when is None or depth is None or dim is None:
                skipped["값없음"] += 1
                continue
            if depth <= 0 or dim <= 0:
                skipped["전체0행"] += 1       # 비가동 샷 — 깊이·치수 동시 0
                continue
            if not txt(row[c_pallet]):
                # 재료번호 공백 = 로트 전환 치수 조정 후 폐기품. 2026-10-19 사용자 확인.
                # 치수가 양극단으로 흩어져 깊이 편차 분석의 분산을 키운다.
                skipped["조정품"] += 1
                continue
            product, raw_shape, _extra = core_products.split_recipe(cfg, txt(row[c_code]))
            # G2 는 shape 구분자가 '/', G3·G4 는 '-' 다. 단중 조회를 위해 통일한다.
            shape = raw_shape.replace("/", "-")
            w = unit_weight.get(shape)
            if w is None:
                skipped["단중없음"] += 1
                continue
            key = (lot, txt(row[c_eq]), when)
            cell = merged.get(key)
            if cell is None:
                merged[key] = {
                    "로트번호": lot, "제품": product, "설비코드": txt(row[c_eq]),
                    "표준shape": shape, "성형시각": when, "성형순번": num(row[c_seq]),
                    "충진깊이": depth, "성형치수": dim, "소비량": w, "제품수": 1,
                }
            else:
                cell["소비량"] += w            # 1타 2개 → 소비량 합산
                cell["제품수"] += 1
    shots = sorted(merged.values(), key=lambda s: (s["로트번호"], s["성형시각"],
                                                   s["성형순번"] or 0))
    return shots, dict(skipped)


def compute(cfg):
    batches = load_batches(cfg)
    unit_weight = load_unit_weight(cfg)
    shots, skipped = load_shots(cfg, unit_weight)

    by_lot: dict[str, list[dict]] = defaultdict(list)
    for s in shots:
        by_lot[s["로트번호"]].append(s)

    rows, lot_status = [], []
    for lot, group in sorted(by_lot.items()):
        bat = batches.get(lot)
        if not bat:
            lot_status.append([lot, len(group), None, None, "혼련기록 없음"])
            continue
        supplied = sum(q for _t, q in bat)
        consumed = sum(s["소비량"] for s in group)
        short = (consumed - supplied) / supplied * 100 if supplied else None
        if short is None or not (SHORT_MIN <= short <= SHORT_MAX):
            lot_status.append([lot, len(group), round(supplied, 1), round(short, 1)
                               if short is not None else None, "수량 불일치"])
            continue
        # 선입선출 재고: 배출된 배치만 꺼내 쓴다
        queue = deque(bat)
        ages, no_stock = [], 0
        for s in group:
            need, when = s["소비량"], s["성형시각"]
            weighted, got = 0.0, 0.0
            while need > 1e-9 and queue:
                end, remain = queue[0]
                if end > when:
                    break                      # 아직 배출 안 된 배치는 쓸 수 없다
                take = min(remain, need)
                weighted += (when - end).total_seconds() / 3600 * take
                got += take
                need -= take
                if remain - take <= 1e-9:
                    queue.popleft()
                else:
                    queue[0] = (end, remain - take)
            if got > 1e-9:
                ages.append(weighted / got)    # 섞인 배치는 투입량 가중평균
            else:
                ages.append(None)
                no_stock += 1
        over = sum(1 for a in ages if a is not None and a > WAIT_CAP_H)
        used = sum(1 for a in ages if a is not None and a <= WAIT_CAP_H)
        lot_status.append([lot, len(group), round(supplied, 1), round(short, 1),
                           f"산출 {used}타 · {WAIT_CAP_H:g}h초과 {over} · 재고부족 {no_stock}"])
        for s, age in zip(group, ages):
            if age is None:
                continue
            rows.append([
                s["로트번호"], s["제품"], s["설비코드"], s["표준shape"],
                s["성형시각"].strftime("%Y-%m-%d %H:%M:%S"), s["성형순번"], s["제품수"],
                round(age, 4), s["충진깊이"], s["성형치수"],
                round(s["충진깊이"] / s["성형치수"], 6),
            ])
    return rows, lot_status, skipped, len(shots)


def summarize(rows, headers):
    """바인더유형 없이 쓸 수 있는 요약: 구간별 깊이 편차 (그룹 평균 대비)."""
    idx = {h: i for i, h in enumerate(headers)}
    inrange = [r for r in rows if r[idx["혼련물대기시간h"]] <= WAIT_CAP_H]
    over = [r for r in rows if r[idx["혼련물대기시간h"]] > WAIT_CAP_H]
    # 그룹(로트+설비+shape) 평균 대비 편차
    gsum = defaultdict(lambda: [0.0, 0])
    for r in inrange:
        k = (r[idx["로트번호"]], r[idx["설비코드"]], r[idx["표준shape"]])
        gsum[k][0] += r[idx["충진깊이"]]
        gsum[k][1] += 1
    bins = defaultdict(lambda: [0.0, 0])
    for r in inrange:
        k = (r[idx["로트번호"]], r[idx["설비코드"]], r[idx["표준shape"]])
        tot, n = gsum[k]
        dev = r[idx["충진깊이"]] - tot / n
        age = r[idx["혼련물대기시간h"]]
        label = BIN_LABELS[-1]
        for i in range(len(BINS) - 1):
            if BINS[i] <= age < BINS[i + 1] or (i == 0 and age == 0):
                label = BIN_LABELS[i]
                break
        bins[label][0] += dev
        bins[label][1] += 1
    table = []
    for label in BIN_LABELS:
        s, n = bins[label]
        if n:
            table.append([label, n, round(n / len(inrange) * 100, 2), round(s / n, 4)])
    return table, len(inrange), len(over)


def main():
    parser = argparse.ArgumentParser(description="혼련물 대기시간(타 단위) 산출")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    rows, lot_status, skipped, n_shots = compute(cfg)

    headers = ["로트번호", "제품", "설비코드", "표준shape", "성형시각", "성형순번",
               "제품수", "혼련물대기시간h", "충진깊이", "성형치수", "충진비율"]
    table, n_in, n_over = summarize(rows, headers)
    ok_lots = sum(1 for s in lot_status if str(s[4]).startswith("산출"))

    out = {
        "shot_headers": headers,
        "shots": rows,
        "bin_headers": ["구간", "타수", "비율%", "깊이편차"],
        "bins": table,
        "lot_status_headers": ["로트번호", "성형타수", "혼련투입량", "소비-투입차%", "상태"],
        "lot_status": lot_status,
        "scope": {
            "성형타_전체": n_shots,
            "산출_타": len(rows),
            "통계사용_타": n_in,
            f"{WAIT_CAP_H:g}h초과_타": n_over,
            "산출가능_로트": ok_lots,
            "로트_전체": len(lot_status),
            "제외_행": skipped,
        },
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["집계 단위", "성형 타(금형 1회). 같은 로트·설비·시각은 1타로 합치고 소비량만 더한다(MY-H53 1타 2개)"],
            ["재고 모사", "선입선출(FIFO) — 배출이 끝난 배치부터 꺼내 쓴다. 2026-10-07 사용자 확인"],
            ["샷당 소비량", "G3 성형검사 단중(제품 1개 중량)의 shape 별 중앙값. shape 내 CV 0.67%"],
            ["대기시간 계산", "여러 배치가 섞이면 투입량 가중평균"],
            ["로트 제외", f"성형소비÷혼련투입이 {SHORT_MIN:g}%~{SHORT_MAX:g}% 밖이면 재고 모사 불가로 산출하지 않음"],
            ["시간 상한", f"{WAIT_CAP_H:g}h 초과는 통계에서 빼고 건수만 기록(재고 불일치 누적 추정)"],
            ["0행", "충진깊이·성형치수가 동시에 0인 비가동 샷은 제외"],
            ["조정품", "재료번호(Pallet No) 공백 행은 로트 전환 치수 조정 후 폐기품이라 제외 (2026-10-19 사용자 확인). 비가동 0행과 다른 집단"],
            ["Dataset 미포함", "대기시간 변동의 35%가 로트 안에서 생기고 충진깊이와의 관계도 로트 내에서만 "
                               "나타난다. 로트 평균으로 누르면 관계가 사라져 통합 Dataset 에 넣지 않는다"],
            ["해석 주의", "일액형에서만 깊이 감소가 보인다(이액형은 파우더가 수분을 잡아 둔감). "
                          "최종 물성 불량과는 관계가 확인되지 않았다"],
        ],
    }
    Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output_json).write_text(json.dumps(out, ensure_ascii=False, allow_nan=False),
                                      encoding="utf-8")
    print(json.dumps({"산출_타": len(rows), "통계사용_타": n_in,
                      f"{WAIT_CAP_H:g}h초과": n_over, "산출가능_로트": ok_lots,
                      "로트_전체": len(lot_status)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
