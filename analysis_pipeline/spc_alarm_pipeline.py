"""3σ 조기경보(2026-12-14 사용자 승인 · LOG 86 설계) — 제품검사 시료 단위 산출물 → run/alarm/spc_alarm.json.

설계(근거 outputs/_c3pre_sigma/review_365.py · 사후 시뮬레이션과 같은 규칙):
- 대상: 2026 로트 수 상위 10 재질(TOP) × 공장(미상 제외) × 제품검사 규격 항목(ITEMS — 소지비중 제외). 「단위」 = (재질 · 공장 · 항목).
- 점: 의뢰(의뢰번호 + 자재코드) 하나 = 그 의뢰 시료(1·2차)의 측정값 평균. 날 = 의뢰 시료 검사일 중 늦은 날.
  그 항목 판정이 「적합」 · 「이탈」 인 시료만(규격 있는 것). 규격 = 의뢰 안 하한 최댓값 · 상한 최솟값. 방향 = 시료 중 처음 이탈 방향.
- 기준선: 판정일 전 BASE_DAYS(365)일(판정일 자체는 빠짐)의 점 · 최소 MIN_BASE(20)점 · 평균 μ · 표준편차 σ(n−1).
- 경보선(쪽마다 규격 여유 d = (μ − 하한)/σ · (상한 − μ)/σ): d ≥ 3 → 3σ · 2 ≤ d < 3 → 2σ · d < 2 → 경보 2σ + 주의 0.7·d σ.
  규격 없는 쪽 = 3σ. 판정 R1 만 — 점 하나가 선 밖. 「경보」 = 경보선 밖 · 「주의」 = 주의선 밖 · 경보선 안.
- 묶음: 같은 단위 · 같은 방향 7일 안 반복은 하나(마지막 울린 날에서 7일). 묶음 등급 = 안에 경보가 있으면 경보.
- 이후 42일: 묶음 시작 뒤 1 ~ 42일 안 같은 단위 · 같은 방향 규격 이탈 점이 나왔나. 42일이 다 안 지난 것 = 「관찰 중」.
- 이탈 가능성 %: 판정 기준일 직전 365일 안에 시작해 42일이 다 지난 묶음 중 같은 등급 × 항목의 이후 이탈 비율(근거 < 10 이면 등급 ×
  물성/화학). 평소 기준 % = 같은 기간 아무 판정일 · 쪽(규격 있는 쪽)에서 다음 42일 안 같은 방향 이탈 비율(같은 항목, 근거 < 10 이면 물성/화학).
- R3(규격 이탈) 목록 = 공장 미상 포함 · 대상 재질 · 항목의 이탈 의뢰 전부(묶지 않음).
원본 값을 바꾸지 않는다 — 점 평균은 판정용 파생값이고 시료 값은 product_inspection.json 그대로.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOP = ["M-25FR", "M-25F", "MY-G10R", "MY-G3", "MY-G9", "M-24", "MY-H54", "M-25G", "MY-G6", "M-25R"]
ITEMS = ["부피비중", "기공률", "압축강도", "열간곡강도", "MgO", "T.C", "Al2O3", "SiO2"]
CHEM = {"MgO", "T.C", "Al2O3", "SiO2"}
BASE_DAYS, MIN_BASE, LEAD, MERGE_DAYS, MIN_RATE_N = 365, 20, 42, 7, 10
CHART_FROM = "2025-01-01"   # 관리도 점을 싣는 시작(화면용 — 판정 · 성적은 전 기간)
SCORE_FROM = "2026-01-01"   # 사후 성적(R3 사건 대비)을 세는 시작
EVENT_GAP = 28              # R3 사건 = 직전 28일 안 같은 단위 이탈이 없던 이탈 날


def lines(dist):
    """규격 여유 d → (경보선, 주의선) σ 배수. 주의선 None = 주의 없음. d 없음(규격 없는 쪽) = 3σ."""
    if dist is None or (isinstance(dist, float) and math.isnan(dist)) or dist >= 3:
        return 3.0, None
    if dist >= 2:
        return 2.0, None
    return 2.0, max(0.7 * dist, 0.0)


def _day(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s)[:19]).date()
    except ValueError:
        return None


def _num(v):
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def points(pi):
    """제품검사 산출물 → {단위: [점]}(공장 미상 제외) · 미상 점 목록. 점 = dict(의뢰번호 · 자재코드 · day · v · lo · hi · dir · bad · n)."""
    H = {h: i for i, h in enumerate(pi["headers"])}
    groups = defaultdict(list)
    for r in pi["samples"]:
        prod = r[H["제품"]]
        if prod not in TOP:
            continue
        d = _day(r[H["검사일"]])
        if d is None:
            continue
        for it in ITEMS:
            vd = r[H[f"{it}_판정"]]
            v = _num(r[H[it]])
            if vd not in ("적합", "이탈") or v is None:
                continue
            lo, hi = _num(r[H[f"{it}_하한"]]), _num(r[H[f"{it}_상한"]])
            dr = -1 if lo is not None and v < lo else 1 if hi is not None and v > hi else 0
            groups[(prod, it, r[H["의뢰번호"]], r[H["자재코드"]])].append((r[H["공장"]], d, v, lo, hi, dr, vd == "이탈"))
    units, unknown = defaultdict(list), []
    for (prod, it, req, mat), rs in groups.items():
        los = [x[3] for x in rs if x[3] is not None]
        his = [x[4] for x in rs if x[4] is not None]
        drs = [x[5] for x in rs if x[5] != 0]
        p = {"의뢰번호": req, "자재코드": mat, "day": max(x[1] for x in rs), "v": sum(x[2] for x in rs) / len(rs),
             "lo": max(los) if los else None, "hi": min(his) if his else None,
             "dir": drs[0] if drs else 0, "bad": any(x[6] for x in rs), "n": len(rs)}
        plant = rs[0][0]
        if plant == "미상":
            unknown.append((prod, it, p))
        else:
            units[(prod, plant, it)].append(p)
    for k in units:
        units[k].sort(key=lambda p: (p["day"], p["의뢰번호"], p["자재코드"]))
    return units, unknown


def judge_unit(pts):
    """한 단위의 판정일마다 기준선 · 선 · 울림. 반환 [(day, mu, sd, nbase, [점 판정])] — 점 판정 = (점, z, d_lo, d_hi, 등급, 방향)."""
    days = sorted({p["day"] for p in pts})
    by_day = defaultdict(list)
    for p in pts:
        by_day[p["day"]].append(p)
    out = []
    # 기준선은 판정일 전 BASE_DAYS 일 — 앞에서부터 미는 창(합 · 제곱합 대신 창 안 값을 다시 더해 정확히)
    window, wi = [], 0
    ordered = sorted(pts, key=lambda p: p["day"])
    for dday in days:
        start = dday - timedelta(days=BASE_DAYS)
        while wi < len(ordered) and ordered[wi]["day"] < dday:
            window.append(ordered[wi]); wi += 1
        window = [p for p in window if p["day"] >= start]
        n = len(window)
        if n < MIN_BASE:
            out.append((dday, None, None, n, []))
            continue
        vs = [p["v"] for p in window]
        mu = sum(vs) / n
        sd = math.sqrt(sum((v - mu) ** 2 for v in vs) / (n - 1))
        if not sd:
            out.append((dday, mu, sd, n, []))
            continue
        res = []
        for p in by_day[dday]:
            d_lo = (mu - p["lo"]) / sd if p["lo"] is not None else None
            d_hi = (p["hi"] - mu) / sd if p["hi"] is not None else None
            z = (p["v"] - mu) / sd
            grade, drn = None, 0
            for side, dist, zz in ((-1, d_lo, -z), (1, d_hi, z)):
                al, ca = lines(dist)
                if zz > al:
                    grade, drn = "경보", side
                elif ca is not None and zz > ca and grade is None:
                    grade, drn = "주의", side
            res.append((p, z, d_lo, d_hi, grade, drn))
        out.append((dday, mu, sd, n, res))
    return out


def episodes(judged):
    """울림 → 묶음(같은 방향 · 마지막 울린 날에서 MERGE_DAYS 일 안 = 하나). 묶음 첫 울림의 점을 대표로 둔다."""
    raw = []
    for dday, mu, sd, n, res in judged:
        for p, z, d_lo, d_hi, grade, drn in res:
            if grade:
                raw.append((dday, drn, grade, p, z, mu, sd, n, d_lo, d_hi))
    raw.sort(key=lambda r: (r[0], r[1], r[2] != "경보", r[3]["의뢰번호"], r[3]["자재코드"]))
    eps = []
    for dday, drn, grade, p, z, mu, sd, n, d_lo, d_hi in raw:
        prev = next((e for e in reversed(eps) if e["dir"] == drn and 0 <= (dday - e["last"]).days <= MERGE_DAYS), None)
        if prev:
            prev["last"] = dday
            prev["울림수"] += 1
            if grade == "경보":
                prev["grade"] = "경보"
            continue
        eps.append({"day": dday, "last": dday, "dir": drn, "grade": grade, "first_grade": grade, "p": p, "z": z,
                    "mu": mu, "sd": sd, "nbase": n, "d_lo": d_lo, "d_hi": d_hi, "울림수": 1})
    return eps


def _r(x, k=4):
    return None if x is None else round(x, k)


def build(pi, asof=None):
    units, unknown = points(pi)
    all_days = [p["day"] for ps in units.values() for p in ps] + [p["day"] for _a, _b, p in unknown]
    asof = asof or max(all_days)
    nxt = asof + timedelta(days=1)
    rate_from = asof - timedelta(days=BASE_DAYS)
    alarms, unit_rows, chart, base_obs = [], [], [], []
    score = Counter()
    for (prod, plant, it), pts in sorted(units.items()):
        judged = judge_unit(pts)
        eps = episodes(judged)
        bad_pts = [p for p in pts if p["dir"] != 0]
        for e in eps:
            end = e["day"] + timedelta(days=LEAD)
            after = [p for p in bad_pts if e["day"] < p["day"] <= end and p["dir"] == e["dir"]]
            e["after"] = bool(after)
            e["after_first"] = min(p["day"] for p in after).isoformat() if after else ""
            e["closed"] = end <= asof
        # 평소 기준(판정일 · 쪽마다 다음 42일 안 같은 방향 이탈) — 기준선이 선 판정일만
        for dday, mu, sd, n, res in judged:
            if mu is None or not sd:
                continue
            today = [p for p in pts if p["day"] == dday]
            fut = [p for p in bad_pts if dday < p["day"] <= dday + timedelta(days=LEAD)]
            for drn, has in ((-1, any(p["lo"] is not None for p in today)), (1, any(p["hi"] is not None for p in today))):
                if has:
                    base_obs.append((it, dday, dday + timedelta(days=LEAD) <= asof, any(p["dir"] == drn for p in fut)))
        # 지금 상태(다음 판정일 기준선)
        win = [p for p in pts if nxt - timedelta(days=BASE_DAYS) <= p["day"] < nxt]
        last = pts[-1]
        u = {"제품": prod, "공장": plant, "항목": it, "기준선_점수": len(win), "점수_전체": len(pts),
             "마지막_점": last["day"].isoformat(), "상태": "감시" if len(win) >= MIN_BASE else "기준선 부족"}
        if len(win) >= MIN_BASE:
            vs = [p["v"] for p in win]
            mu = sum(vs) / len(vs)
            sd = math.sqrt(sum((v - mu) ** 2 for v in vs) / (len(vs) - 1))
            lo, hi = last["lo"], last["hi"]
            d_lo = (mu - lo) / sd if lo is not None and sd else None
            d_hi = (hi - mu) / sd if hi is not None and sd else None
            u.update({"μ": _r(mu), "σ": _r(sd), "하한": lo, "상한": hi, "d_하": _r(d_lo, 3), "d_상": _r(d_hi, 3),
                      "경보선_하": _r(mu - lines(d_lo)[0] * sd), "경보선_상": _r(mu + lines(d_hi)[0] * sd),
                      "주의선_하": _r(mu - lines(d_lo)[1] * sd) if lines(d_lo)[1] is not None else None,
                      "주의선_상": _r(mu + lines(d_hi)[1] * sd) if lines(d_hi)[1] is not None else None})
        unit_rows.append(u)
        for e in eps:
            p = e["p"]
            al_lo, ca_lo = lines(e["d_lo"])
            al_hi, ca_hi = lines(e["d_hi"])
            alarms.append({
                "시작일": e["day"].isoformat(), "마지막_울림": e["last"].isoformat(), "제품": prod, "공장": plant, "항목": it,
                "구분": "화학" if it in CHEM else "물성", "방향": "하" if e["dir"] < 0 else "상", "등급": e["grade"],
                "첫_등급": e["first_grade"], "울림수": e["울림수"], "의뢰번호": p["의뢰번호"], "자재코드": p["자재코드"],
                "값": _r(p["v"]), "z": _r(e["z"], 3), "μ": _r(e["mu"]), "σ": _r(e["sd"]), "기준선_점수": e["nbase"],
                "하한": p["lo"], "상한": p["hi"], "d": _r(e["d_lo"] if e["dir"] < 0 else e["d_hi"], 3),
                "경보선": _r(e["mu"] - al_lo * e["sd"]) if e["dir"] < 0 else _r(e["mu"] + al_hi * e["sd"]),
                "주의선": (_r(e["mu"] - ca_lo * e["sd"]) if ca_lo is not None else None) if e["dir"] < 0
                         else (_r(e["mu"] + ca_hi * e["sd"]) if ca_hi is not None else None),
                "울린_점_규격이탈": "Y" if p["dir"] == e["dir"] else "",
                "이후42일_이탈": ("Y" if e["after"] else "N") if e["closed"] or e["after"] else "관찰 중",
                "이후_첫_이탈일": e["after_first"]})
        # 관리도 점
        jd = {dday: (mu, sd, n) for dday, mu, sd, n, _res in judged}
        # 점마다 판정 등급(묶음 전 울림 — 경보 · 주의 · 빈칸). 묶음 첫 점은 alarms 의 (시작일 · 의뢰번호 · 자재코드)
        pt_grade = {(dday, q["의뢰번호"], q["자재코드"]): g for dday, _mu, _sd, _n, res in judged
                    for q, _z, _a, _b, g, _drn in res if g}
        for p in pts:
            if p["day"].isoformat() < CHART_FROM:
                continue
            mu, sd, n = jd[p["day"]]
            row = {"제품": prod, "공장": plant, "항목": it, "day": p["day"].isoformat(), "의뢰번호": p["의뢰번호"],
                   "자재코드": p["자재코드"], "값": _r(p["v"]), "시료수": p["n"], "하한": p["lo"], "상한": p["hi"],
                   "규격이탈": "Y" if p["bad"] else "",
                   # 평균(점 위치)이 규격 밖인가 — 「규격이탈」 = 시료(1·2차) 하나라도 이탈. 평균은 안인데 시료 하나만 이탈인 점이 있다
                   "평균_규격이탈": "Y" if p["dir"] != 0 and ((p["lo"] is not None and p["v"] < p["lo"]) or
                                                           (p["hi"] is not None and p["v"] > p["hi"])) else "",
                   "울림": pt_grade.get((p["day"], p["의뢰번호"], p["자재코드"]), ""), "기준선_점수": n}
            if mu is not None and sd:
                d_lo = (mu - p["lo"]) / sd if p["lo"] is not None else None
                d_hi = (p["hi"] - mu) / sd if p["hi"] is not None else None
                row.update({"μ": _r(mu), "경보선_하": _r(mu - lines(d_lo)[0] * sd), "경보선_상": _r(mu + lines(d_hi)[0] * sd),
                            "주의선_하": _r(mu - lines(d_lo)[1] * sd) if lines(d_lo)[1] is not None else None,
                            "주의선_상": _r(mu + lines(d_hi)[1] * sd) if lines(d_hi)[1] is not None else None})
            chart.append(row)
        # 사후 성적(R3 사건 대비) — review_365 ② 와 같은 셈
        # 성적 기간 안 울림만 센다(review_365 와 같음 — 판정일 = 2026 날짜)
        rings = [(dday, drn) for dday, _mu, _sd, _n, res in judged for _p, _z, _a, _b, g, drn in res
                 if g and dday.isoformat() >= SCORE_FROM]
        bad_days = sorted({p["day"] for p in pts if p["bad"]})
        for dday in bad_days:
            if dday.isoformat() < SCORE_FROM:
                continue
            if any(dday - timedelta(days=EVENT_GAP) <= b < dday for b in bad_days):
                continue
            edr = next((p["dir"] for p in pts if p["day"] == dday and p["bad"]), 0)
            score["R3_사건"] += 1
            pre = any(1 <= (dday - rd).days <= LEAD and (edr == 0 or rdr == edr) for rd, rdr in rings)
            same = any(rd == dday for rd, _ in rings)
            score["조기" if pre else "동시" if same else "못잡음"] += 1
    # 이탈 가능성 % · 평소 기준 %
    closed = [a for a in alarms if a["이후42일_이탈"] in ("Y", "N") and a["시작일"] >= rate_from.isoformat()
              and date.fromisoformat(a["시작일"]) + timedelta(days=LEAD) <= asof]
    rate_tab = {}
    for key_of in (lambda a: (a["등급"], a["항목"]), lambda a: (a["등급"], a["구분"])):
        for a in closed:
            k = key_of(a)
            n, y = rate_tab.get(k, (0, 0))
            rate_tab[k] = (n + 1, y + (a["이후42일_이탈"] == "Y"))
    base_tab = {}
    for it, dday, done, hit in base_obs:
        if not done or dday < rate_from:
            continue
        for k in (it, "화학" if it in CHEM else "물성"):
            n, y = base_tab.get(k, (0, 0))
            base_tab[k] = (n + 1, y + hit)
    for a in alarms:
        n, y = rate_tab.get((a["등급"], a["항목"]), (0, 0))
        basis = f"{a['등급']} × {a['항목']}"
        if n < MIN_RATE_N:
            n, y = rate_tab.get((a["등급"], a["구분"]), (0, 0))
            basis = f"{a['등급']} × {a['구분']}"
        a.update({"이탈가능성_%": round(100 * y / n) if n else None, "가능성_근거n": n, "가능성_기준": basis})
        n, y = base_tab.get(a["항목"], (0, 0))
        basis = a["항목"]
        if n < MIN_RATE_N:
            n, y = base_tab.get(a["구분"], (0, 0))
            basis = a["구분"]
        a.update({"평소_%": round(100 * y / n) if n else None, "평소_근거n": n, "평소_기준": basis})
    alarms.sort(key=lambda a: (a["시작일"], a["제품"], a["공장"], a["항목"], a["방향"]), reverse=True)
    # R3 규격 이탈 목록(공장 미상 포함)
    r3 = []
    for (prod, plant, it), pts in units.items():
        r3 += [(prod, plant, it, p) for p in pts if p["bad"]]
    r3 += [(prod, "미상", it, p) for prod, it, p in unknown if p["bad"]]
    r3_rows = [{"day": p["day"].isoformat(), "제품": prod, "공장": plant, "항목": it, "의뢰번호": p["의뢰번호"],
                "자재코드": p["자재코드"], "값": _r(p["v"]), "하한": p["lo"], "상한": p["hi"],
                "방향": "하" if p["dir"] < 0 else "상" if p["dir"] > 0 else ""}
               for prod, plant, it, p in r3]
    r3_rows.sort(key=lambda r: (r["day"], r["제품"], r["공장"], r["항목"], r["의뢰번호"]), reverse=True)
    weeks = None
    s26 = [a for a in alarms if a["시작일"] >= SCORE_FROM]
    if s26:
        weeks = ((asof - date.fromisoformat(SCORE_FROM)).days + 1) / 7
    summary = {
        "판정기준일": asof.isoformat(), "단위": len(unit_rows),
        "감시_단위": sum(u["상태"] == "감시" for u in unit_rows),
        "기준선_부족_단위": sum(u["상태"] == "기준선 부족" for u in unit_rows),
        "묶음_전체": len(alarms), "경보_전체": sum(a["등급"] == "경보" for a in alarms),
        "주의_전체": sum(a["등급"] == "주의" for a in alarms),
        "성적_2026": {**dict(score), "경보": sum(a["등급"] == "경보" for a in s26), "주의": sum(a["등급"] == "주의" for a in s26),
                    "주": round(weeks, 1) if weeks else None},
        "평소_기준_%": {k: [round(100 * y / n), n] for k, (n, y) in sorted(base_tab.items()) if n},
        "이탈가능성_표": {f"{k[0]} × {k[1]}": [round(100 * y / n), n] for k, (n, y) in sorted(rate_tab.items()) if n},
        "R3_의뢰": len(r3_rows), "R3_의뢰_공장미상": sum(r["공장"] == "미상" for r in r3_rows),
        "관리도_점": len(chart),
    }
    params = {"대상_재질": TOP, "항목": ITEMS, "기준선_일": BASE_DAYS, "기준선_최소점": MIN_BASE, "이후_일": LEAD,
              "묶음_일": MERGE_DAYS, "가능성_최소근거": MIN_RATE_N, "관리도_시작": CHART_FROM, "성적_시작": SCORE_FROM,
              "R3_사건_간격_일": EVENT_GAP,
              "경보선": "d ≥ 3 → 3σ · 2 ≤ d < 3 → 2σ · d < 2 → 경보 2σ + 주의 0.7·dσ · 규격 없는 쪽 3σ (d = 규격 여유 / σ)"}
    return {"summary": summary, "params": params, "alarms": alarms, "units": unit_rows, "r3": r3_rows, "chart": chart}


def main():
    ap = argparse.ArgumentParser(description="3σ 조기경보(R1 · 경보선 d 규칙)")
    ap.add_argument("--product-inspection-json", required=True)
    ap.add_argument("--output-json", required=True)
    ap.add_argument("--asof", help="판정 기준일(YYYY-MM-DD) — 기본 = 데이터 마지막 검사일")
    args = ap.parse_args()
    pi = json.loads(Path(args.product_inspection_json).read_text(encoding="utf-8"))
    out = build(pi, date.fromisoformat(args.asof) if args.asof else None)
    out["source"] = {"product_inspection_json": str(args.product_inspection_json)}
    p = Path(args.output_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
