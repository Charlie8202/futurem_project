"""B6 혼련기 #2 → 로트 → 사용자재 · 제품검사 Al2O3 (2026-12-03 사용자 요청) — 배치 묶음 고침:
1c 원본은 한 배치의 첫 행에만 혼련시작시각이 있고 이어지는 사용자재 행은 빈칸 → 앞 행 값을 이어 받는다(SEQ 연속 · 같은 설비 · 같은 자재코드 · 같은 로트)."""
import json, sys, glob, os, collections, statistics as st
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project"
EX = os.path.join(ROOT, "outputs", "_drm_extract")
OUT = os.path.join(ROOT, "outputs", "analysis_20261203_b6_al2o3"); os.makedirs(OUT, exist_ok=True)
TARGET = "260921P0019"
AL = ("TAL_P", "TMGAL_P")

batches = {}
for f in sorted(glob.glob(os.path.join(EX, "1c_혼련_사용자재_B6_*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    R = [r["value"] if isinstance(r, dict) else r for r in d["rows"]]
    cur = None
    for r in R[1:]:
        if len(r) < 46 or r[1] != "혼련":
            continue
        if r[8]:
            cur = (str(r[12]), str(r[8]))
            batches[cur] = {"설비": str(r[12]).replace("B6 혼련 ", "").replace(" LAEIS", ""), "재질": r[3], "시작": str(r[8]),
                            "월": str(r[8])[:7], "lots": set(), "mat": collections.defaultdict(float)}
        if cur is None:
            continue
        b = batches[cur]
        if r[43]:
            b["lots"].add(str(r[43]).strip())
        try:
            b["mat"][str(r[26])] += float(r[29] or 0)
        except (TypeError, ValueError):
            pass


def share(b, codes):
    t = sum(b["mat"].values()) or 1
    return sum(w for c, w in b["mat"].items() if c in codes) / t * 100


B = [b for b in batches.values() if b["시작"] >= "2026-01-01"]
print("B6 2026 배치", len(B), "| 설비:", collections.Counter(b["설비"] for b in B))
tb = [b for b in B if TARGET in b["lots"]]
print(f"\n=== {TARGET}: 배치 {len(tb)} · 설비 {collections.Counter(b['설비'] for b in tb)} · 혼련 {min(b['시작'] for b in tb)} ~ {max(b['시작'] for b in tb)}")
tot = collections.defaultdict(float)
for b in tb:
    for c, w in b["mat"].items():
        tot[c] += w
s = sum(tot.values())
print("  사용자재 중량비:", ", ".join(f"{c} {w / s * 100:.2f}%" for c, w in sorted(tot.items(), key=lambda x: -x[1])[:16]))
print("  TAL_P+TMGAL_P 배치별:", sorted(round(share(b, AL), 2) for b in tb))

# 같은 #2 의 재질별 · 월별 Al계 첨가재 비율
mixer = sorted({b["설비"] for b in tb})
print(f"\n=== 혼련기 {mixer} 재질별 배치 · Al계 첨가재(TAL_P+TMGAL_P) 중량비 월 중앙")
for mat, n in collections.Counter(b["재질"] for b in B if b["설비"] in mixer).most_common():
    m = collections.defaultdict(list)
    for b in B:
        if b["설비"] in mixer and b["재질"] == mat:
            m[b["월"]].append(share(b, AL))
    print(f"  {mat:7s} 배치 {n:5d}:", " ".join(f"{k[5:]}월 {st.median(v):.2f}" for k, v in sorted(m.items())))

# M-25G 로트별 비교(같은 #2)
print("\n=== #2 의 M-25G 로트별 Al계 첨가재 · 그 로트의 제품검사 Al2O3")
p = json.load(open(os.path.join(ROOT, "outputs", "run_20261201_172656", "product_inspection", "product_inspection.json"), encoding="utf-8"))
h = p["headers"]; ix = {k: i for i, k in enumerate(h)}
al_by_lot = collections.defaultdict(list)
for r in p["samples"]:
    if isinstance(r[ix["Al2O3"]], (int, float)) and r[ix["로트번호"]]:
        al_by_lot[r[ix["로트번호"]]].append(r[ix["Al2O3"]])
lot_b = collections.defaultdict(list)
for b in B:
    if b["설비"] in mixer:
        for l in b["lots"]:
            lot_b[l].append(b)
rows = []
for l, bs in lot_b.items():
    mat = collections.Counter(b["재질"] for b in bs).most_common(1)[0][0]
    a = al_by_lot.get(l, [])
    rows.append({"로트": l, "재질": mat, "배치": len(bs), "첫혼련": min(b["시작"] for b in bs)[:10],
                 "Al계첨가재%": round(st.median(share(b, AL) for b in bs), 2),
                 "Al2O3_n": len(a), "Al2O3_평균": round(st.mean(a), 2) if a else None, "Al2O3_최대": max(a) if a else None})
for x in sorted([x for x in rows if x["재질"] == "M-25G"], key=lambda x: x["첫혼련"]):
    print("  ", x)
json.dump(rows, open(os.path.join(OUT, "mixer2_lots.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)

# 재질별 · 월별 Al2O3(같은 #2 로트) + Al계 첨가재 월 중앙
print("\n=== #2 로트들의 제품검사 Al2O3 월별(시료 평균) · 재질별")
mon = collections.defaultdict(list)
lot_mat = {x["로트"]: x["재질"] for x in rows}
lot_first = {x["로트"]: x["첫혼련"][:7] for x in rows}
samp = []
for r in p["samples"]:
    l = r[ix["로트번호"]]
    if l in lot_mat and isinstance(r[ix["Al2O3"]], (int, float)):
        samp.append((lot_mat[l], str(r[ix["채취일"]])[:7], r[ix["Al2O3"]], l))
for mat in ("M-25FR", "M-25F", "M-26F", "M-25G", "M-26R", "M-26G"):
    m = collections.defaultdict(list)
    for mt, mo, v, l in samp:
        if mt == mat:
            m[mo].append(v)
    if m:
        print(f"  {mat:7s}:", " ".join(f"{k[5:]}월 {st.mean(v):.2f}(n{len(v)})" for k, v in sorted(m.items())))
# 상관: 로트 단위 Al계 첨가재 vs Al2O3
pairs = [(x["Al계첨가재%"], x["Al2O3_평균"], x["재질"]) for x in rows if x["Al2O3_평균"] is not None]
for mat in ("M-25FR", "M-25F", "M-26F", "M-25G"):
    v = [(a, b) for a, b, m in pairs if m == mat]
    if len(v) >= 5 and len({a for a, _ in v}) > 1:
        xa = [a for a, _ in v]; yb = [b for _, b in v]
        mx, my = st.mean(xa), st.mean(yb)
        cov = sum((a - mx) * (b - my) for a, b in v); vx = sum((a - mx) ** 2 for a in xa); vy = sum((b - my) ** 2 for b in yb)
        print(f"  {mat}: 로트 {len(v)} · Al계 첨가재 ↔ Al2O3 r = {cov / (vx * vy) ** 0.5:+.2f} · 첨가재 범위 {min(xa):.2f}~{max(xa):.2f}")
