"""규격 수정 전후 비교 — MES 규격 마스터 반영 영향 분석.

두 가지를 동시에 바꿨을 때의 영향을 센다. 따로 보면 중간 수치가 또 틀린다.
  ① MY-H53 규격 교체 (MES 마스터 기준, 2026-10-20 사용자 확인)
  ② 판정을 평균 → 최악값 기준으로 (MES 표본추출수 2 / 불량허용수 0 규칙)

MES 규격 마스터 (전 shape·배합 공용, Version 102 현행):
  M-25FR  부피비중 2.86~  기공율 1.0~4.0  압축강도 300~650  열간곡강도 120~210
          MgO 68.8~  T.C 16.2~  Al2O3 3.0~9.0  SiO2 ~1.2  CaO·Fe2O3 규격없음
  MY-H53  부피비중 2.88~  기공율 ~4.0      압축강도 350~
          MgO 68.8~  T.C 14.2~  열간곡강도·Al2O3·SiO2·CaO·Fe2O3 규격없음

읽기 전용. 파일을 쓰지 않고 stdout 요약만 낸다.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

# ── MES 마스터 (사용자 확인) ────────────────────────────────────────────
# None = 그 제품의 검사 항목이 아니거나 규격이 없다 → 판정하지 않는다.
MES_SPECS = {
    "M-25FR": {
        "소지비중_평균": {"min": 2.96, "max": 2.98},     # 중간 관문(성형검사)
        "부피비중_평균": {"min": 2.86, "max": None},
        "기공률_평균": {"min": 1.0, "max": 4.0},
        "압축강도_평균": {"min": 300, "max": 650},
        "열간곡강도_평균": {"min": 120, "max": 210},
        "제품_MgO_평균": {"min": 68.8, "max": None},
        "제품_TC_평균": {"min": 16.2, "max": None},
        "제품_Al2O3_평균": {"min": 3.0, "max": 9.0},
        "제품_SiO2_평균": {"min": None, "max": 1.2},
        "제품_CaO_평균": None,
        "제품_Fe2O3_평균": None,
    },
    "MY-H53": {
        "소지비중_평균": {"min": 2.98, "max": 3.02},
        "부피비중_평균": {"min": 2.88, "max": None},
        "기공률_평균": {"min": None, "max": 4.0},
        "압축강도_평균": {"min": 350, "max": None},
        "열간곡강도_평균": None,
        "제품_MgO_평균": {"min": 68.8, "max": None},
        "제품_TC_평균": {"min": 14.2, "max": None},
        "제품_Al2O3_평균": None,
        "제품_SiO2_평균": None,
        "제품_CaO_평균": None,
        "제품_Fe2O3_평균": None,
    },
}

# 최악값 판정에 쓸 열. 물성 3개는 min/max 가 Dataset 에 보존돼 있다.
# 화학성분·소지비중은 평균만 있어 최악값 판정이 불가하다(아래 보고에서 따로 센다).
WORST_COLS = {
    "부피비중_평균": ("부피비중_최소", "부피비중_최대"),
    "기공률_평균": ("기공률_최소", "기공률_최대"),
    "압축강도_평균": ("압축강도_최소", "압축강도_최대"),
}

CORE = ["부피비중_평균", "기공률_평균", "압축강도_평균"]
AUX = ["열간곡강도_평균", "제품_MgO_평균", "제품_TC_평균",
       "제품_Al2O3_평균", "제품_SiO2_평균"]


def num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def verdict(value, sp):
    """단일 값 판정. sp 가 None 이면 '규격없음'."""
    if sp is None:
        return "규격없음"
    v = num(value)
    if v is None:
        return "미상"
    lo, hi = sp.get("min"), sp.get("max")
    if lo is not None and v < lo:
        return "이탈"
    if hi is not None and v > hi:
        return "이탈"
    return "적합"


def verdict_worst(row, field, sp, h):
    """최악값 판정 — 규격 방향에 맞는 쪽을 본다.

    min 규격은 최소값이, max 규격은 최대값이 최악이다. 둘 다 있으면 양쪽을 본다.
    min/max 열이 없는 지표(화학성분 등)는 평균으로 판정한다.
    """
    if sp is None:
        return "규격없음", "규격없음"
    cols = WORST_COLS.get(field)
    if not cols:
        v = verdict(row[h[field]] if field in h else None, sp)
        return v, "평균만"
    c_lo, c_hi = cols
    lo_v = num(row[h[c_lo]]) if c_lo in h else None
    hi_v = num(row[h[c_hi]]) if c_hi in h else None
    if lo_v is None and hi_v is None:
        return "미상", "값없음"
    lo, hi = sp.get("min"), sp.get("max")
    if lo is not None and lo_v is not None and lo_v < lo:
        return "이탈", f"최소 {lo_v:g} < {lo:g}"
    if hi is not None and hi_v is not None and hi_v > hi:
        return "이탈", f"최대 {hi_v:g} > {hi:g}"
    return "적합", "최악값 기준"


def load(run_dir):
    p = Path(run_dir) / "dataset" / "analysis_dataset.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    h = {n: i for i, n in enumerate(d["dataset_headers"])}
    return d["dataset"], h


def judge_lot(row, h, specs, fields, worst):
    """로트 하나의 묶음 판정 → (판정가능, 이탈, 이탈상세)."""
    judged = False
    devs = []
    for fd in fields:
        sp = specs.get(fd, "MISSING")
        if sp == "MISSING":          # 제품 규격표에 없는 항목
            continue
        if worst:
            v, why = verdict_worst(row, fd, sp, h)
        else:
            v, why = verdict(row[h[fd]] if fd in h else None, sp), "평균"
        if v in ("적합", "이탈"):
            judged = True
        if v == "이탈":
            devs.append((fd, why))
    return judged, bool(devs), devs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default=None, help="기본: outputs/current.txt")
    args = parser.parse_args()
    run = args.run or Path("outputs/current.txt").read_text(encoding="utf-8").strip()

    rows, h = load(run)
    old_specs = json.loads(Path("analysis_pipeline/quality_specs.json").read_text(encoding="utf-8"))

    def old_for(product):
        """현재 코드의 규격 결정 방식 — by_product 로 덮어쓴 공통 specs."""
        s = dict(old_specs["specs"])
        s.update(old_specs.get("by_product", {}).get(product, {}))
        return s

    fields = CORE + AUX
    print(f"run: {run}")
    print(f"행 {len(rows):,}개\n")

    # 통계제외 제품은 뺀다 (화면 기본값과 같게)
    live = [r for r in rows if r[h["통계제외"]] != "Y"]
    print(f"통계제외 제외 후 {len(live):,}행\n")

    # ── 1. 전체 요약: 현재 → 수정 후
    print("=" * 74)
    print("=== 최종 규격(핵심 3 + 보조 5) 판정 — 전후 비교")
    print("=" * 74)
    table = []
    for label, use_mes, use_worst in (
            ("현재 (공통규격 · 평균판정)", False, False),
            ("① 규격만 교체 (MES · 평균판정)", True, False),
            ("①+② 규격+최악값 (MES 규칙)", True, True)):
        agg = Counter()
        per_prod = defaultdict(Counter)
        for r in live:
            product = r[h["제품"]]
            specs = MES_SPECS.get(product, {}) if use_mes else old_for(product)
            judged, dev, _ = judge_lot(r, h, specs, fields, use_worst)
            key = "이탈" if dev else ("적합" if judged else "미상")
            agg[key] += 1
            per_prod[product][key] += 1
        table.append((label, agg, per_prod))
        tot = agg["적합"] + agg["이탈"]
        rate = agg["적합"] / tot * 100 if tot else 0
        print(f"\n  {label}")
        print(f"    적합 {agg['적합']:,} · 이탈 {agg['이탈']:,} · 미상 {agg['미상']:,}"
              f"   → 적합률 {rate:.1f}% (판정대상 {tot:,})")
        for p in sorted(per_prod):
            a = per_prod[p]
            t = a["적합"] + a["이탈"]
            rr = a["적합"] / t * 100 if t else 0
            print(f"      {p:<10} 적합 {a['적합']:>4,} · 이탈 {a['이탈']:>3,} · "
                  f"미상 {a['미상']:>4,}  → {rr:.1f}% ({t:,})")

    # ── 2. 판정이 바뀐 로트
    print("\n" + "=" * 74)
    print("=== 판정이 바뀐 (로트, shape) — 현재 vs ①+②")
    print("=" * 74)
    changes = Counter()
    flip_rows = []
    for r in live:
        product = r[h["제품"]]
        o_j, o_d, _ = judge_lot(r, h, old_for(product), fields, False)
        n_j, n_d, n_devs = judge_lot(r, h, MES_SPECS.get(product, {}), fields, True)
        o = "이탈" if o_d else ("적합" if o_j else "미상")
        n = "이탈" if n_d else ("적합" if n_j else "미상")
        if o != n:
            changes[(o, n)] += 1
            flip_rows.append((r[h["로트번호"]], product, r[h["표준shape"]], o, n, n_devs))
    for (o, n), c in sorted(changes.items(), key=lambda kv: -kv[1]):
        print(f"  {o} → {n}: {c:,}건")
    print(f"  합계 {sum(changes.values()):,}건 변경")

    newly = [x for x in flip_rows if x[4] == "이탈" and x[3] == "적합"]
    print(f"\n  [새로 이탈로 바뀐 {len(newly):,}건] 원인 분포:")
    why = Counter()
    for _lot, _p, _s, _o, _n, devs in newly:
        for fd, reason in devs:
            why[fd] += 1
    for fd, c in why.most_common():
        print(f"    {fd:<18} {c:,}건")
    print("\n  예시 10건:")
    for lot, p, s, o, n, devs in newly[:10]:
        d = "; ".join(f"{fd}({why_})" for fd, why_ in devs)
        print(f"    {lot} {p:<8} {s:<8} {o}→{n}  {d}")

    cleared = [x for x in flip_rows if x[3] == "이탈" and x[4] == "적합"]
    print(f"\n  [이탈에서 적합으로 바뀐 {len(cleared):,}건] 예시 10건:")
    for lot, p, s, o, n, _devs in cleared[:10]:
        print(f"    {lot} {p:<8} {s:<8} {o}→{n}")

    # ── 3. 지표별 이탈 건수 전후
    print("\n" + "=" * 74)
    print("=== 지표별 이탈 건수 — 전후")
    print("=" * 74)
    print(f"  {'지표':<20}{'현재':>8}{'①규격':>8}{'①+②':>8}   비고")
    for fd in fields:
        counts = []
        for use_mes, use_worst in ((False, False), (True, False), (True, True)):
            c = 0
            for r in live:
                product = r[h["제품"]]
                specs = MES_SPECS.get(product, {}) if use_mes else old_for(product)
                sp = specs.get(fd, "MISSING")
                if sp == "MISSING":
                    continue
                if use_worst:
                    v, _ = verdict_worst(r, fd, sp, h)
                else:
                    v = verdict(r[h[fd]] if fd in h else None, sp)
                if v == "이탈":
                    c += 1
            counts.append(c)
        note = ""
        if WORST_COLS.get(fd):
            note = "최악값 판정 가능"
        n_none = sum(1 for p, s in MES_SPECS.items() if s.get(fd) is None)
        if n_none:
            note += f" · {n_none}개 제품 규격없음"
        print(f"  {fd:<20}{counts[0]:>8,}{counts[1]:>8,}{counts[2]:>8,}   {note}")

    # ── 4. 평균으로 가려졌던 이탈 (②의 순효과)
    print("\n" + "=" * 74)
    print("=== ② 최악값 판정의 순효과 — 평균으로 가려졌던 개별 이탈")
    print("=" * 74)
    for fd, (c_lo, c_hi) in WORST_COLS.items():
        hidden = []
        for r in live:
            product = r[h["제품"]]
            sp = MES_SPECS.get(product, {}).get(fd)
            if sp is None:
                continue
            v_mean = verdict(r[h[fd]], sp)
            v_worst, why = verdict_worst(r, fd, sp, h)
            if v_mean == "적합" and v_worst == "이탈":
                hidden.append((r[h["로트번호"]], product, why))
        print(f"\n  {fd}: {len(hidden):,}건이 평균으로는 적합인데 개별값은 이탈")
        for lot, p, why in hidden[:6]:
            print(f"    {lot} {p:<8} {why}")

    # ── 5. 중간 관문(소지비중) — 평균만 있어 최악값 판정 불가
    print("\n" + "=" * 74)
    print("=== 중간 관문 소지비중 — 규격 교체 영향")
    print("=" * 74)
    for use_mes in (False, True):
        c = Counter()
        for r in live:
            product = r[h["제품"]]
            specs = MES_SPECS.get(product, {}) if use_mes else old_for(product)
            sp = specs.get("소지비중_평균")
            c[verdict(r[h["소지비중_평균"]], sp)] += 1
        tot = c["적합"] + c["이탈"]
        lab = "MES" if use_mes else "현재"
        print(f"  {lab:<6} 적합 {c['적합']:,} · 이탈 {c['이탈']:,} · 미상 {c['미상']:,}"
              f"  → 적합률 {c['적합'] / tot * 100 if tot else 0:.1f}%")
    print("\n  주: 소지비중은 Dataset 에 평균만 있어 최악값 판정이 불가하다.")
    print("      MES 는 표본추출수 2 · 불량허용수 0 이므로 개별값 판정이 맞다 —")
    print("      G3 원본에서 min/max 를 추가 집계해야 한다(별도 작업).")


if __name__ == "__main__":
    main()
