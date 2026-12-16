"""SAP 기준 표(사용자 결정 12-16) — 입고 · 출고 모두 SAP, 원물 입고 · 혼련 DB 는 표에서 빼고 주석만. 소성 B1 제외.
2023 ~ 2025 연간 · 2026 월별(SAP 12-15 조회). 재료: sap/gen_period.json · sap/use_period.json."""
import json, os, sys, pandas as pd
sys.stdout.reconfigure(encoding="utf-8"); H = os.path.dirname(os.path.abspath(__file__)); S = os.path.join(H, "sap")
g = pd.DataFrame(json.load(open(os.path.join(S, "gen_period.json"), encoding="utf-8"))); g["t"] = g.QTY.astype(float) / 1000
u = pd.DataFrame(json.load(open(os.path.join(S, "use_period.json"), encoding="utf-8"))); u["t"] = u.QTY.astype(float) * (u.BWART.eq("261") * 2 - 1) / 1000
u["원료"] = u.IN_MAT.map(lambda m: "폐배토" if m == "CRECYCLE" else "파연와")
u["공장"] = u.OUT_MAT.astype(str).map(lambda m: {"_2": "B7", "_6": "B6"}.get(m[-2:], "용도 미확인"))
u["제품"] = u.OUT_MAT.astype(str).map(lambda m: m[1:].rsplit("_", 1)[0] if m.startswith("M") and m[-2:] in ("_2", "_6") else "용도 미확인")
P = sorted(set(g.P) | set(u.P)); lab = {p: (p if len(p) == 4 else f"{int(p[4:])}월") for p in P}
def gen(mat):
    x = g[g.MATNR.astype(str).str.startswith(mat)]
    return x[x.BWART == "901"].groupby("P").t.sum().sub(x[x.BWART == "902"].groupby("P").t.sum(), fill_value=0)
def use(r, f): return u[(u.원료 == r) & (u.공장 == f)].groupby("P").t.sum()
rows = []
def R(a, b, s): rows.append([a, b] + [round(float(s.get(p, 0)), 1) for p in P])
for f, sfx in [("B6", "_6"), ("B7", "_2")]: R("파연와", f"분쇄품 생산입고 {f}", gen("CREMGOC_4-" + sfx))
for f in ["B6", "B7", "용도 미확인"]: R("파연와", f"혼련 출고 {f}", use("파연와", f))
R("폐배토", "생산입고 B6 TANK (B6 · B7 공용)", gen("CRECYCLE"))
for f in ["B6", "B7", "용도 미확인"]: R("폐배토", f"혼련 출고 {f}", use("폐배토", f))
T = pd.DataFrame(rows, columns=["원료", "항목"] + [lab[p] for p in P])
T = T[(T.iloc[:, 2:] != 0).any(axis=1)]
# 제품별은 2026 월별만(사용자 결정 12-16)
PM = [p for p in P if len(p) == 6]; prod = []
for r in ["파연와", "폐배토"]:
    for f in ["B6", "B7"]:
        x = u[(u.원료 == r) & (u.공장 == f) & (u.P.isin(PM))]; top = x.groupby("제품").t.sum().sort_values(ascending=False)
        keep = [q for q in top.index if top[q] >= 20][:6]
        for q in keep: s = x[x.제품 == q].groupby("P").t.sum(); prod.append([r, f, q] + [round(float(s.get(p, 0)), 1) for p in PM] + [round(float(s.sum()), 1)])
        s = x[~x.제품.isin(keep)].groupby("P").t.sum(); prod.append([r, f, "그 밖"] + [round(float(s.get(p, 0)), 1) for p in PM] + [round(float(s.sum()), 1)])
TP = pd.DataFrame(prod, columns=["원료", "공장", "제품"] + [lab[p] for p in PM] + ["합계"])
def md(x): return "| " + " | ".join(x.columns) + " |\n|" + "---|" * len(x.columns) + "\n" + "\n".join("| " + " | ".join("–" if (isinstance(v, float) and v == 0) else (f"{v:,.1f}" if isinstance(v, float) else str(v)) for v in r) + " |" for r in x.values)
note = ("\n주석\n- 모두 SAP 자재 이동(입고 901 − 902 · 혼련 출고 261 − 262). 2026 은 12-15 조회.\n"
        "- 생산입고 = 다시 쓰려고 분쇄 · 생산한 양이며 발생량이 아니다. 파연와 원물 입고(공장 · 소성 구분 없음)는 2023 2,370.8 · 2024 1,701.7 · 2025 2,855.1 · 2026 1,945.2 t(12-15).\n"
        "- 혼련 DB(MES 혼련 실적) 투입량은 SAP 출고보다 대개 4 ~ 5% 적다 — 공정 분석에만 쓴다.\n"
        "- 공장 = 출고가 간 혼련 오더의 혼련품 코드(_6 = B6, _2 = B7). 용도 미확인 = B5 혼련 · 혼련품 입고 없는 오더. 소성 B1 제외.\n")
open(os.path.join(H, "파연와_폐배토_SAP기준표.md"), "w", encoding="utf-8").write("# 파연와 · 폐배토 — SAP 기준 (t) · 2023 ~ 2025 연간 · 2026 월별\n\n## 공장별\n\n" + md(T) + "\n\n## 제품별 혼련 출고 — 2026 월별\n\n" + md(TP) + "\n" + note)
pd.set_option("display.width", 300); print(T.to_string()); print(TP.to_string())
r26 = g[(g.MATNR == "RCBL") & (g.P.str.startswith("2026"))].t.sum(); print("RCBL 2026", round(r26, 1))
