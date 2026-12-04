"""B6 #2 Al2O3 상승 — 성형 이전 공정 점검 (2026-12-03 사용자 요청).
가정: 생산공정 어딘가에 문제. 원료 · 계량 · 혼련 · 공장에서 데이터로 볼 수 있는 것을 본다.
A. Al2O3 수지 — TAL_P(금속 Al) 2.4~2.6% 가 산화되면 Al2O3 약 4.5~4.9%(×1.889) → 제품 Al2O3 5% 대의 대부분이 금속 Al 에서 온다.
   제품 Al2O3 가 +1~4%p 오르려면 금속 Al 이 +0.5~2%p 더 들어가야 한다(계량 설정 대비 실투입 이상 후보).
B. 1c 사용자재: 설정(평량세팅) vs 실투입(사용자재 수량) — TAL_P 등 계량 편차 · 혼련 배치 조건(시간 · 온도 · 전류) · 원료 Lot.
C. 같은 시기 B6 다른 혼련기(#1 · #3) 제품도 올랐는가."""
import json, sys, glob, os, collections, statistics as st
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project"
EX = os.path.join(ROOT, "outputs", "_drm_extract")
OUT = os.path.join(ROOT, "outputs", "analysis_20261203_b6_al2o3")
f2 = lambda x: (float(x) if isinstance(x, (int, float)) or (isinstance(x, str) and x.replace(".", "", 1).replace("-", "", 1).isdigit()) else None)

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
            batches[cur] = {"설비": str(r[12]).replace("B6 혼련 ", "").replace(" LAEIS", ""), "재질": r[3], "시작": str(r[8]), "총중량": f2(r[6]),
                            "총혼련": f2(r[37]), "혼련물온도": f2(r[38]), "전류": f2(r[40]), "바인더온도": f2(r[13]),
                            "lots": set(), "set": collections.defaultdict(float), "use": collections.defaultdict(float), "matlot": collections.defaultdict(set)}
        if cur is None:
            continue
        b = batches[cur]
        if r[43]:
            b["lots"].add(str(r[43]).strip())
        c = str(r[26]); s_, u_ = f2(r[27]), f2(r[29])
        if s_ is not None: b["set"][c] += s_
        if u_ is not None: b["use"][c] += u_
        for li in (45,):
            if r[li]: b["matlot"][c].add(str(r[li]))

B = [b for b in batches.values() if b["시작"] >= "2026-01-01"]
# 로트 → Al2O3
p = json.load(open(os.path.join(ROOT, "outputs", "run_20261201_172656", "product_inspection", "product_inspection.json"), encoding="utf-8"))
h = p["headers"]; ix = {k: i for i, k in enumerate(h)}
al = collections.defaultdict(list)
for r in p["samples"]:
    if isinstance(r[ix["Al2O3"]], (int, float)) and r[ix["로트번호"]]:
        al[r[ix["로트번호"]]].append(r[ix["Al2O3"]])

def period(t):
    return "①1~8월중" if t < "2026-08-25" else ("②8/25~10/28" if t < "2026-10-29" else "③10/29~")

# ---- A. 금속 Al(TAL_P) 설정 vs 실투입 · 비율
print("=== B. TAL_P(금속 Al) 계량 — 설정 대비 실투입(%) · 배치 중 실투입 비율(%) — 혼련기 · 기간별")
for eq in ("#1", "#2", "#3"):
    for per in ("①1~8월중", "②8/25~10/28", "③10/29~"):
        bs = [b for b in B if b["설비"] == eq and period(b["시작"]) == per and b["use"].get("TAL_P")]
        if not bs: continue
        dev = [(b["use"]["TAL_P"] / b["set"]["TAL_P"] - 1) * 100 for b in bs if b["set"].get("TAL_P")]
        shr = [b["use"]["TAL_P"] / (sum(b["use"].values()) or 1) * 100 for b in bs]
        print(f"  {eq} {per}: 배치 {len(bs):5d} · 설정대비 중앙 {st.median(dev):+.2f}% (P5 {sorted(dev)[len(dev)//20]:+.1f} · P95 {sorted(dev)[len(dev)*19//20]:+.1f}) · 비율 중앙 {st.median(shr):.2f}%")

# 전 원료 계량 편차 — #2 기간 ② vs ①
print("\n=== B. #2 원료별 계량 편차(실투입/설정−1, 중앙 %) · ① vs ② 기간")
codes = collections.Counter(c for b in B if b["설비"] == "#2" for c in b["use"])
for c, _ in codes.most_common(14):
    o = []
    for per in ("①1~8월중", "②8/25~10/28", "③10/29~"):
        v = [(b["use"][c] / b["set"][c] - 1) * 100 for b in B if b["설비"] == "#2" and period(b["시작"]) == per and b["set"].get(c) and c in b["use"]]
        o.append(f"{per[:2]} {st.median(v):+.2f}%(n{len(v)})" if v else f"{per[:2]} -")
    print(f"  {c:16s}", " · ".join(o))

# ---- 혼련 조건 #2 기간별(M-25FR)
print("\n=== B. #2 M-25FR 혼련 조건(배치 중앙) 기간별")
for per in ("①1~8월중", "②8/25~10/28", "③10/29~"):
    bs = [b for b in B if b["설비"] == "#2" and b["재질"] == "M-25FR" and period(b["시작"]) == per]
    def g(k):
        v = [b[k] for b in bs if b[k] is not None and b[k] > 0]
        return f"{st.median(v):.1f}(n{len(v)})" if v else "기록없음"
    print(f"  {per}: 배치 {len(bs)} · 총중량 {g('총중량')} · 총혼련 {g('총혼련')} · 혼련물온도 {g('혼련물온도')} · 전류 {g('전류')} · 바인더온도 {g('바인더온도')}")

# ---- 원료 Lot: TAL_P · TMGAL_P · 흑연 Lot 이 ② 기간에 바뀌었나
print("\n=== B. #2 원료 Lot(사용자재 Lot No) — 기간별 상위")
for c in ("TAL_P", "TMGAL_P", "CGRP98_100-_6", "TKRM-328", "TB4C"):
    for per in ("①1~8월중", "②8/25~10/28", "③10/29~"):
        cnt = collections.Counter(l for b in B if b["설비"] == "#2" and period(b["시작"]) == per for l in b["matlot"].get(c, ()))
        if cnt: print(f"  {c:14s} {per}: Lot {len(cnt)}종 · 상위 {cnt.most_common(3)}")

# ---- C. B6 혼련기별 제품 Al2O3 (M-25FR · M-25F) 기간별
print("\n=== C. B6 혼련기별 M-25FR · M-25F 로트 Al2O3(로트 평균의 중앙) 기간별")
lot_eq = collections.defaultdict(set); lot_first = {}; lot_mat = {}
for b in B:
    for l in b["lots"]:
        lot_eq[l].add(b["설비"]); lot_first[l] = min(lot_first.get(l, "9"), b["시작"]); lot_mat[l] = b["재질"]
for mat in ("M-25FR", "M-25F", "M-26F"):
    for eq in ("#1", "#2", "#3"):
        line = []
        for per in ("①1~8월중", "②8/25~10/28", "③10/29~"):
            v = [st.mean(al[l]) for l in lot_eq if lot_eq[l] == {eq} and lot_mat[l] == mat and period(lot_first[l]) == per and al.get(l)]
            line.append(f"{per[:2]} {st.median(v):.2f}(로트{len(v)})" if v else f"{per[:2]} -")
        print(f"  {mat:7s} {eq}:", " · ".join(line))
