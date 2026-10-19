"""성형 Pallet No 날짜 불일치 원인 규명.

전수 검정에서 성형(G2)은 65.9% 만 작업시각과 일치했다. 불일치 168,567건 중
162,130건이 '월 차이 0' — 연·월은 맞고 일(日)만 다르다.

가설
 A) Pallet No 는 '혼련물 생산일' 이고 성형일과 다를 수 있다 (대기시간만큼 차이)
 B) 야간 교대조가 날짜를 넘겨 기록한다 (00~06 시 작업분이 전날 날짜)
 C) 같은 Pallet 을 여러 날에 걸쳐 쓴다 (한 Pallet → 여러 성형일)

일 차이의 분포와 시각대를 보면 가른다.
읽기 전용.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tmp_pallet_rule as pr  # noqa: E402
from analysis_pipeline.core import config as core_config  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    g2 = pr.collect(cfg, "group2", "pallet", "time", "code")
    print(f"성형 Pallet No {len(g2):,}건\n")

    # 일 차이 분포
    diffs = Counter()
    hour_by_diff = defaultdict(Counter)
    pid_days = defaultdict(set)
    for pid, when, code, eq, _f in g2:
        d = pr.decode(pid, pr.MONTH_SKIP_I)
        if d is None or when is None:
            continue
        y, mo, dd, _tail = d
        try:
            pal_date = date(y, mo, dd)
        except ValueError:
            diffs["날짜불가"] += 1
            continue
        delta = (when.date() - pal_date).days
        diffs[delta] += 1
        hour_by_diff[delta][when.hour] += 1
        pid_days[pid].add(when.date())

    print("=" * 72)
    print("=== 일(日) 차이 분포 — 작업시각 − Pallet No 날짜")
    print("=" * 72)
    total = sum(v for k, v in diffs.items() if isinstance(k, int))
    for k in sorted((x for x in diffs if isinstance(x, int)))[:16]:
        v = diffs[k]
        bar = "#" * max(1, int(v / max(diffs.values()) * 50))
        print(f"  {k:>+4}일  {v:>8,}  ({v / total * 100:5.2f}%) {bar}")
    big = {k: v for k, v in diffs.items() if isinstance(k, int) and abs(k) > 15}
    if big:
        print(f"  |차이|>15일: {sum(big.values()):,}건")

    print("\n" + "=" * 72)
    print("=== 시각대 — 차이별로 몇 시에 작업했나")
    print("=" * 72)
    for delta in (0, 1, 2):
        hrs = hour_by_diff.get(delta)
        if not hrs:
            continue
        n = sum(hrs.values())
        print(f"\n  [{delta:+}일] {n:,}건")
        for block, lo, hi in (("00~06", 0, 6), ("06~12", 6, 12),
                              ("12~18", 12, 18), ("18~24", 18, 24)):
            c = sum(v for h, v in hrs.items() if lo <= h < hi)
            print(f"    {block}  {c:>8,}  ({c / n * 100:5.1f}%)")

    print("\n" + "=" * 72)
    print("=== 한 Pallet 이 몇 날에 쓰이나 (가설 C)")
    print("=" * 72)
    spread = Counter(len(v) for v in pid_days.values())
    print(f"  Pallet 고유 {len(pid_days):,}개")
    for k in sorted(spread)[:10]:
        print(f"    {k}일에 걸침: {spread[k]:>6,}개")
    multi = sum(v for k, v in spread.items() if k > 1)
    print(f"  2일 이상 걸친 Pallet: {multi:,}개 "
          f"({multi / len(pid_days) * 100:.1f}%)")

    print("\n" + "=" * 72)
    print("=== Pallet 날짜 = 그 Pallet 의 '첫 성형일' 인가 (가설 A·C 구분)")
    print("=" * 72)
    first_match = other = 0
    for pid, days in pid_days.items():
        d = pr.decode(pid, pr.MONTH_SKIP_I)
        if d is None:
            continue
        try:
            pal_date = date(d[0], d[1], d[2])
        except ValueError:
            continue
        if min(days) == pal_date:
            first_match += 1
        else:
            other += 1
    tot = first_match + other
    print(f"  Pallet 날짜 == 최초 성형일: {first_match:,} / {tot:,} "
          f"({first_match / max(tot, 1) * 100:.1f}%)")

    # 최초 성형일 기준으로 다시 검정
    print("\n  [재검정] '최초 성형일' 기준 일치율")
    off = Counter()
    for pid, days in pid_days.items():
        d = pr.decode(pid, pr.MONTH_SKIP_I)
        if d is None:
            continue
        try:
            pal_date = date(d[0], d[1], d[2])
        except ValueError:
            continue
        off[(min(days) - pal_date).days] += 1
    for k in sorted(off)[:8]:
        print(f"    {k:>+3}일: {off[k]:>6,}")

    print("\n" + "=" * 72)
    print("=== 꼬리 설비코드 ✕ 제품 — GA·GB·GC·GD 의 의미")
    print("=" * 72)
    seg = defaultdict(Counter)
    for pid, when, code, eq, _f in g2:
        d = pr.decode(pid, pr.MONTH_SKIP_I)
        if d:
            seg[d[3][:2]][eq] += 1
    for s in sorted(seg):
        tot = sum(seg[s].values())
        top = seg[s].most_common(1)[0]
        print(f"  {s}: {tot:>8,} → {top[0]} {top[1] / tot * 100:.2f}%")

    print("\n" + "=" * 72)
    print("=== 말미 순번이 '그 날 그 설비의 Pallet 순번' 인가")
    print("=" * 72)
    by_day_eq = defaultdict(set)
    for pid, when, code, eq, _f in g2:
        d = pr.decode(pid, pr.MONTH_SKIP_I)
        if d is None:
            continue
        m = re.search(r"(\d+)$", d[3])
        if m:
            by_day_eq[(d[0], d[1], d[2], d[3][:2])].add(int(m.group(1)))
    cont = gap = 0
    for key, nums in by_day_eq.items():
        s = sorted(nums)
        if s == list(range(1, len(s) + 1)):
            cont += 1
        else:
            gap += 1
    print(f"  (날짜, 설비) 그룹 {len(by_day_eq):,}개")
    print(f"    순번이 1부터 빈틈없이 연속: {cont:,} "
          f"({cont / len(by_day_eq) * 100:.1f}%)")
    print(f"    빈틈 있음: {gap:,}")
    counts = Counter(len(v) for v in by_day_eq.values())
    print(f"  하루 설비당 Pallet 수: 중앙 "
          f"{sorted(len(v) for v in by_day_eq.values())[len(by_day_eq) // 2]} · "
          f"최대 {max(len(v) for v in by_day_eq.values())}")


if __name__ == "__main__":
    main()
