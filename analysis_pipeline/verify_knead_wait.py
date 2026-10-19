"""혼련물 대기시간 산출물 독립 재현 검증.

knead_wait_pipeline 의 결과를 원본에서 다시 계산해 대조한다.
파이프라인 코드를 재사용하지 않고 같은 규칙을 여기에 독립 구현한다.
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

LOT = re.compile(r"^\d{6}P\d{4}$")
CAP = 4.0                  # 재고 상한. 본체와 같은 값을 독립으로 적어 대조한다
SHORT_MIN, SHORT_MAX = -30.0, 10.0


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def txt(v):
    return "" if v is None else str(v).strip()


def toks(raw):
    raw = txt(raw)
    if LOT.fullmatch(raw):
        return [raw]
    if "," in raw:
        p = [x.strip() for x in raw.split(",")]
        if all(LOT.fullmatch(x) for x in p):
            return p
    return []


def recompute(cfg):
    # 혼련 배치
    sch = core_config.load_schema("group1")
    bat = defaultdict(list)
    for t in core_sources.load_source(core_config.source_files(cfg, "group1"), sch,
                                      log=lambda m: None):
        cl, ce, cq = t.index("lot"), t.index("end"), t.index("quantity")
        for _er, row in t.iter_rows():
            end, q = core_sources.to_datetime(row[ce]), num(row[cq])
            if end is None or q is None or q <= 0:
                continue
            for lot in toks(row[cl]):
                bat[lot].append((end, q))
    for lot in bat:
        bat[lot].sort(key=lambda x: x[0])

    # 단중 (shape 별 중앙값)
    sch3 = core_config.load_schema("group3")
    buf = defaultdict(list)
    for t in core_sources.load_source(core_config.source_files(cfg, "group3"), sch3,
                                      log=lambda m: None):
        cm, cu = t.index("material"), t.index("unit_weight")
        for _er, row in t.iter_rows():
            _p, shape = core_products.split_material(cfg, txt(row[cm]))
            w = num(row[cu])
            if shape and w and w > 0:
                buf[shape].append(w)
    uw = {}
    for shape, vals in buf.items():
        vals.sort()
        uw[shape] = vals[len(vals) // 2]

    # 성형 타
    sch2 = core_config.load_schema("group2")
    merged = {}
    for t in core_sources.load_source(core_config.source_files(cfg, "group2"), sch2,
                                      log=lambda m: None):
        cl, ceq, cc = t.index("lot"), t.index("equipment"), t.index("code")
        ct, cs = t.index("time"), t.index("mold_seq")
        cpal = t.index("pallet")
        cd, cdim = t.header_index("충진깊이"), t.header_index("성형치수")
        for _er, row in t.iter_rows():
            lot = txt(row[cl])
            if not LOT.fullmatch(lot):
                continue
            when = core_sources.to_datetime(row[ct])
            depth, dim = num(row[cd]), num(row[cdim])
            if when is None or depth is None or dim is None or depth <= 0 or dim <= 0:
                continue
            if not txt(row[cpal]):
                continue              # 조정품(재료번호 공백) 제외 — 본체와 같은 규칙
            _p, raw_shape, _e = core_products.split_recipe(cfg, txt(row[cc]))
            shape = raw_shape.replace("/", "-")
            w = uw.get(shape)
            if w is None:
                continue
            key = (lot, txt(row[ceq]), when)
            if key in merged:
                merged[key]["소비량"] += w
            else:
                merged[key] = {"lot": lot, "eq": txt(row[ceq]), "shape": shape,
                               "when": when, "seq": num(row[cs]), "소비량": w,
                               "depth": depth}

    by_lot = defaultdict(list)
    for s in sorted(merged.values(), key=lambda s: (s["lot"], s["when"], s["seq"] or 0)):
        by_lot[s["lot"]].append(s)

    out = {}
    ok_lots = 0
    for lot, group in by_lot.items():
        b = bat.get(lot)
        if not b:
            continue
        supplied = sum(q for _t, q in b)
        consumed = sum(s["소비량"] for s in group)
        short = (consumed - supplied) / supplied * 100 if supplied else None
        if short is None or not (SHORT_MIN <= short <= SHORT_MAX):
            continue
        ok_lots += 1
        q = deque(b)
        for s in group:
            need, when = s["소비량"], s["when"]
            wsum, got = 0.0, 0.0
            while need > 1e-9 and q:
                end, rem = q[0]
                if end > when:
                    break
                take = min(rem, need)
                wsum += (when - end).total_seconds() / 3600 * take
                got += take
                need -= take
                if rem - take <= 1e-9:
                    q.popleft()
                else:
                    q[0] = (end, rem - take)
            if got > 1e-9:
                out[(lot, s["eq"], when.strftime("%Y-%m-%d %H:%M:%S"))] = wsum / got
    return out, ok_lots


def main():
    ap = argparse.ArgumentParser(description="혼련물 대기시간 독립 재현 검증")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    h = {name: i for i, name in enumerate(data["shot_headers"])}
    actual = {(r[h["로트번호"]], r[h["설비코드"]], r[h["성형시각"]]): r[h["혼련물대기시간h"]]
              for r in data["shots"]}

    expected, ok_lots = recompute(cfg)
    checks = []

    # 1. 타 키 집합
    same = set(actual) == set(expected)
    checks.append(["타 키 집합 (로트+설비+시각)", "PASS" if same else "FAIL",
                   f"결과 {len(actual):,}, 재계산 {len(expected):,}"])

    # 2. 대기시간 값 일치
    bad = []
    for k, v in expected.items():
        a = actual.get(k)
        if a is None or abs(a - v) > 1e-3:
            bad.append((k, a, round(v, 4)))
    checks.append(["혼련물 대기시간 재현", "PASS" if not bad else "FAIL",
                   "전부 일치" if not bad else f"불일치 {len(bad)}건 {bad[:3]}"])

    # 3. 산출가능 로트 수
    scope_ok = data["scope"]["산출가능_로트"] == ok_lots
    checks.append(["산출가능 로트 수", "PASS" if scope_ok else "FAIL",
                   f"결과 {data['scope']['산출가능_로트']}, 재계산 {ok_lots}"])

    # 4. 재고 상한 초과 분리
    over = sum(1 for v in actual.values() if v > CAP)
    cap_ok = over == data["scope"].get(f"{CAP:g}h초과_타")
    checks.append([f"{CAP:g}h 초과 분리", "PASS" if cap_ok else "FAIL",
                   f"결과 {data['scope'].get(f'{CAP:g}h초과_타')}, 재계산 {over}"])

    # 5. 대기시간 음수 없음 (배출 전 투입은 불가능)
    neg = sum(1 for v in actual.values() if v < 0)
    checks.append(["대기시간 음수 없음", "PASS" if neg == 0 else "FAIL", f"음수 {neg}건"])

    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 일치" if overall else "불일치 확인 필요"])

    data["verification_headers"] = ["검증항목", "결과", "상세"]
    data["verification"] = checks
    Path(args.input_json).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False),
                                     encoding="utf-8")
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main()
