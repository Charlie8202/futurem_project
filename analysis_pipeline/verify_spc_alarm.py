"""3σ 조기경보 독립 검증(2026-12-14) — spc_alarm_pipeline 을 가져오지 않고 product_inspection.json 에서 다시 계산해 대조한다.

본체와 다르게 짠다: 기준선은 판정일마다 전체 점을 다시 걸러(창 밀기 없음) · 표준편차는 statistics.stdev · 경보선은 식을 따로 적는다 ·
묶음은 방향별로 따로 훑는다. 대조: 단위 · 점 수 · 묶음(시작일 · 등급 · 방향 · 의뢰 · 값 · z · 경보선 · 이후 42일) · 성적 · 이탈 가능성 % ·
평소 % · R3 목록 · 관리도 점. 맞춤 점검: B6 M-25FR Al2O3 2026-09 상 방향 경보가 규격 이탈보다 먼저(LOG 86 — 23일).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

TOP = ["M-25FR", "M-25F", "MY-G10R", "MY-G3", "MY-G9", "M-24", "MY-H54", "M-25G", "MY-G6", "M-25R"]
ITEMS = ["부피비중", "기공률", "압축강도", "열간곡강도", "MgO", "T.C", "Al2O3", "SiO2"]
CHEM = {"MgO", "T.C", "Al2O3", "SiO2"}


def mult(d):
    """(경보 배수, 주의 배수 또는 None)."""
    if d is None:
        return 3.0, None
    if d < 2:
        return 2.0, max(0.0, 0.7 * d)
    return (2.0 if d < 3 else 3.0), None


def fnum(v):
    try:
        f = float(v)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def close(a, b, tol=1e-3):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def recompute(pi, P):
    H = {h: i for i, h in enumerate(pi["headers"])}
    acc = {}
    for r in pi["samples"]:
        if r[H["제품"]] not in P["대상_재질"]:
            continue
        t = r[H["검사일"]]
        if not t:
            continue
        try:
            d = datetime.fromisoformat(str(t)[:19]).date()
        except ValueError:
            continue
        for it in P["항목"]:
            v = fnum(r[H[it]])
            if v is None or r[H[it + "_판정"]] not in ("적합", "이탈"):
                continue
            k = (r[H["제품"]], it, r[H["의뢰번호"]], r[H["자재코드"]])
            lo, hi = fnum(r[H[it + "_하한"]]), fnum(r[H[it + "_상한"]])
            s = acc.setdefault(k, {"plant": r[H["공장"]], "days": [], "vs": [], "lo": [], "hi": [], "dirs": [], "bad": False})
            s["days"].append(d); s["vs"].append(v)
            if lo is not None:
                s["lo"].append(lo)
            if hi is not None:
                s["hi"].append(hi)
            s["dirs"].append(-1 if lo is not None and v < lo else (1 if hi is not None and v > hi else 0))
            s["bad"] = s["bad"] or r[H[it + "_판정"]] == "이탈"
    units, unknown = defaultdict(list), []
    for (prod, it, req, mat), s in acc.items():
        nz = [x for x in s["dirs"] if x]
        pt = dict(req=req, mat=mat, day=max(s["days"]), v=statistics.fmean(s["vs"]), lo=max(s["lo"]) if s["lo"] else None,
                  hi=min(s["hi"]) if s["hi"] else None, dir=nz[0] if nz else 0, bad=s["bad"])
        (unknown.append((prod, it, pt)) if s["plant"] == "미상" else units[(prod, s["plant"], it)].append(pt))
    return units, unknown


def unit_episodes(pts, P):
    B, MIN, MERGE = P["기준선_일"], P["기준선_최소점"], P["묶음_일"]
    rings = []   # (day, dir, grade, pt, z, mu, sd)
    days = sorted({p["day"] for p in pts})
    base_at = {}
    for dday in days:
        base = [p["v"] for p in pts if dday - timedelta(days=B) <= p["day"] < dday]
        if len(base) < MIN:
            base_at[dday] = (None, None, len(base))
            continue
        mu, sd = statistics.fmean(base), statistics.stdev(base)
        base_at[dday] = (mu, sd, len(base))
        if not sd:
            continue
        for p in (q for q in pts if q["day"] == dday):
            z = (p["v"] - mu) / sd
            best = None
            for side, spec in ((-1, p["lo"]), (1, p["hi"])):
                d = None if spec is None else ((mu - spec) / sd if side < 0 else (spec - mu) / sd)
                al, ca = mult(d)
                zz = z * side
                if zz > al:
                    best = ("경보", side)
                elif ca is not None and zz > ca and best is None:
                    best = ("주의", side)
            if best:
                side = best[1]
                out_ = (side < 0 and p["lo"] is not None and p["v"] < p["lo"]) or (side > 0 and p["hi"] is not None and p["v"] > p["hi"])
                # 보이는 등급(12-15): 평균이 규격 밖 = 이탈 · 나머지 = 경보(주의선 울림도). 묶음 대표 고르기에는 선 순위를 쓴다
                lvl = 3 if out_ else (2 if best[0] == "경보" else 1)
                rings.append((dday, side, "이탈" if out_ else "경보", p, z, mu, sd, lvl))
    eps = []
    for side in (-1, 1):
        rs = sorted((r for r in rings if r[1] == side), key=lambda r: (r[0], -r[7], r[3]["req"], r[3]["mat"]))
        cur = None
        for r in rs:
            m = (r[3]["req"], r[3]["mat"], r[2])
            if cur and (r[0] - cur["last"]).days <= MERGE:
                cur["last"] = r[0]
                cur["mem"].append(m)
                if r[7] > cur["lvl"]:      # 더 높은 판정이 처음 울린 점이 대표
                    cur.update({"lvl": r[7], "rep": r[0], "pt": r[3], "z": r[4], "mu": r[5], "sd": r[6]})
                continue
            cur = {"day": r[0], "last": r[0], "dir": side, "lvl": r[7], "rep": r[0], "pt": r[3], "z": r[4], "mu": r[5],
                   "sd": r[6], "mem": [m]}
            eps.append(cur)
    for e in eps:
        e["grade"] = "이탈" if e["lvl"] == 3 else "경보"
    return eps, rings, base_at


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--product-inspection-json", required=True)
    ap.add_argument("--spc-json", required=True)
    args = ap.parse_args()
    pi = json.loads(Path(args.product_inspection_json).read_text(encoding="utf-8"))
    out = json.loads(Path(args.spc_json).read_text(encoding="utf-8"))
    P, S = out["params"], out["summary"]
    asof = date.fromisoformat(S["판정기준일"])
    LEAD = P["이후_일"]
    checks = []
    units, unknown = recompute(pi, P)
    got_units = {(u["제품"], u["공장"], u["항목"]): u for u in out["units"]}
    checks.append(["단위(재질 · 공장 · 항목) 재현", "PASS" if set(units) == set(got_units) else "FAIL",
                   f"재현 {len(units)} · 결과 {len(got_units)}"])
    bad_n = sum(1 for k, ps in units.items() if k in got_units and got_units[k]["점수_전체"] != len(ps))
    checks.append(["단위별 점(의뢰) 수", "PASS" if not bad_n else "FAIL", f"불일치 {bad_n}"])
    # 지금 상태(기준선 부족 · μ σ)
    nxt = asof + timedelta(days=1)
    bad_state = 0
    for k, ps in units.items():
        u = got_units.get(k)
        if not u:
            continue
        win = [p["v"] for p in ps if nxt - timedelta(days=P["기준선_일"]) <= p["day"] < nxt]
        st = "감시" if len(win) >= P["기준선_최소점"] else "기준선 부족"
        ok = u["상태"] == st and u["기준선_점수"] == len(win)
        if ok and st == "감시":
            ok = close(u["μ"], statistics.fmean(win)) and close(u["σ"], statistics.stdev(win))
        bad_state += not ok
    checks.append(["지금 기준선 상태 · μ · σ", "PASS" if not bad_state else "FAIL",
                   f"불일치 {bad_state} · 기준선 부족 {S['기준선_부족_단위']} / {S['단위']}"])
    # 묶음
    exp, exp_base, score = {}, [], Counter()
    ring_all = {}
    for k, ps in units.items():
        eps, rings, base_at = unit_episodes(ps, P)
        ring_all[k] = rings
        bad_pts = [p for p in ps if p["dir"]]
        for e in eps:
            fut = [p["day"] for p in bad_pts if e["rep"] < p["day"] <= e["rep"] + timedelta(days=LEAD) and p["dir"] == e["dir"]]
            done = e["rep"] + timedelta(days=LEAD) <= asof
            spec = e["pt"]["lo"] if e["dir"] < 0 else e["pt"]["hi"]
            d = None if spec is None else ((e["mu"] - spec) / e["sd"] if e["dir"] < 0 else (spec - e["mu"]) / e["sd"])
            exp[(*k, e["day"].isoformat(), "하" if e["dir"] < 0 else "상")] = {
                "등급": e["grade"], "의뢰번호": e["pt"]["req"], "값": e["pt"]["v"], "z": e["z"],
                "경보선": e["mu"] + e["dir"] * mult(d)[0] * e["sd"], "대표일": e["rep"].isoformat(),
                "이후_이탈": "Y" if fut else ("N" if done else "관찰 중"), "자재코드": e["pt"]["mat"],
                "이탈_의뢰수": len({(a, b) for a, b, g in e["mem"] if g == "이탈"}),
                "경보_의뢰수": len({(a, b) for a, b, g in e["mem"] if g == "경보"}), "마지막_울림": e["last"].isoformat()}
        for dday, (mu, sd, _n) in base_at.items():
            if mu is None or not sd:
                continue
            today = [p for p in ps if p["day"] == dday]
            for side, has in ((-1, any(p["lo"] is not None for p in today)), (1, any(p["hi"] is not None for p in today))):
                if has:
                    hit = any(p["dir"] == side and dday < p["day"] <= dday + timedelta(days=LEAD) for p in bad_pts)
                    exp_base.append((k[2], dday, dday + timedelta(days=LEAD) <= asof, hit))
        # 성적
        rr = [(r[0], r[1]) for r in rings if r[0].isoformat() >= P["성적_시작"]]
        bdays = sorted({p["day"] for p in ps if p["bad"]})
        for dd in bdays:
            if dd.isoformat() < P["성적_시작"] or any(dd - timedelta(days=P["R3_사건_간격_일"]) <= b < dd for b in bdays):
                continue
            edr = next(p["dir"] for p in ps if p["day"] == dd and p["bad"])
            score["R3_사건"] += 1
            if any(1 <= (dd - a).days <= P["성적_먼저울림_일"] and (edr == 0 or s == edr) for a, s in rr):
                score["조기"] += 1
            elif any(a == dd for a, _ in rr):
                score["동시"] += 1
            else:
                score["못잡음"] += 1
    got = {(a["제품"], a["공장"], a["항목"], a["시작일"], a["방향"]): a for a in out["alarms"]}
    miss = set(exp) ^ set(got)
    diff = Counter()
    for k in set(exp) & set(got):
        e, g = exp[k], got[k]
        for f in ("등급", "의뢰번호", "자재코드", "대표일", "마지막_울림", "이후_이탈", "이탈_의뢰수", "경보_의뢰수"):
            diff[f] += e[f] != g[f]
        for f in ("값", "z", "경보선"):
            diff[f] += not close(e[f], g[f])
    checks.append(["이탈 · 경보 묶음 재현(시작일 · 방향)", "PASS" if not miss else "FAIL",
                   f"재현 {len(exp)} · 결과 {len(got)} · 한쪽에만 {len(miss)}"])
    checks.append([f"묶음 칸(등급 · 대표 의뢰 · 값 · z · 경보선 · 이후 {LEAD}일 · 이탈/경보 의뢰 수)",
                   "PASS" if not sum(diff.values()) else "FAIL",
                   " · ".join(f"{k} {v}" for k, v in diff.items()) or "불일치 0"])
    sc = S["성적_2026"]
    ok = all(sc.get(k, 0) == score.get(k, 0) for k in ("R3_사건", "조기", "동시", "못잡음"))
    checks.append(["2026 성적(R3 사건 · 조기 · 동시 · 못 잡음)", "PASS" if ok else "FAIL",
                   f"재현 {dict(score)} · 결과 { {k: sc.get(k) for k in ('R3_사건', '조기', '동시', '못잡음')} }"])
    # 이탈 가능성 % — 등급별 한 숫자 · 평소 % — 전 항목 한 숫자(12-15)
    rf = (asof - timedelta(days=P["기준선_일"])).isoformat()
    tab = Counter(); hit = Counter()
    for k, e in exp.items():
        if e["이후_이탈"] == "관찰 중" or e["대표일"] < rf or date.fromisoformat(e["대표일"]) + timedelta(days=LEAD) > asof:
            continue
        tab[e["등급"]] += 1; hit[e["등급"]] += e["이후_이탈"] == "Y"
    bn = sum(1 for _it, dday, done, _h in exp_base if done and dday.isoformat() >= rf)
    bh = sum(1 for _it, dday, done, h in exp_base if done and dday.isoformat() >= rf and h)
    bwant = round(100 * bh / bn) if bn else None
    bad_rate = 0
    for k, g in got.items():
        e = exp.get(k)
        if not e:
            continue
        want = round(100 * hit[e["등급"]] / tab[e["등급"]]) if tab[e["등급"]] else None
        bad_rate += (g["이탈가능성_%"], g["가능성_근거n"], g["평소_%"]) != (want, tab[e["등급"]], bwant)
    checks.append(["이탈 가능성 %(등급별) · 평소 % 재현", "PASS" if not bad_rate else "FAIL",
                   f"불일치 {bad_rate} · " + " · ".join(f"{g} {round(100 * hit[g] / tab[g])}%({tab[g]})" for g in tab) + f" · 평소 {bwant}%"])
    # 건(대표 의뢰가 같은 묶음 = 한 건) · 달별 실적 · 제품 × 공장 요약 — 묶음 재현(exp)에서 다시 짓는다
    cases = defaultdict(list)
    for k, e in exp.items():
        cases[(e["의뢰번호"], e["자재코드"])].append((k, e))
    want_case = {}
    for (req, mat), es in cases.items():
        first = min(k[3] for k, _e in es)
        want_case[f"{req}|{mat}"] = ("이탈" if any(e["등급"] == "이탈" for _k, e in es) else "경보", first[:7], len(es))
    got_case = {c["건_열쇠"]: (c["등급"], c["달"], c["묶음수"]) for c in out.get("cases", [])}
    checks.append(["건(대표 의뢰로 합침 · 하나라도 이탈 = 이탈)", "PASS" if want_case == got_case else "FAIL",
                   f"재현 {len(want_case)} · 결과 {len(got_case)} · 다름 {len(set(want_case.items()) ^ set(got_case.items()))}"])
    avgb = {}
    for k, ps in units.items():
        for p in ps:
            avgb[(*k, p["req"], p["mat"])] = (p["lo"] is not None and p["v"] < p["lo"]) or (p["hi"] is not None and p["v"] > p["hi"])
    mon = defaultdict(lambda: [0, 0, {}])
    for g, m, _n in want_case.values():
        mon[m][0 if g == "이탈" else 1] += 1
    for (prod, plant, it), ps in units.items():
        for p in ps:
            if p["bad"]:
                d = mon[p["day"].isoformat()[:7]][2]
                d[(p["req"], p["mat"])] = d.get((p["req"], p["mat"]), False) or avgb[(prod, plant, it, p["req"], p["mat"])]
    for prod, it, p in unknown:
        if p["bad"]:
            d = mon[p["day"].isoformat()[:7]][2]
            ob = (p["lo"] is not None and p["v"] < p["lo"]) or (p["hi"] is not None and p["v"] > p["hi"])
            d[(p["req"], p["mat"])] = d.get((p["req"], p["mat"]), False) or ob
    want_mon = {m: (v[0], v[1], len(v[2]), sum(v[2].values())) for m, v in mon.items()}
    got_mon = {r["달"]: (r["이탈"], r["경보"], r["규격이탈_의뢰"], r["규격이탈_평균"]) for r in out.get("monthly", [])}
    checks.append(["달별 실적(이탈 · 경보 건 · 규격 이탈 의뢰 · 평균도 이탈)", "PASS" if want_mon == got_mon else "FAIL",
                   f"달 {len(want_mon)} · 다름 {sum(want_mon.get(m) != got_mon.get(m) for m in set(want_mon) | set(got_mon))}"])
    pm = defaultdict(lambda: {"이탈": set(), "경보": set()})
    for (prod, plant, it), rs in ring_all.items():
        for r in rs:
            pm[(r[0].isoformat()[:7], prod, plant)][r[2]].add((r[3]["req"], r[3]["mat"]))
    want_pm = {k: (len(v["이탈"]), len(v["경보"] - v["이탈"])) for k, v in pm.items()}
    got_pm = {(r["달"], r["제품"], r["공장"]): (r["이탈_의뢰"], r["경보_의뢰"]) for r in out.get("plant_month", [])}
    checks.append(["제품 × 공장 달별 요약(이탈 · 경보 의뢰)", "PASS" if want_pm == got_pm else "FAIL",
                   f"묶음 {len(want_pm)} · 다름 {sum(want_pm.get(k) != got_pm.get(k) for k in set(want_pm) | set(got_pm))}"])
    # R3 목록
    r3 = Counter()
    for (prod, plant, it), ps in units.items():
        r3.update((prod, plant, it, p["req"], p["mat"]) for p in ps if p["bad"])
    r3.update((prod, "미상", it, p["req"], p["mat"]) for prod, it, p in unknown if p["bad"])
    got_r3 = Counter((r["제품"], r["공장"], r["항목"], r["의뢰번호"], r["자재코드"]) for r in out["r3"])
    checks.append(["R3 규격 이탈 목록(공장 미상 포함)", "PASS" if r3 == got_r3 else "FAIL",
                   f"재현 {sum(r3.values())} · 결과 {sum(got_r3.values())} · 미상 {S['R3_의뢰_공장미상']}"])
    # 로트(2026-12-16 사용자 결정 (A)) — 결과의 로트번호 · 로트연결이 제품검사 시료의 값 그대로인가(의뢰 하나 = 로트 하나)
    H = {h: i for i, h in enumerate(pi["headers"])}
    lots = defaultdict(set)
    for r in pi["samples"]:
        lots[(r[H["의뢰번호"]], r[H["자재코드"]])].add((r[H["로트번호"]] or "", r[H["로트연결"]] or ""))
    multi = sum(len(v) > 1 for v in lots.values())
    rows_l = [("건", c) for c in out.get("cases", [])] + [("묶음", x) for x in out["alarms"]] + \
             [("R3", x) for x in out["r3"]] + [("관리도", x) for x in out["chart"]]
    bad_l = sum(1 for _w, x in rows_l if {(x.get("로트번호", "?"), x.get("로트연결", "?"))} != lots.get((x["의뢰번호"], x["자재코드"])))
    checks.append(["로트번호 · 로트연결 = 제품검사 시료 값(의뢰 하나 = 로트 하나)", "PASS" if not bad_l and not multi else "FAIL",
                   f"의뢰 {len(lots)} · 로트 둘 이상 {multi} · 대조 {len(rows_l)} · 다름 {bad_l}"])
    # 로트 중심 셈(2026-12-16 사용자 결정 (나)) — 본체 lot_view 를 쓰지 않고 다시 센다: 기간마다 규격 이탈 로트 · 3σ 이탈 로트 · 3σ 경보
    # 로트(규격 이탈 없는 로트만) · 규격 이탈 의뢰 · 「3σ 이탈 로트 ⊂ 규격 이탈 로트」 · 로트마다 전체 의뢰 수(기간 상관없음)
    lk = {}
    for (req, mat), v in lots.items():
        lo_, _src = next(iter(v))
        lk[(req, mat)] = lo_ if lo_ else f"미연결|{req}|{mat}"
    all_req = Counter(lk.values())
    ring_lot = []   # (날, 등급, 로트, 의뢰)
    for k, rs in ring_all.items():
        ring_lot += [(r[0].isoformat(), r[2], lk[(r[3]["req"], r[3]["mat"])], (r[3]["req"], r[3]["mat"])) for r in rs]
    spec_ev = [(p["day"].isoformat(), lk[(p["req"], p["mat"])], (p["req"], p["mat"]))
               for ps in units.values() for p in ps if p["bad"]] + \
              [(p["day"].isoformat(), lk[(p["req"], p["mat"])], (p["req"], p["mat"])) for _a, _b, p in unknown if p["bad"]]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from analysis_pipeline.spc_alarm_pipeline import lot_view, lot_counts   # 결과 쪽 셈(대시보드 · 메일이 쓰는 함수)
    asof_s = out["summary"]["판정기준일"]
    lot_bad = []
    for since in sorted({asof_s[:7] + "-01"} | {(date.fromisoformat(asof_s) - timedelta(days=d - 1)).isoformat() for d in (14, 30, 90, 365)}):
        sl = {l for d, l, _q in spec_ev if d >= since}
        ol = {l for d, g, l, _q in ring_lot if d >= since and g == "이탈"}
        al_ = {l for d, g, l, _q in ring_lot if d >= since and g == "경보"} - sl - ol
        want_l = {"규격_이탈_로트": len(sl | ol), "3σ_이탈_로트": len(ol), "3σ_경보_로트": len(al_),
                  "규격_이탈_의뢰": len({q for d, _l, q in spec_ev if d >= since})}
        rows = lot_view(out["lots"], since)
        got_l = {k: v for k, v in lot_counts(rows).items() if k in want_l}
        if want_l != got_l or not ol <= sl:
            lot_bad.append(f"{since}: 재현 {want_l} · 결과 {got_l} · 3σ 이탈 ⊂ 규격 이탈 {ol <= sl}")
        lot_bad += [f"{r['로트']} 전체 의뢰 {r['전체_의뢰']} ≠ {all_req[r['로트']]}" for r in rows if r["전체_의뢰"] != all_req[r["로트"]]]
    m_now = lot_counts(lot_view(out["lots"], asof_s[:7] + "-01"))
    checks.append(["로트 셈(기간 5개 · 규격 이탈 · 3σ 이탈 · 3σ 경보 로트 · 전체 의뢰 · 3σ 이탈 ⊂ 규격 이탈)", "PASS" if not lot_bad else "FAIL",
                   (" · ".join(lot_bad[:3]) if lot_bad else
                    f"이번 달 규격 이탈 로트 {m_now['규격_이탈_로트']}(3σ 이탈 {m_now['3σ_이탈_로트']}) · 3σ 경보 로트 {m_now['3σ_경보_로트']} · "
                    f"규격 이탈 의뢰 {m_now['규격_이탈_의뢰']} · 로트 {len(out['lots'])}")])
    n_chart = sum(1 for ps in units.values() for p in ps if p["day"].isoformat() >= P["관리도_시작"])
    checks.append(["관리도 점 수", "PASS" if n_chart == len(out["chart"]) else "FAIL", f"재현 {n_chart} · 결과 {len(out['chart'])}"])
    # 관리도 점 칸: 울림 등급(묶음 전) · 평균 규격 이탈 · 시료 규격 이탈
    want = {}
    for k, ps in units.items():
        g_of = {(r[0], r[3]["req"], r[3]["mat"]): r[2] for r in ring_all[k]}
        for p in ps:
            if p["day"].isoformat() >= P["관리도_시작"]:
                avg_bad = (p["lo"] is not None and p["v"] < p["lo"]) or (p["hi"] is not None and p["v"] > p["hi"])
                want[(*k, p["day"].isoformat(), p["req"], p["mat"])] = (g_of.get((p["day"], p["req"], p["mat"]), ""),
                                                                      "Y" if avg_bad else "", "Y" if p["bad"] else "")
    bad_c = sum(1 for c in out["chart"]
                if want.get((c["제품"], c["공장"], c["항목"], c["day"], c["의뢰번호"], c["자재코드"]))
                != (c.get("울림", ""), c.get("평균_규격이탈", ""), c["규격이탈"]))
    n_avg_in = sum(1 for v in want.values() if v[2] == "Y" and v[1] == "")
    checks.append(["관리도 점 칸(울림 · 평균 규격 이탈 · 시료 규격 이탈)", "PASS" if not bad_c else "FAIL",
                   f"불일치 {bad_c} · 평균은 규격 안 · 시료 하나만 이탈 {n_avg_in}"])
    # 맞춤 점검 — B6 M-25FR Al2O3 2026-09(LOG 86)
    case = sorted(k[3] for k, e in exp.items() if k[:3] == ("M-25FR", "B6", "Al2O3") and k[4] == "상"
                  and "2026-08-01" <= k[3] <= "2026-09-30" and e["이후_이탈"] == "Y")
    first_bad = min((p["day"] for p in units.get(("M-25FR", "B6", "Al2O3"), []) if p["dir"] > 0 and p["day"].isoformat() >= "2026-08-01"),
                    default=None)
    lead = (first_bad - date.fromisoformat(case[0])).days if case and first_bad else None
    if first_bad is None or first_bad.isoformat() > "2026-10-31":
        checks.append(["사례: B6 M-25FR Al2O3 2026-09", "SKIP", "데이터에 사례 기간 없음"])
    else:
        checks.append(["사례: B6 M-25FR Al2O3 2026-09 경보가 규격 이탈보다 먼저", "PASS" if lead and lead > 0 else "FAIL",
                       f"첫 경보 {case[0] if case else '-'} · 첫 이탈 {first_bad} · {lead}일 먼저"])
    for c in checks:
        print(" | ".join(map(str, c)))
    res = {"verification_headers": ["항목", "결과", "비고"], "verification": checks}
    Path(args.spc_json).with_name("spc_alarm_verify.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    raise SystemExit(0 if all(c[1] in ("PASS", "SKIP") for c in checks) else 1)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
