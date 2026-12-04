"""M-25FR · B7 · 2025-01-01 ~ 2026-11-22 로트 단위 — 부피비중 하락 · 압축강도 원인 탐색(2026-12-01 사용자 승인).
방법: LOG 45 와 같게 부분상관(통제: 표준shape · 배합 · 바인더유형 — 범주는 그룹 평균을 빼는 방식). 순위(Spearman) 로도 같은지 본다.
결과는 저장소 outputs/analysis_20261201_bulk_density/ 에 새 파일로. 원본 · Dataset 은 읽기만."""
import sys, os, json, warnings
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project"
sys.path.insert(0, os.path.join(ROOT, "dashboard"))
import numpy as np
import pandas as pd
import data_access as da

r = da.load_dataset()
df = r[0] if isinstance(r, tuple) else r
s = df[(df["제품"] == "M-25FR") & (df["공장"] == "B7")
       & (df["_생산시각"] >= "2025-01-01") & (df["_생산시각"] < "2026-11-23")].copy()
s = s[s["부피비중_평균"].notna()].copy()
s["월"] = s["_생산시각"].dt.to_period("M").astype(str)
s["시간(월)"] = (s["_생산시각"] - s["_생산시각"].min()).dt.days / 30.44
print("로트", len(s), "기간", s["_생산시각"].min().date(), "~", s["_생산시각"].max().date())

TARGETS = ["부피비중_평균", "압축강도_평균", "기공률_평균"]
CANDS = {
    "성형": ["소지비중_평균", "소지부피_평균", "고압측정_평균", "진공도_평균", "성형시간_평균", "충진깊이_평균", "상대충진", "성형치수_평균"],
    "혼련": ["Mixer모터전류_평균", "혼련물온도_평균", "총혼련시간_평균초", "바인더온도_평균", "바인더온도2_평균",
           "원료투입_소요시간_평균", "액상투입_소요시간_평균", "혼련전용수량합계", "이액형_배치비율"],
    "혼련물입도": ["혼련입도_3.35mm이상_평균", "혼련입도_2.80mm이상_평균", "혼련입도_1.00mm이상_평균",
              "혼련입도_0.300mm이하_평균", "혼련입도_0.075mm이하_평균"],
    "원료(BOM 비율)": ["원료_CFMG_5-3mm_비율", "원료_CFMG_3-1mm_비율", "원료_CFMG_1mm이하_비율", "원료_CFMG_미분_비율",
                  "원료_CFMR_5-3mm_비율", "원료_CFMR_3-1mm_비율", "원료_CFMR_1mm이하_비율", "원료_CFMR_미분_비율",
                  "원료_CFMH_5-3mm_비율", "원료_CFMH_3-1mm_비율", "원료_CFMH_1mm이하_비율", "원료_CFMH_미분_비율",
                  "원료_흑연_비율", "원료_재생MgO_비율", "원료_파연와_비율", "원료_폐배토_비율", "원료_산화방지제_비율"],
    "원료 물성(추정 연결)": ["원료_부피비중_가중", "원료_기공율_가중", "원료_흡수율_가중", "원료_MgO_가중", "원료_SiO2_가중", "원료_CaO_가중"],
    "원료 실투입(CFMG)": ["원료실투입_CFMG_부피비중", "원료실투입_CFMG_기공율", "원료실투입_CFMG_MgO", "원료실투입_CFMG_SiO2"],
    "건조": ["건조시간_평균", "건조로_피크_평균", "건조로_전체_평균"],
    "제품 화학": ["제품_MgO_평균", "제품_TC_평균", "제품_SiO2_평균", "제품_CaO_평균", "제품_Al2O3_평균", "제품_Fe2O3_평균"],
    "환경": ["공장온도_종합", "공장습도_종합"],
    "시간": ["시간(월)"],
}
CTRL = ["표준shape", "배합", "바인더유형"]


def demean(frame, cols, by):
    out = frame[cols].astype(float).copy()
    for g in by:
        out = out - out.groupby(frame[g].fillna("(빈칸)")).transform("mean")
        out = out + frame[cols].astype(float).mean()
    return out


def pcorr(x, y, frame, by, method="pearson"):
    d = frame[[x, y] + by].dropna(subset=[x, y])
    if len(d) < 40:
        return None, len(d)
    # 그룹이 1개 로트뿐이면 demean 하면 0 — 2개 이상 있는 그룹만 남긴다
    for g in by:
        d = d[d.groupby(g)[x].transform("size") >= 2]
    if len(d) < 40:
        return None, len(d)
    r_ = demean(d, [x, y], by)
    if method == "spearman":
        r_ = r_.rank()
    return float(r_[x].corr(r_[y])), len(d)


rows = []
for grp, cols in CANDS.items():
    for c in cols:
        if c not in s.columns:
            continue
        for t in TARGETS:
            raw = s[[c, t]].dropna()
            r0 = float(raw[c].corr(raw[t])) if len(raw) >= 40 else None
            rp, n = pcorr(c, t, s, CTRL)
            rs, _ = pcorr(c, t, s, CTRL, "spearman")
            rows.append({"묶음": grp, "변수": c, "대상": t, "n": n, "단순r": r0, "부분r": rp, "부분순위r": rs})
res = pd.DataFrame(rows)

# 시간 흐름과 함께 움직이는가 — 통제 후 변수 ↔ 시간
trend = []
for grp, cols in CANDS.items():
    for c in cols:
        if c in s.columns and c != "시간(월)":
            rp, n = pcorr(c, "시간(월)", s, CTRL)
            trend.append({"묶음": grp, "변수": c, "시간과 부분r": rp, "n": n})
trend = pd.DataFrame(trend)

# 배합 13 만(가장 많은 배합 · 같은 배합 안 하락 확인용)
s13 = s[(s["배합"] == "13") & (s["바인더유형"] == "일액형")]
rows13 = []
for grp, cols in CANDS.items():
    for c in cols:
        if c in s13.columns:
            rp, n = pcorr(c, "부피비중_평균", s13, ["표준shape"])
            rows13.append({"묶음": grp, "변수": c, "부피비중과 부분r(배합13·일액형, shape 통제)": rp, "n": n})
res13 = pd.DataFrame(rows13)

# 월별 중앙값(부피비중 · 소지비중 · 핵심 후보)
mon = s.groupby("월").agg(로트=("로트번호", "size"), 부피비중=("부피비중_평균", "median"), 소지비중=("소지비중_평균", "median"),
                         기공률=("기공률_평균", "median"), 압축강도=("압축강도_평균", "median"))

out = os.path.join(ROOT, "outputs", "analysis_20261201_bulk_density")
os.makedirs(out, exist_ok=True)
with pd.ExcelWriter(os.path.join(out, "부피비중_상관분석_M-25FR_B7_2025-2026.xlsx")) as w:
    res.to_excel(w, sheet_name="대상별_상관", index=False)
    trend.to_excel(w, sheet_name="변수_시간추세", index=False)
    res13.to_excel(w, sheet_name="배합13_일액형", index=False)
    mon.to_excel(w, sheet_name="월별_중앙값")
res.to_json(os.path.join(out, "result.json"), force_ascii=False, orient="records")

pd.set_option("display.width", 250)
for t in TARGETS:
    x = res[(res["대상"] == t) & res["부분r"].notna()].copy()
    x["abs"] = x["부분r"].abs()
    print(f"\n=== {t} — 부분상관 |r| 상위 12 (통제: shape · 배합 · 바인더) ===")
    print(x.sort_values("abs", ascending=False).head(12)[["묶음", "변수", "n", "단순r", "부분r", "부분순위r"]].round(2).to_string(index=False))
print("\n=== 시간(월)과 함께 움직이는 변수 |r| 상위 12 ===")
tt = trend[trend["시간과 부분r"].notna()].copy(); tt["abs"] = tt["시간과 부분r"].abs()
print(tt.sort_values("abs", ascending=False).head(12)[["묶음", "변수", "n", "시간과 부분r"]].round(2).to_string(index=False))
print("\n=== 배합 13 · 일액형 안 부피비중과 |r| 상위 10 ===")
z = res13[res13.iloc[:, 2].notna()].copy(); z["abs"] = z.iloc[:, 2].abs()
print(z.sort_values("abs", ascending=False).head(10).round(2).to_string(index=False))
print("\n월별"); print(mon.round(3).to_string())
