"""파연와 · 폐배토 물량 정리표(2024 · 2025 · 2026-12-09) — SAP MSEG(BI-Matrix 읽기) + 혼련 실적 DB(data/qm_mes_knead_usage.db 읽기).
① 파연와 원물 ② 파연와 분쇄품(공장별 입고 · 혼련 출고 · 혼련 DB 투입) ③ 폐배토(발생 · 이동 · 저장위치별 출고 · 혼련 DB 투입) ④ M-25FR 몫."""
import json, sqlite3, collections, os, sys, pandas as pd
sys.stdout.reconfigure(encoding="utf-8"); H = os.path.dirname(os.path.abspath(__file__)); Y = ["2024", "2025", "2026"]
mv = pd.read_csv(os.path.join(H, "mseg_by_bwart.csv"), dtype={"BWART": str, "YR": str})
def q(mat, bw): return {y: mv[(mv.MATNR == mat) & (mv.BWART == bw) & (mv.YR == y)].QTY.sum() / 1000 for y in Y}
def net(mat, a, b): x, z = q(mat, a), q(mat, b); return {y: x[y] - z[y] for y in Y}
# 혼련 DB 투입
c = sqlite3.connect("file:" + os.path.join(H, "..", "..", "..", "data", "qm_mes_knead_usage.db").replace("\\", "/") + "?mode=ro", uri=True)
kd = collections.Counter(); kp = collections.Counter()
for (j,) in c.execute("select data_json from rows"):
    d = json.loads(j); t = (d.get("LVL2_RCV_STRT_DT") or "")[:10]
    if not ("2024-01-01" <= t <= "2026-12-09"): continue
    code = d.get("USE_MTRL_CD") or ""; r = "파연와" if code.startswith("CREMGOC_4-") else ("폐배토" if code.startswith("CRECYCLE") else None)
    if r:
        w = float(d.get("ACTL_RST_QTY_WGT") or 0) / 1000; f = (d.get("EQP_NM") or "")[:2]
        kd[(r, f, t[:4])] += w
        if d.get("MTRL_QLT") == "M-25FR": kp[(r, f, t[:4])] += w
# 출고처(혼련 오더) · 저장위치
dest = pd.DataFrame(json.load(open(os.path.join(H, "recycle_issue_dest.json"), encoding="utf-8")))
dest["t"] = dest.QTY.astype(float) * (dest.BWART.eq("261") * 2 - 1) / 1000
dest["to"] = dest.OUT_MAT.map(lambda m: {"_2": "B7", "_6": "B6", "_5": "B5"}.get(str(m)[-2:], "그 밖"))
lg = pd.DataFrame(json.load(open(os.path.join(H, "crecycle_lgort.json"), encoding="utf-8")))
lg["t"] = lg.QTY.astype(float) / 1000
def dsum(mat, to, y): return dest[(dest.IN_MAT == mat) & (dest.to == to) & (dest.YR == y)].t.sum()
def L(bw, lgo, y, de=None):
    x = lg[(lg.BWART == bw) & (lg.LGORT == lgo) & (lg.YR == y)]
    if de is not None: x = x[x.DEST.fillna("") == de]
    return x.t.sum()
rows = []
def R(sec, item, vals, note=""): rows.append([sec, item] + [round(vals[y], 1) for y in Y] + [note])
# ① 원물
R("① 파연와 원물", "원물 입고 (RCBL · 개구창고) — 발생", {"2024": 1701.7, "2025": 2855.1, "2026": 1945.2}, "소성 · 불소성 · 공장 · 제품 구분 없음")
# ② 분쇄품
cred = {"2024": 247.8, "2025": 631.4, "2026": 757.9}
R("② 파연와 분쇄품", "소성 B1 DB파 분쇄품 생산입고", cred, "소성 쪽 재사용")
for f, mat in [("B6", "CREMGOC_4-_6"), ("B7", "CREMGOC_4-_2")]:
    R("② 파연와 분쇄품", f"불소성 {f} MgO-C파 분쇄품 생산입고", net(mat, "901", "902"))
    R("② 파연와 분쇄품", f"불소성 {f} 혼련 출고 (SAP)", {y: dsum(mat, f, y) for y in Y})
    R("② 파연와 분쇄품", f"불소성 {f} 혼련 투입 (혼련 DB)", {y: kd[("파연와", f, y)] for y in Y})
# ③ 폐배토
R("③ 폐배토", "발생 — 생산입고 (B6 TANK · 개구창고)", net("CRECYCLE", "901", "902"), "자재코드 하나")
R("③ 폐배토", "이동 — B6 TANK → B7 TANK", {y: L("311", "C202", y) for y in Y})
for f, code in [("B6", "_6"), ("B7", "_2")]:
    R("③ 폐배토", f"{f} 혼련 출고 (SAP)", {y: dsum("CRECYCLE", f, y) for y in Y})
    R("③ 폐배토", f"  └ 그중 B7 TANK 에서", {y: L("261", "C202", y, code) - L("262", "C202", y, code) for y in Y})
    R("③ 폐배토", f"  └ 그중 B6 TANK 에서", {y: L("261", "C602", y, code) - L("262", "C602", y, code) for y in Y})
    R("③ 폐배토", f"  └ 그중 개구창고에서", {y: L("261", "C103", y, code) - L("262", "C103", y, code) for y in Y})
    R("③ 폐배토", f"{f} 혼련 투입 (혼련 DB)", {y: kd[("폐배토", f, y)] for y in Y})
R("③ 폐배토", "B5 혼련 · 혼련품 없는 오더 출고", {y: dsum("CRECYCLE", "B5", y) + dsum("CRECYCLE", "그 밖", y) for y in Y}, "용도 미확인")
R("③ 폐배토", "출고 합계 (SAP)", net("CRECYCLE", "261", "262"))
# ④ M-25FR
mf = dest[dest.OUT_MAT.astype(str).str.startswith("MM-25FR_")]
for r, mat in [("파연와", None), ("폐배토", "CRECYCLE")]:
    for f in ["B6", "B7"]:
        sel = mf[(mf.to == f) & ((mf.IN_MAT == mat) if mat else mf.IN_MAT.str.startswith("CREMGOC"))]
        R("④ M-25FR 몫", f"{r} → M-25FR {f} 혼련 출고 (SAP)", {y: sel[sel.YR == y].t.sum() for y in Y})
        R("④ M-25FR 몫", f"{r} → M-25FR {f} 혼련 투입 (혼련 DB)", {y: kp[(r, f, y)] for y in Y})
T = pd.DataFrame(rows, columns=["구분", "항목"] + Y + ["비고"])
def md(x): return "| " + " | ".join(x.columns) + " |\n|" + "---|" * len(x.columns) + "\n" + "\n".join("| " + " | ".join("" if (isinstance(v, float) and v == 0) else (f"{v:,.1f}" if isinstance(v, float) else str(v)) for v in r) + " |" for r in x.values)
txt = "# 파연와 · 폐배토 물량 정리 (t) — 2024 · 2025 · 2026(12-09 까지)\n\n근거: SAP 자재 이동(MSEG · BI-Matrix 읽기 조회), 혼련 실적 DB(MES 혼련 사용자재). 빈칸 = 0.\n\n" + md(T) + "\n"
open(os.path.join(H, "..", "파연와_폐배토_물량_정리.md"), "w", encoding="utf-8").write(txt); print(T.to_string())
