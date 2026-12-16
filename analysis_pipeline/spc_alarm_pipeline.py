"""3σ 조기경보(2026-12-14 사용자 승인 · LOG 86 설계) — 제품검사 시료 단위 산출물 → run/alarm/spc_alarm.json.

설계(근거 outputs/_c3pre_sigma/review_365.py · 사후 시뮬레이션과 같은 규칙):
- 대상: 2026 로트 수 상위 10 재질(TOP) × 공장(미상 제외) × 제품검사 규격 항목(ITEMS — 소지비중 제외). 「단위」 = (재질 · 공장 · 항목).
- 점: 의뢰(의뢰번호 + 자재코드) 하나 = 그 의뢰 시료(1·2차)의 측정값 평균. 날 = 의뢰 시료 검사일 중 늦은 날.
  그 항목 판정이 「적합」 · 「이탈」 인 시료만(규격 있는 것). 규격 = 의뢰 안 하한 최댓값 · 상한 최솟값. 방향 = 시료 중 처음 이탈 방향.
- 기준선: 판정일 전 BASE_DAYS(365)일(판정일 자체는 빠짐)의 점 · 최소 MIN_BASE(20)점 · 평균 μ · 표준편차 σ(n−1).
- 경보선(쪽마다 규격 여유 d = (μ − 하한)/σ · (상한 − μ)/σ): d ≥ 3 → 3σ · 2 ≤ d < 3 → 2σ · d < 2 → 경보 2σ + 주의 0.7·d σ.
  규격 없는 쪽 = 3σ. 판정 R1 만 — 점 하나가 선 밖.
- 등급(2026-12-15 사용자 결정 — 「이미 이탈인데 주의」를 없앤다 · 경보와 주의는 한 「경보」로): 울린 점의 1·2차 평균이 그 방향
  규격 밖이면 「이탈」 · 규격 안 + 경보선 밖 또는 주의선 밖이면 「경보」(판정의 선 둘은 그대로 — 내보내는 등급만 둘). 이탈 › 경보.
- 건(12-15 사용자 결정 (A)): 묶음의 대표 의뢰(의뢰번호 + 자재코드)가 같은 묶음은 한 건 · 건 등급 = 하나라도 이탈이면 이탈.
  건의 달 = 묶음 시작일 중 가장 이른 날의 달. 제품 × 공장 요약(12-15 (나)안) = 그 달 그 재질 · 공장에서 울린 의뢰 수(이탈 · 경보만).
- 묶음: 같은 단위 · 같은 방향 7일 안 반복은 하나(마지막 울린 날에서 7일). 묶음 등급 = 안의 가장 높은 등급 ·
  대표 점 = 그 등급이 처음 울린 점(값 · 의뢰 · z · 선은 대표 점의 것). 시작일 = 묶음의 첫 울림(달별 셈의 날).
- 이후 이탈(LEAD = 28일 — 12-15 사용자 결정 · 42 → 28): 대표 점 뒤 1 ~ 28일 안 같은 단위 · 같은 방향 규격 이탈 점(시료 기준)이 나왔나.
  28일이 다 안 지난 것 = 「관찰 중」. 실측(12-15): 따라온 이탈의 90% 가 28일 안 · 중앙 8일.
- 이탈 가능성 %(12-15 사용자 결정 — 등급별 한 숫자): 판정 기준일 직전 365일 안에 대표 점이 있고 28일이 다 지난 묶음 중 같은 등급의
  이후 이탈 비율. 평소 % = 같은 기간 아무 판정일 · 쪽(규격 있는 쪽)에서 다음 28일 안 같은 방향 이탈 비율(전 항목 한 숫자).
- R3(규격 이탈) 목록 = 공장 미상 포함 · 대상 재질 · 항목의 이탈 의뢰 전부(묶지 않음).
- 로트(2026-12-16 사용자 결정 (A)): 점 · 묶음 · 건 · R3 · 관리도 점에 제품검사 산출물의 `로트번호` · `로트연결`(근거)을 그대로 싣는다.
  의뢰(의뢰번호 + 자재코드) 하나 = 로트 하나(12-16 run 17,311 쌍 모두 1:1) — 둘 이상이면 멈춘다. 판정에는 쓰지 않는다(보여 주기만).
- 로트 중심 셈(2026-12-16 사용자 결정 (나)): 화면 · 메일의 큰 숫자 = 로트. 판정(점 = 의뢰 1·2차 평균 · 묶음 · 건)은 그대로 두고
  `lots` 에 로트마다 ① 그 로트의 전체 제품검사 의뢰(기간 상관없음 · 합격 포함 · 검사유형 · 원의뢰번호 · 비고에서 읽은 부위)
  ② 이벤트(규격 이탈 의뢰 · 3σ 이탈/경보 울림 — 날짜 · 의뢰 · 항목)를 싣는다. 기간별 셈은 `lot_view`(대시보드 · 메일이 같은 함수).
  로트 없는 의뢰는 「미연결|의뢰번호|자재코드」 열쇠로 의뢰 하나를 한 줄로 둔다. 부위(가동 · 비가동 · 중간)는 원본 칸이 없어 비고 글에서 읽는다(표시 「비고에서 읽음」).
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
BASE_DAYS, MIN_BASE, LEAD, MERGE_DAYS = 365, 20, 28, 7
SCORE_LEAD = 42             # 사후 성적의 「먼저 울림」 창 — LOG 86 승인 수치(R3 76 · 26 · 35 · 15)와 견주려고 42일 그대로
RANK = {"주의": 1, "경보": 2, "이탈": 3}     # 판정 안의 순서 — 내보낼 때는 SHOW 로 둘(이탈 · 경보)
SHOW = {"주의": "경보", "경보": "경보", "이탈": "이탈"}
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
    lot_of = {}   # (의뢰번호, 자재코드) → (로트번호, 로트연결) — 의뢰 하나 = 로트 하나(아니면 멈춘다)
    for r in pi["samples"]:
        rk, lv = (r[H["의뢰번호"]], r[H["자재코드"]]), (r[H["로트번호"]] or "", r[H["로트연결"]] or "")
        if lot_of.setdefault(rk, lv) != lv:
            raise SystemExit(f"의뢰 {rk} 에 로트가 둘 이상: {lot_of[rk]} · {lv} — 로트 칸을 싣지 못한다")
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
             "dir": drs[0] if drs else 0, "bad": any(x[6] for x in rs), "n": len(rs),
             "lot": lot_of[(req, mat)][0], "lot_src": lot_of[(req, mat)][1]}
        plant = rs[0][0]
        if plant == "미상":
            unknown.append((prod, it, p))
        else:
            units[(prod, plant, it)].append(p)
    for k in units:
        units[k].sort(key=lambda p: (p["day"], p["의뢰번호"], p["자재코드"]))
    return units, unknown


LOT_GRADE = {"3σ 이탈": 3, "규격 이탈": 2, "3σ 경보": 1}   # 로트 등급(높은 것 하나) — 3σ 이탈 ⊂ 규격 이탈(평균이 규격 밖이면 시료도 밖)
PART_WORDS = ("비가동", "가동", "중간")                      # 비고 글의 부위 — 「비가동」 을 「가동」 보다 먼저 본다


def lot_key(lot, req, mat) -> str:
    return lot if lot else f"미연결|{req}|{mat}"


def _part(note: str) -> str:
    note = note or ""
    return next((w for w in PART_WORDS if w in note), "")


def lot_requests(pi):
    """로트 → 그 로트의 전체 제품검사 의뢰(기간 상관없음 · 모든 재질 · 합격 포함). 의뢰 = dict(의뢰번호 · 자재코드 · 검사유형 · 원의뢰번호 ·
    부위(비고에서 읽음) · 검사일 · 평가 · 이탈항목). 시료(1·2차) 둘은 한 의뢰로 — 평가는 하나라도 불합격이면 불합격."""
    H = {h: i for i, h in enumerate(pi["headers"])}
    by = {}
    for r in pi["samples"]:
        req, mat = r[H["의뢰번호"]], r[H["자재코드"]]
        k = (req, mat)
        q = by.get(k)
        bad = [x.strip() for x in (r[H["이탈항목"]] or "").split("|") if x.strip()]
        if q is None:
            by[k] = q = {"로트": lot_key(r[H["로트번호"]], req, mat), "의뢰번호": req, "자재코드": mat, "제품": r[H["제품"]],
                         "공장": r[H["공장"]], "검사유형": r[H["검사유형"]] or "", "원의뢰번호": r[H["원의뢰번호"]] or "",
                         "부위": _part(r[H["비고"]]), "검사일": str(r[H["검사일"]] or "")[:10], "평가": r[H["평가"]] or "",
                         "이탈항목": []}
        if (r[H["평가"]] or "") == "불합격":
            q["평가"] = "불합격"
        q["검사일"] = max(q["검사일"], str(r[H["검사일"]] or "")[:10])
        q["이탈항목"] += [b for b in bad if b not in q["이탈항목"]]
    out = defaultdict(list)
    for q in by.values():
        out[q.pop("로트")].append(q)
    for v in out.values():
        v.sort(key=lambda q: (q["검사일"], q["의뢰번호"], q["자재코드"]))
    return out


def build_lots(pi, r3_rows, alarms):
    """로트 목록 — 이벤트(규격 이탈 의뢰 · 3σ 울림)가 하나라도 있는 로트만. 이벤트 = [날, 종류, 의뢰번호, 자재코드, 항목(방향), 평균도 이탈].
    종류: 「규격」 = R3 줄(시료 하나라도 규격 밖) · 「이탈」 · 「경보」 = 3σ 울림(묶음 안 모든 울린 의뢰 — 묶음 첫 의뢰만이 아님)."""
    reqs = lot_requests(pi)
    lot_of = {(q["의뢰번호"], q["자재코드"]): k for k, qs in reqs.items() for q in qs}
    ev = defaultdict(list)
    for r in r3_rows:
        avg = (r["하한"] is not None and r["값"] < r["하한"]) or (r["상한"] is not None and r["값"] > r["상한"])
        ev[lot_of[(r["의뢰번호"], r["자재코드"])]].append([r["day"], "규격", r["의뢰번호"], r["자재코드"],
                                                        f"{r['항목']}({r['방향']})", "Y" if avg else ""])
    for a in alarms:
        for d, req, mat, g in a["울린_의뢰"]:
            ev[lot_of[(req, mat)]].append([d, g, req, mat, f"{a['항목']}({a['방향']})", ""])
    out = []
    for k, es in ev.items():
        qs = reqs[k]
        es.sort()
        out.append({"로트": k, "로트번호": "" if k.startswith("미연결|") else k,
                    "제품": " · ".join(sorted({q["제품"] for q in qs})), "공장": " · ".join(sorted({q["공장"] for q in qs})),
                    "의뢰": qs, "이벤트": es})
    out.sort(key=lambda x: x["이벤트"][-1][0], reverse=True)
    return out


def lot_view(lots, since, until=None):
    """기간(since ~ until · 날 = 이벤트 날) 안 로트 셈 — 대시보드 · 메일 · 검증이 같은 함수를 쓴다.
    반환 줄: 로트 · 로트번호 · 제품 · 공장 · 등급(3σ 이탈 › 규격 이탈 › 3σ 경보) · 기간_이탈의뢰(규격 이탈 의뢰 수) · 기간_울린의뢰 ·
    전체_의뢰 · 검사_구성 · 부위 · 걸린_항목 · 평균도_이탈 · 처음 · 마지막 · 의뢰(전체 의뢰 목록) · 기간_이벤트."""
    rows = []
    for L in lots:
        es = [e for e in L["이벤트"] if e[0] >= since and (until is None or e[0] <= until)]
        if not es:
            continue
        kinds = {e[1] for e in es}
        grade = "3σ 이탈" if "이탈" in kinds else "규격 이탈" if "규격" in kinds else "3σ 경보"
        spec_req = {(e[2], e[3]) for e in es if e[1] == "규격"}
        ring_req = {(e[2], e[3]) for e in es if e[1] in ("이탈", "경보")}
        items = []
        for e in es:
            if (grade == "3σ 경보" or e[1] != "경보") and e[4] not in items:
                items.append(e[4])
        qs = L["의뢰"]
        tc = Counter(q["검사유형"] or "(빈칸)" for q in qs)
        pc = Counter(q["부위"] for q in qs if q["부위"])
        rows.append({"로트": L["로트"], "로트번호": L["로트번호"], "제품": L["제품"], "공장": L["공장"], "등급": grade,
                     "기간_이탈의뢰": len(spec_req), "기간_울린의뢰": len(ring_req), "전체_의뢰": len(qs),
                     "검사_구성": " · ".join(f"{t} {n}" for t, n in tc.most_common()),
                     "부위": " · ".join(f"{w} {pc[w]}" for w in ("가동", "중간", "비가동") if pc[w]),
                     "재의뢰": sum(bool(q["원의뢰번호"]) for q in qs),
                     "걸린_항목": items, "평균도_이탈": any(e[5] == "Y" for e in es if e[1] == "규격"),
                     "처음": es[0][0], "마지막": es[-1][0], "의뢰": qs, "기간_이벤트": es})
    rows.sort(key=lambda r: (-LOT_GRADE[r["등급"]], r["처음"]))
    return rows


def lot_counts(rows) -> dict:
    """lot_view 줄 → 큰 숫자. 규격_이탈_로트 = 등급 3σ 이탈 + 규격 이탈(3σ 이탈 로트는 늘 규격 이탈 로트 안)."""
    g = Counter(r["등급"] for r in rows)
    return {"규격_이탈_로트": g["3σ 이탈"] + g["규격 이탈"], "3σ_이탈_로트": g["3σ 이탈"], "3σ_경보_로트": g["3σ 경보"],
            "규격_이탈_의뢰": sum(r["기간_이탈의뢰"] for r in rows),
            "미연결": sum(r["로트"].startswith("미연결|") for r in rows)}


def avg_out(p, side) -> bool:
    """점(1·2차 평균)이 그 방향 규격 밖인가."""
    return (side < 0 and p["lo"] is not None and p["v"] < p["lo"]) or (side > 0 and p["hi"] is not None and p["v"] > p["hi"])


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
            if grade and avg_out(p, drn):
                grade = "이탈"
            res.append((p, z, d_lo, d_hi, grade, drn))
        out.append((dday, mu, sd, n, res))
    return out


def episodes(judged):
    """울림 → 묶음(같은 방향 · 마지막 울린 날에서 MERGE_DAYS 일 안 = 하나). 묶음 등급 = 가장 높은 등급 · 대표 = 그 등급의 첫 울림."""
    raw = []
    for dday, mu, sd, n, res in judged:
        for p, z, d_lo, d_hi, grade, drn in res:
            if grade:
                raw.append((dday, drn, grade, p, z, mu, sd, n, d_lo, d_hi))
    raw.sort(key=lambda r: (r[0], r[1], -RANK[r[2]], r[3]["의뢰번호"], r[3]["자재코드"]))
    eps = []
    for dday, drn, grade, p, z, mu, sd, n, d_lo, d_hi in raw:
        rep_ = {"rep_day": dday, "p": p, "z": z, "mu": mu, "sd": sd, "nbase": n, "d_lo": d_lo, "d_hi": d_hi}
        prev = next((e for e in reversed(eps) if e["dir"] == drn and 0 <= (dday - e["last"]).days <= MERGE_DAYS), None)
        member = (dday, p["의뢰번호"], p["자재코드"], SHOW[grade])
        if prev:
            prev["last"] = dday
            prev["울림수"] += 1
            prev["members"].append(member)
            if RANK[grade] > RANK[prev["grade"]]:
                prev["grade"] = grade
                prev.update(rep_)
            continue
        eps.append({"day": dday, "last": dday, "dir": drn, "grade": grade, "first_grade": grade, "울림수": 1,
                    "members": [member], **rep_})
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
    rings_all = []   # (달, 재질, 공장, 의뢰번호, 자재코드, 등급) — 제품 × 공장 요약
    score = Counter()
    for (prod, plant, it), pts in sorted(units.items()):
        judged = judge_unit(pts)
        eps = episodes(judged)
        bad_pts = [p for p in pts if p["dir"] != 0]
        for e in eps:
            end = e["rep_day"] + timedelta(days=LEAD)
            after = [p for p in bad_pts if e["rep_day"] < p["day"] <= end and p["dir"] == e["dir"]]
            e["after"] = bool(after)
            e["after_first"] = min(p["day"] for p in after).isoformat() if after else ""
            e["closed"] = end <= asof
        # 평소 기준(판정일 · 쪽마다 다음 LEAD 일 안 같은 방향 이탈) — 기준선이 선 판정일만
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
                "시작일": e["day"].isoformat(), "대표일": e["rep_day"].isoformat(), "마지막_울림": e["last"].isoformat(),
                "제품": prod, "공장": plant, "항목": it,
                "구분": "화학" if it in CHEM else "물성", "방향": "하" if e["dir"] < 0 else "상", "등급": SHOW[e["grade"]],
                "선": e["grade"], "첫_등급": SHOW[e["first_grade"]], "울림수": e["울림수"],
                "이탈_의뢰수": len({(m[1], m[2]) for m in e["members"] if m[3] == "이탈"}),
                "경보_의뢰수": len({(m[1], m[2]) for m in e["members"] if m[3] == "경보"}),
                "울린_의뢰": [[m[0].isoformat(), m[1], m[2], m[3]] for m in e["members"]],
                "의뢰번호": p["의뢰번호"], "자재코드": p["자재코드"], "로트번호": p["lot"], "로트연결": p["lot_src"],
                "값": _r(p["v"]), "z": _r(e["z"], 3), "μ": _r(e["mu"]), "σ": _r(e["sd"]), "기준선_점수": e["nbase"],
                "하한": p["lo"], "상한": p["hi"], "d": _r(e["d_lo"] if e["dir"] < 0 else e["d_hi"], 3),
                "경보선": _r(e["mu"] - al_lo * e["sd"]) if e["dir"] < 0 else _r(e["mu"] + al_hi * e["sd"]),
                "주의선": (_r(e["mu"] - ca_lo * e["sd"]) if ca_lo is not None else None) if e["dir"] < 0
                         else (_r(e["mu"] + ca_hi * e["sd"]) if ca_hi is not None else None),
                "울린_점_규격이탈": "Y" if p["dir"] == e["dir"] else "",
                "이후_이탈": ("Y" if e["after"] else "N") if e["closed"] or e["after"] else "관찰 중",
                "이후_첫_이탈일": e["after_first"]})
        # 관리도 점
        jd = {dday: (mu, sd, n) for dday, mu, sd, n, _res in judged}
        # 점마다 판정 등급(묶음 전 울림 — 경보 · 주의 · 빈칸). 묶음 첫 점은 alarms 의 (시작일 · 의뢰번호 · 자재코드)
        pt_grade = {(dday, q["의뢰번호"], q["자재코드"]): SHOW[g] for dday, _mu, _sd, _n, res in judged
                    for q, _z, _a, _b, g, _drn in res if g}
        for p in pts:
            if p["day"].isoformat() < CHART_FROM:
                continue
            mu, sd, n = jd[p["day"]]
            row = {"제품": prod, "공장": plant, "항목": it, "day": p["day"].isoformat(), "의뢰번호": p["의뢰번호"],
                   "자재코드": p["자재코드"], "로트번호": p["lot"], "로트연결": p["lot_src"], "값": _r(p["v"]), "시료수": p["n"], "하한": p["lo"], "상한": p["hi"],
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
        rings_all += [(dday.isoformat()[:7], prod, plant, q["의뢰번호"], q["자재코드"], SHOW[g], it)
                      for dday, _mu, _sd, _n, res in judged for q, _z, _a, _b, g, _drn in res if g]
        bad_days = sorted({p["day"] for p in pts if p["bad"]})
        for dday in bad_days:
            if dday.isoformat() < SCORE_FROM:
                continue
            if any(dday - timedelta(days=EVENT_GAP) <= b < dday for b in bad_days):
                continue
            edr = next((p["dir"] for p in pts if p["day"] == dday and p["bad"]), 0)
            score["R3_사건"] += 1
            pre = any(1 <= (dday - rd).days <= SCORE_LEAD and (edr == 0 or rdr == edr) for rd, rdr in rings)
            same = any(rd == dday for rd, _ in rings)
            score["조기" if pre else "동시" if same else "못잡음"] += 1
    # 이탈 가능성 % · 평소 % — 등급별 한 숫자(12-15 사용자 결정) · 평소는 전 항목 한 숫자
    rate_tab = {}
    for a in alarms:
        if a["이후_이탈"] in ("Y", "N") and a["대표일"] >= rate_from.isoformat() \
                and date.fromisoformat(a["대표일"]) + timedelta(days=LEAD) <= asof:
            n, y = rate_tab.get(a["등급"], (0, 0))
            rate_tab[a["등급"]] = (n + 1, y + (a["이후_이탈"] == "Y"))
    bn = by = 0
    for _it, dday, done, hit in base_obs:
        if done and dday >= rate_from:
            bn += 1; by += hit
    base_pct = round(100 * by / bn) if bn else None
    for a in alarms:
        n, y = rate_tab.get(a["등급"], (0, 0))
        a.update({"이탈가능성_%": round(100 * y / n) if n else None, "가능성_근거n": n, "평소_%": base_pct})
    alarms.sort(key=lambda a: (a["시작일"], a["제품"], a["공장"], a["항목"], a["방향"]), reverse=True)
    # R3 규격 이탈 목록(공장 미상 포함)
    r3 = []
    for (prod, plant, it), pts in units.items():
        r3 += [(prod, plant, it, p) for p in pts if p["bad"]]
    r3 += [(prod, "미상", it, p) for prod, it, p in unknown if p["bad"]]
    r3_rows = [{"day": p["day"].isoformat(), "제품": prod, "공장": plant, "항목": it, "의뢰번호": p["의뢰번호"],
                "자재코드": p["자재코드"], "로트번호": p["lot"], "로트연결": p["lot_src"], "값": _r(p["v"]), "하한": p["lo"], "상한": p["hi"],
                "방향": "하" if p["dir"] < 0 else "상" if p["dir"] > 0 else ""}
               for prod, plant, it, p in r3]
    r3_rows.sort(key=lambda r: (r["day"], r["제품"], r["공장"], r["항목"], r["의뢰번호"]), reverse=True)
    cases = build_cases(alarms)
    lots = build_lots(pi, r3_rows, alarms)
    by_month = monthly(cases, r3_rows, lots)
    plant_month = plant_summary(rings_all)
    lot_pm = lot_plant_month(lots)
    weeks = None
    s26 = [a for a in alarms if a["시작일"] >= SCORE_FROM]
    if s26:
        weeks = ((asof - date.fromisoformat(SCORE_FROM)).days + 1) / 7
    summary = {
        "판정기준일": asof.isoformat(), "단위": len(unit_rows),
        "감시_단위": sum(u["상태"] == "감시" for u in unit_rows),
        "기준선_부족_단위": sum(u["상태"] == "기준선 부족" for u in unit_rows),
        "묶음_전체": len(alarms), "이탈_전체": sum(a["등급"] == "이탈" for a in alarms),
        "경보_전체": sum(a["등급"] == "경보" for a in alarms),
        "성적_2026": {**dict(score), "이탈": sum(a["등급"] == "이탈" for a in s26), "경보": sum(a["등급"] == "경보" for a in s26),
                    "주": round(weeks, 1) if weeks else None},
        "평소_%": [base_pct, bn],
        "이탈가능성_표": {g: [round(100 * y / n), n] for g, (n, y) in sorted(rate_tab.items(), key=lambda kv: -RANK[kv[0]]) if n},
        "R3_의뢰": len(r3_rows), "R3_의뢰_공장미상": sum(r["공장"] == "미상" for r in r3_rows),
        "건_전체": len(cases), "건_이탈": sum(c["등급"] == "이탈" for c in cases), "건_경보": sum(c["등급"] == "경보" for c in cases),
        "관리도_점": len(chart),
    }
    params = {"대상_재질": TOP, "항목": ITEMS, "기준선_일": BASE_DAYS, "기준선_최소점": MIN_BASE, "이후_일": LEAD,
              "묶음_일": MERGE_DAYS, "관리도_시작": CHART_FROM, "성적_시작": SCORE_FROM, "성적_먼저울림_일": SCORE_LEAD,
              "R3_사건_간격_일": EVENT_GAP,
              "등급": "이탈 = 울린 점 평균이 규격 밖 · 경보 = 규격 안 + 경보선 또는 주의선 밖",
              "건": "대표 의뢰(의뢰번호 + 자재코드)가 같은 묶음은 한 건 · 하나라도 이탈이면 이탈",
              "경보선": "d ≥ 3 → 3σ · 2 ≤ d < 3 → 2σ · d < 2 → 경보 2σ + 주의 0.7·dσ · 규격 없는 쪽 3σ (d = 규격 여유 / σ)"}
    return {"summary": summary, "params": params, "alarms": alarms, "cases": cases, "monthly": by_month,
            "plant_month": plant_month, "lot_plant_month": lot_pm, "lots": lots, "units": unit_rows, "r3": r3_rows, "chart": chart}


def build_cases(alarms):
    """묶음 → 건. 대표 의뢰(의뢰번호 + 자재코드)가 같은 묶음은 한 건 · 하나라도 이탈이면 이탈 · 달 = 가장 이른 시작일의 달."""
    by = defaultdict(list)
    for a in alarms:
        by[(a["의뢰번호"], a["자재코드"])].append(a)
    out = []
    for (req, mat), es in by.items():
        es = sorted(es, key=lambda a: (a["등급"] != "이탈", a["시작일"], a["항목"]))
        first = min(a["시작일"] for a in es)
        out.append({"건_열쇠": f"{req}|{mat}", "의뢰번호": req, "자재코드": mat, "로트번호": es[0]["로트번호"], "로트연결": es[0]["로트연결"],
                    "제품": es[0]["제품"], "공장": es[0]["공장"],
                    "등급": "이탈" if any(a["등급"] == "이탈" for a in es) else "경보", "처음_울림": first, "달": first[:7],
                    "마지막_울림": max(a["마지막_울림"] for a in es), "묶음수": len(es),
                    "항목": [{k: a[k] for k in ("항목", "방향", "값", "하한", "상한", "등급", "시작일", "대표일", "마지막_울림",
                                                "이탈_의뢰수", "경보_의뢰수", "이후_이탈")} for a in es]})
    out.sort(key=lambda c: (c["처음_울림"], c["의뢰번호"]), reverse=True)
    return out


def monthly(cases, r3_rows, lots=None):
    """달별 실적 — 건(이탈 · 경보) · 규격 이탈 의뢰(의뢰번호 + 자재코드 하나 = 1 · 평균도 이탈 / 시료 하나만).
    평균도 이탈 = R3 줄의 값(1·2차 평균)이 그 줄 규격 밖 — 관리도 점(2025 ~ · 공장 미상 없음)에 기대지 않는다(12-15 검증이 잡음)."""
    m = defaultdict(lambda: {"이탈": 0, "경보": 0, "규격이탈_의뢰": {}})
    for c in cases:
        m[c["달"]][c["등급"]] += 1
    for r in r3_rows:
        k = (r["의뢰번호"], r["자재코드"])
        d = m[r["day"][:7]]["규격이탈_의뢰"]
        out_ = (r["하한"] is not None and r["값"] < r["하한"]) or (r["상한"] is not None and r["값"] > r["상한"])
        d[k] = d.get(k, False) or out_
    out = []
    for mon in sorted(m):
        q = m[mon]["규격이탈_의뢰"]
        row = {"달": mon, "이탈": m[mon]["이탈"], "경보": m[mon]["경보"], "규격이탈_의뢰": len(q),
               "규격이탈_평균": sum(q.values()), "규격이탈_시료만": sum(not v for v in q.values())}
        if lots is not None:   # 로트 셈(12-16 (나)) — 그 달 이벤트로
            end = (date.fromisoformat(mon + "-01") + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            row.update({f"로트_{k}": v for k, v in lot_counts(lot_view(lots, mon + "-01", end.isoformat())).items()})
        out.append(row)
    return out


def lot_plant_month(lots):
    """달 × 재질 × 공장 — 로트 수(등급별) · 그 로트들의 규격 이탈 의뢰 수 · 걸린 항목(12-16 (나)). 달 = 이벤트 달."""
    months = sorted({e[0][:7] for L in lots for e in L["이벤트"]})
    out = []
    for mon in months:
        end = (date.fromisoformat(mon + "-01") + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        by = defaultdict(list)
        for r in lot_view(lots, mon + "-01", end.isoformat()):
            by[(r["제품"], r["공장"])].append(r)
        for (prod, plant), rs in sorted(by.items()):
            g = Counter(r["등급"] for r in rs)
            items = []
            for r in rs:
                items += [i for i in r["걸린_항목"] if i not in items]
            out.append({"달": mon, "제품": prod, "공장": plant, "규격_이탈_로트": g["3σ 이탈"] + g["규격 이탈"],
                        "3σ_이탈_로트": g["3σ 이탈"], "3σ_경보_로트": g["3σ 경보"],
                        "규격_이탈_의뢰": sum(r["기간_이탈의뢰"] for r in rs), "걸린_항목": items})
    return out


def plant_summary(rings_all):
    """달 × 재질 × 공장 — 울린 의뢰 수. 같은 의뢰가 이탈에도 울렸으면 이탈로만 센다. 걸린 항목은 건의 것이 아니라 울림 전부."""
    m = defaultdict(lambda: {"이탈": set(), "경보": set(), "항목": []})
    for mon, prod, plant, req, mat, g, it in rings_all:
        m[(mon, prod, plant)][g].add((req, mat))
        if it not in m[(mon, prod, plant)]["항목"]:
            m[(mon, prod, plant)]["항목"].append(it)
    out = []
    for (mon, prod, plant), v in sorted(m.items()):
        out.append({"달": mon, "제품": prod, "공장": plant, "이탈_의뢰": len(v["이탈"]), "경보_의뢰": len(v["경보"] - v["이탈"]),
                    "걸린_항목": [i for i in ITEMS if i in v["항목"]]})
    return out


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
