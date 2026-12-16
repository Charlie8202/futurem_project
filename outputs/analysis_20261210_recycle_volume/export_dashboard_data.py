"""대시보드 「재생원료 수불」 1단계 — SAP 조회 결과(sap/gen_month.json · use_month.json)를 정적 JSON 으로 낸다. 소성 B1 제외. 수집 자동화 없음(2단계에서 승인 뒤).
출력: outputs/recycle_ledger/recycle_ledger.json — long 형태 행 [원료, 항목, 공장, 제품, 기간, t]."""
import json, os, sys, datetime, pandas as pd
sys.stdout.reconfigure(encoding="utf-8"); H = os.path.dirname(os.path.abspath(__file__)); S = os.path.join(H, "sap")
OUT = os.path.join(H, "..", "recycle_ledger"); os.makedirs(OUT, exist_ok=True)
g = pd.DataFrame(json.load(open(os.path.join(S, "gen_month.json"), encoding="utf-8"))); g["t"] = g.QTY.astype(float) / 1000
u = pd.DataFrame(json.load(open(os.path.join(S, "use_month.json"), encoding="utf-8"))); u["t"] = u.QTY.astype(float) * (u.BWART.eq("261") * 2 - 1) / 1000
rows = []
for mat, r, f in [("CREMGOC_4-_6", "파연와", "B6"), ("CREMGOC_4-_2", "파연와", "B7"), ("CRECYCLE", "폐배토", "B6 TANK (B6 · B7 공용)")]:
    x = g[g.MATNR == mat]; s = x[x.BWART == "901"].groupby("P").t.sum().sub(x[x.BWART == "902"].groupby("P").t.sum(), fill_value=0)
    rows += [[r, "생산입고", f, "", p, round(v, 3)] for p, v in s.items()]
x = g[g.MATNR == "RCBL"]; s = x[x.BWART == "917"].groupby("P").t.sum()
rows += [["파연와", "원물 입고(참고)", "공장 구분 없음", "", p, round(v, 3)] for p, v in s.items()]
u["원료"] = u.IN_MAT.map(lambda m: "폐배토" if m == "CRECYCLE" else "파연와")
u["공장"] = u.OUT_MAT.astype(str).map(lambda m: {"_2": "B7", "_6": "B6"}.get(m[-2:], "용도 미확인"))
u["제품"] = u.OUT_MAT.astype(str).map(lambda m: m[1:].rsplit("_", 1)[0] if m.startswith("M") and m[-2:] in ("_2", "_6") else "용도 미확인")
for (r, f, q, p), v in u.groupby(["원료", "공장", "제품", "P"]).t.sum().items():
    rows.append([r, "혼련 출고", f, q, p, round(v, 3)])
doc = {"title": "재생원료 수불 — SAP 기준 (소성 B1 제외)", "source": "SAP 자재 이동 MSEG · MKPF (BI-Matrix 읽기 조회)",
       "as_of": "2026-12-15", "built": datetime.datetime.now().isoformat(timespec="seconds"),
       "period_note": "기간 = YYYYMM(2023-01 ~ 2026-12 월별, 12-16 다시 받음 · 연간 합계와 kg 까지 같음)",
       "notes": ["생산입고 = 다시 쓰려고 분쇄 · 생산한 양(901 − 902)이며 발생량이 아니다.",
                 "혼련 출고 = 혼련 생산오더 출고(261 − 262). 공장 · 제품 = 그 오더의 혼련품 코드(_6 = B6 · _2 = B7).",
                 "용도 미확인 = B5 혼련 · 혼련품 입고 없는 오더.",
                 "혼련 DB(MES 혼련 실적) 투입량은 SAP 출고보다 대개 4 ~ 5% 적다 — 이 화면은 SAP 기준이다.",
                 "폐배토 생산입고는 B6 TANK 한 곳으로 잡힌다(출처에는 B7 혼련품도 있다).",
                 "마감 전 달은 숫자가 바뀔 수 있다. 1단계는 손 조회 결과이며 자동 갱신이 없다."],
       "headers": ["원료", "항목", "공장", "제품", "기간", "t"], "rows": rows}
p = os.path.join(OUT, "recycle_ledger.json"); json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(p, len(rows))
