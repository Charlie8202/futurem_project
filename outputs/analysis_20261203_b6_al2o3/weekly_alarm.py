"""주 단위 조기경보 사후 시뮬레이션 (2026-12-03 사용자 질문) — 「데이터가 실시간으로 들어오고 주 1회 분석했다면 언제 알아챌 수 있었나」.
규칙: 결과는 **검사일**에 생긴다(채취일이 아님). 매주 월요일 00:00 에 그 시점까지 검사가 끝난 시료만 본다.
기준선 = 2026-01-01 ~ 2026-07-31 검사분(재질 · 공장별 평균 · 표준편차). 이 기간은 상승 전이라 고정 기준으로 둔다.
감지 규칙(SPC 관례 · 미리 정한 값):
  R1 시료 1건이 기준 평균 + 3σ 초과
  R2 그 주 신규 시료 평균이 기준 평균 + 2σ/√n 초과(n ≥ 3)
  R3 규격 상한 이탈(판정 = 이탈)
  R4 연속 8개 시료가 기준 평균 위(Western Electric 규칙 2)
대상: B6 의 M-25FR · M-25G(+ 비교용 B7 · B5 M-25FR)."""
import json, sys, os, collections, statistics as st, datetime as dt
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project"
p = json.load(open(os.path.join(ROOT, "outputs", "run_20261201_172656", "product_inspection", "product_inspection.json"), encoding="utf-8"))
h = p["headers"]; ix = {k: i for i, k in enumerate(h)}


def d(s):
    try:
        return dt.datetime.fromisoformat(str(s)[:19])
    except ValueError:
        return None


S = []
for r in p["samples"]:
    v = r[ix["Al2O3"]]
    if not isinstance(v, (int, float)):
        continue
    t = d(r[ix["검사일"]]); c = d(r[ix["채취일"]])
    if t is None or t < dt.datetime(2026, 1, 1):
        continue
    S.append({"제품": r[ix["제품"]], "공장": r[ix["공장"]], "검사": t, "채취": c, "v": v, "판정": r[ix["Al2O3_판정"]],
              "로트": r[ix["로트번호"]] or "(미연결)", "의뢰": r[ix["의뢰번호"]]})
lag = [(s["검사"] - s["채취"]).days for s in S if s["채취"]]
print(f"Al2O3 시료 {len(S)} · 채취 → 검사 지연 중앙 {st.median(lag)}일 (P90 {sorted(lag)[len(lag) * 9 // 10]}일)")

BASE_END = dt.datetime(2026, 8, 1)
mondays = [dt.datetime(2026, 1, 5) + dt.timedelta(weeks=i) for i in range(48)]
mondays = [m for m in mondays if m <= dt.datetime(2026, 11, 30)]

for prod, plant in (("M-25FR", "B6"), ("M-25G", None), ("M-25FR", "B7"), ("M-25FR", "B5")):
    g = [s for s in S if s["제품"] == prod and (plant is None or s["공장"] == plant)]
    base = [s["v"] for s in g if s["검사"] < BASE_END]
    if len(base) < 5:
        print(f"\n[{prod} {plant or '전 공장'}] 기준선 시료 {len(base)} — 부족"); continue
    mu, sd = st.mean(base), st.stdev(base)
    print(f"\n[{prod} · {plant or '전 공장'}] 기준선(1~7월 검사) n={len(base)} 평균 {mu:.2f} σ {sd:.2f} · +3σ {mu + 3 * sd:.2f} · 규격 상한 예 {next((s for s in g), None) and ''}")
    first = {}
    seq = sorted(g, key=lambda s: s["검사"])
    for m in mondays:
        if m <= BASE_END:
            continue
        wk = [s for s in seq if m - dt.timedelta(days=7) <= s["검사"] < m]
        upto = [s for s in seq if s["검사"] < m]
        fired = []
        r1 = [s for s in wk if s["v"] > mu + 3 * sd]
        if r1: fired.append(f"R1 {len(r1)}건(최대 {max(s['v'] for s in r1):.2f}, {r1[0]['로트']})")
        if len(wk) >= 3 and st.mean(s["v"] for s in wk) > mu + 2 * sd / len(wk) ** 0.5:
            fired.append(f"R2 주평균 {st.mean(s['v'] for s in wk):.2f}(n{len(wk)})")
        r3 = [s for s in wk if s["판정"] == "이탈"]
        if r3: fired.append(f"R3 규격이탈 {len(r3)}건")
        tail = [s["v"] for s in upto if s["검사"] >= BASE_END][-8:]
        if len(tail) == 8 and all(v > mu for v in tail) and not any("R4" in x for x in first.values()):
            fired.append("R4 연속 8개 평균 위")
        if fired:
            for f in fired:
                k = f.split()[0]
                first.setdefault(k, f"{m:%m-%d} — {f}")
            print(f"  {m:%Y-%m-%d}(월) 신규 {len(wk):2d}건 → " + " · ".join(fired))
    print("  ▶ 규칙별 첫 경보:", first or "없음")
    # 그 첫 경보의 근거 시료가 언제 채취됐나
    if first:
        fm = min(dt.datetime.strptime("2026-" + v[:5], "%Y-%m-%d") for v in first.values())
        trig = [s for s in seq if fm - dt.timedelta(days=7) <= s["검사"] < fm and s["v"] > mu + 2 * sd]
        if trig:
            print(f"  ▶ 첫 경보 근거 시료 채취일: {min(s['채취'] for s in trig):%m-%d} ~ {max(s['채취'] for s in trig):%m-%d} · 로트 {sorted({s['로트'] for s in trig})}")
