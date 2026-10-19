"""Pallet No 표기 규칙 역공학 — 성형(G2) + 혼련(G1).

사용자 가설: 재료번호(Pallet No)가 연·월·일·순번을 담는다.
  예) F26G10GB01 → F26(2026년) G(7월) 10(10일) GB(?) 01(1번째 Pallet)

이 스크립트는 그 가설을 원본 전수로 검정한다. 추측을 쓰지 않고
Pallet No 에서 뽑은 날짜를 그 행의 실제 작업시각과 대조해 일치율을 센다.

혼련 Pallet No 로 먼저 확인된 것(중첩 로트 277건 표본, 100% 일치):
  M + YY + 월문자 + DD + 10 + 순번
  월문자는 I 를 건너뛴다 — A~H=1~8, J~M=9~12. (I 는 숫자 1 과 혼동되므로 제외)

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

# I 를 건너뛴 월 문자. 혼련 Pallet 277건으로 확인됨.
MONTH_SKIP_I = "ABCDEFGHJKLM"
# 비교용 — I 를 포함한 단순 순서
MONTH_PLAIN = "ABCDEFGHIJKL"


def txt(v) -> str:
    return "" if v is None else str(v).strip()


def decode(pid: str, letters: str):
    """Pallet No → (연, 월, 일, 꼬리). 해석 불가면 None."""
    m = re.fullmatch(r"([A-Z])(\d{2})([A-Z])(\d{2})(.*)", pid)
    if not m:
        return None
    _pre, yy, mo, dd, tail = m.groups()
    if mo not in letters:
        return None
    try:
        return 2000 + int(yy), letters.index(mo) + 1, int(dd), tail
    except ValueError:
        return None


def collect(cfg, schema_name: str, pallet_role: str, time_role: str, code_role: str):
    """원본 → [(PalletNo, 작업시각, 자재코드, 설비명)] 목록."""
    schema = core_config.load_schema(schema_name)
    tables = core_sources.load_source(core_config.source_files(cfg, schema_name), schema,
                                      log=lambda m: None)
    out = []
    for table in tables:
        c_pid = table.index(pallet_role)
        c_time = table.index(time_role)
        c_code = table.index(code_role)
        try:
            c_eq = table.index("equipment_name")
        except Exception:
            c_eq = table.index("equipment")
        for _er, row in table.iter_rows():
            pid = txt(row[c_pid])
            if not pid:
                continue
            when = core_sources.to_datetime(row[c_time])
            out.append((pid, when, txt(row[c_code]), txt(row[c_eq]),
                        Path(table.file).name))
    return out


def report(name, items, cfg, is_g2: bool):
    print(f"\n{'=' * 70}")
    print(f"=== {name} — Pallet No {len(items):,}건")
    print("=" * 70)

    # 1. 형태
    shapes = Counter()
    for pid, *_ in items:
        shapes[re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", pid))] += 1
    print("\n[형태] (A=영문, 9=숫자)")
    for pat, n in shapes.most_common(10):
        print(f"  {pat:<16} {n:>8,}  ({n / len(items) * 100:.1f}%)")

    # 2. 접두 문자 ↔ 제품
    print("\n[1번째 문자 ↔ 제품]")
    pre_prod = defaultdict(Counter)
    for pid, _w, code, _eq, _f in items:
        if not pid:
            continue
        if is_g2:
            product, _s, _e = core_products.split_recipe(cfg, code)
        else:
            product = core_products.product_of_knead(cfg, code) or ""
        pre_prod[pid[0]][product or "(미해석)"] += 1
    for pre, c in sorted(pre_prod.items()):
        tot = sum(c.values())
        inner = ", ".join(f"{k} {v:,}" for k, v in c.most_common(4))
        print(f"  {pre}: {tot:>8,}  →  {inner}")

    # 3. 날짜 해석 검정 — 두 가설 비교
    print("\n[날짜 검정] Pallet No 의 연·월·일 vs 그 행의 실제 작업시각")
    for label, letters in (("I 건너뜀 (A~H=1~8, J~M=9~12)", MONTH_SKIP_I),
                           ("I 포함 (A~L=1~12)", MONTH_PLAIN)):
        ok = bad = undecodable = 0
        off = Counter()
        for pid, when, *_ in items:
            if when is None:
                continue
            d = decode(pid, letters)
            if d is None:
                undecodable += 1
                continue
            y, mo, dd, _tail = d
            if (y, mo, dd) == (when.year, when.month, when.day):
                ok += 1
            else:
                bad += 1
                delta = (when.year - y) * 12 + (when.month - mo)
                off[delta] += 1
        total = ok + bad
        rate = ok / total * 100 if total else 0
        print(f"  {label}")
        print(f"    일치 {ok:,} / {total:,} ({rate:.2f}%) · 해석불가 {undecodable:,}")
        if bad:
            print(f"    월 차이 분포: {dict(off.most_common(5))}")

    # 4. 꼬리 구조
    print("\n[꼬리 구조] YY·월문자·DD 다음 부분")
    tails = Counter()
    for pid, when, *_ in items:
        d = decode(pid, MONTH_SKIP_I)
        if d:
            tails[d[3]] += 1
    tail_shapes = Counter()
    for t, n in tails.items():
        tail_shapes[re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", t))] += n
    for pat, n in tail_shapes.most_common(6):
        print(f"  {pat:<10} {n:>8,}")
    print(f"  꼬리 종류 {len(tails):,}개 · 상위: {[t for t, _ in tails.most_common(8)]}")

    # 5. 꼬리를 쪼개 각 부분이 무엇과 연동되는지
    print("\n[꼬리 분해] 설비·제품·순번 후보")
    seg_eq = defaultdict(Counter)
    seg_prod = defaultdict(Counter)
    nums = []
    for pid, when, code, eq, _f in items:
        d = decode(pid, MONTH_SKIP_I)
        if not d:
            continue
        tail = d[3]
        head2 = tail[:2]
        seg_eq[head2][eq] += 1
        if is_g2:
            product, _s, _e = core_products.split_recipe(cfg, code)
        else:
            product = core_products.product_of_knead(cfg, code) or ""
        seg_prod[head2][product or "(미해석)"] += 1
        m = re.search(r"(\d+)$", tail)
        if m:
            nums.append(int(m.group(1)))
    print(f"  꼬리 앞 2자리 종류 {len(seg_eq)}개")
    for seg, c in sorted(seg_eq.items(), key=lambda kv: -sum(kv[1].values()))[:8]:
        tot = sum(c.values())
        eqs = ", ".join(f"{k} {v:,}" for k, v in c.most_common(3))
        prods = ", ".join(f"{k} {v:,}" for k, v in seg_prod[seg].most_common(2))
        print(f"    {seg}: {tot:>8,} | 설비 {eqs} | 제품 {prods}")
    if nums:
        print(f"  말미 숫자: 최소 {min(nums)} · 최대 {max(nums)} · 종류 {len(set(nums))}")

    # 6. 같은 날짜 안에서 말미 숫자가 시각 순서와 맞는지
    print("\n[순번 검정] 같은 (제품, 날짜) 안에서 말미 숫자 ↔ 작업시각 순서")
    groups = defaultdict(list)
    for pid, when, code, eq, _f in items:
        d = decode(pid, MONTH_SKIP_I)
        if not d or when is None:
            continue
        m = re.search(r"(\d+)$", d[3])
        if not m:
            continue
        if is_g2:
            product, _s, _e = core_products.split_recipe(cfg, code)
        else:
            product = core_products.product_of_knead(cfg, code) or ""
        groups[(product, d[0], d[1], d[2])].append((int(m.group(1)), when, pid))
    mono = viol = single = 0
    examples = []
    for key, vals in groups.items():
        uniq = {}
        for seq, when, pid in vals:
            uniq.setdefault(seq, when)
        if len(uniq) < 2:
            single += 1
            continue
        order = [uniq[s] for s in sorted(uniq)]
        if all(order[i] <= order[i + 1] for i in range(len(order) - 1)):
            mono += 1
        else:
            viol += 1
            if len(examples) < 3:
                examples.append((key, sorted(uniq.items())[:5]))
    print(f"  시각 순서와 일치 {mono:,} 그룹 · 어긋남 {viol:,} · 단일순번 {single:,}")
    if examples:
        print("  어긋난 예:")
        for key, vals in examples:
            shown = ", ".join(f"{s}:{w.strftime('%m-%d %H:%M')}" for s, w in vals)
            print(f"    {key} → {shown}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    g2 = collect(cfg, "group2", "pallet", "time", "code")
    report("성형 모니터링 (G2) · 재료번호 Pallet No", g2, cfg, is_g2=True)

    g1 = collect(cfg, "group1", "pallet", "end", "material")
    report("혼련 (G1) · 혼련 Pallet No", g1, cfg, is_g2=False)

    # 두 체계 비교
    print(f"\n{'=' * 70}")
    print("=== G1 · G2 Pallet No 교차 확인")
    print("=" * 70)
    s1 = {p for p, *_ in g1}
    s2 = {p for p, *_ in g2}
    print(f"  G1 고유 {len(s1):,} · G2 고유 {len(s2):,} · 교집합 {len(s1 & s2):,}")
    print(f"  G1 접두: {Counter(p[0] for p in s1).most_common()}")
    print(f"  G2 접두: {Counter(p[0] for p in s2).most_common()}")


if __name__ == "__main__":
    main()
