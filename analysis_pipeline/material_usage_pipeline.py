"""혼련 사용 자재 → 배치·로트 단위 원료 투입 비율 (별도 산출물).

Dataset 에 바로 넣지 않는다. 먼저 산출물로 만들어 상관·분산을 보고한 뒤
사용자 승인을 받아 Dataset 에 반영한다 (혼련물 대기시간과 같은 방식).

배치 경계
---------
원본은 한 배치의 투입 자재가 여러 행에 이어진다. **총중량 또는 혼련시작시각이
적힌 행이 배치 머리행**이고, 이후 자재만 채워진 행은 같은 배치에 속한다.
혼련 Pallet No 로 묶으면 안 된다 — 한 Pallet 에 배치가 여럿 들어간다
(Pallet 단위로 묶으면 3,652 묶음이 되고 합계가 최대 1,599% 까지 부풀려진다).

배치 채택 규칙 (2026-10-27 사용자 승인)
------------------------------------
- 정상: 자재합계 / 총중량 이 90~110% → 사용
- 쪼개진 배치: 같은 (작업일자, 총중량) 조각이 **정확히 2개**이고 합치면
  90~110% → 합쳐서 사용. 작업자가 한 배치의 원료를 두 번에 나눠 입력한 것이다
  (주원료 조각 + 첨가물 조각). 합치지 않고 그냥 쓰면 비율이 완전히 틀린다
  — 자재 1종(바인더)만 든 조각은 바인더 비율이 100% 로 계산된다.
- 조각 불일치: 조각이 3개 이상이거나 짝이 없음 → 제외, 건수 기록.
  같은 날 같은 총중량의 정상 배치가 따로 있는 경우라 조각인지 가릴 수 없다.
- 합계 초과: 110% 초과 → 제외. 자재코드가 한 배치 안에서 중복되는지도 함께
  센다 — 실측 1건(130.1%)은 흑연·폐배토·파연와가 두 번씩 들어간 중복 입력이었다.

재생 원료 3종은 **묶지 않는다** (2026-10-27 사용자 지시). 재활용 단계가 달라
열이력이 다르다: CRECYCLE(폐배토, 혼련 단계 회수·열이력 없음) → CREMGOC(파연와,
성형 후 분쇄·소성 전) → CCRM96(재생원료, 사용 후 분쇄·탈탄 열처리).

CRECYCLE 만 **공정 상태 지표**로도 쓴다. 폐배토는 혼련에서의 이상으로 발생하지만
(비정상), 파연와는 금형교체·불량선별로 일정량이 주기적으로 발생한다.

원료 Lot No 실연결
-----------------
사용자재의 `Lot No` 는 입고검사(0_원료_CFMG.xlsx)의 `Lot No` 와 직접 연결된다.
자재코드는 접두 C(혼련 소비)→T(입고 시험) 변환 후 접미 공장번호(_2=B7)를 떼면
일치한다. 한 칸에 쉼표로 여러 로트가 들어가므로 분해한다(실측: 분해 후 매칭 100%).

사용:
  python -m analysis_pipeline.material_usage_pipeline --config analysis_pipeline/config.json \
      --output-json outputs/.../material_usage/material_usage.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

# 자재 묶음 — 재생 3종은 각각 따로 둔다
# 전융마그네시아 3종(CFMG · CFMR · CFMH)은 모두 정식 원료 — 입도 4종(5-3 · 3-1 · 1- · M) 구성이 같다
# (2026-11-25 사용자 확인: CFMR · CFMH 는 시험 원료가 아니다. CFMR 만 쓴 배치 1,274 · CFMG+CFMR 723 · CFMG+CFMH 427).
GROUPS = {
    "CFMG_5-3mm": ["CCFMG_5-3"],
    "CFMG_3-1mm": ["CCFMG_3-1"],
    "CFMG_1mm이하": ["CCFMG_1-"],
    "CFMG_미분": ["CCFMG_M"],
    "CFMR_5-3mm": ["CCFMR_5-3"],
    "CFMR_3-1mm": ["CCFMR_3-1"],
    "CFMR_1mm이하": ["CCFMR_1-"],
    "CFMR_미분": ["CCFMR_M"],
    "CFMH_5-3mm": ["CCFMH_5-3"],
    "CFMH_3-1mm": ["CCFMH_3-1"],
    "CFMH_1mm이하": ["CCFMH_1-"],
    "CFMH_미분": ["CCFMH_M"],
    "흑연": ["CGRP98_100-", "CGRP98_100+", "CTNGRP", "CXPGRP_CN"],
    "폐배토": ["CRECYCLE"],
    "파연와": ["CREMGOC_4-"],
    "재생MgO": ["CCRM96_5-"],
    "바인더_일액형": ["TKRM-328"],
    "바인더_이액형": ["TPN_L", "TPN_P"],
    "산화방지제": ["TAL_P", "TB4C", "TMGAL_P"],
}
# 시험 원료 — 모델 변수로 쓰지 않고 플래그로만 표시한다
TRIAL_MATERIALS = ["CCFMI"]   # CCFMH 는 정식 원료(2026-11-25 사용자 확인) — 시험 원료는 CCFMI 만
# 개발시험품 현장제조 배합. 사용자재 원본에는 배합코드가 없고 MES 생산버젼(M201)만
# 있으므로 여기서는 판정하지 않는다 — Dataset 의 `배합`(Group 2 성형 모니터링
# 배합코드)으로 가린다. 실측: 2T 로트 4개(251202P0010·P0011 · 251223P0021·P0022).
TRIAL_RECIPES = ["2T"]

COVER_LO, COVER_HI = 0.90, 1.10
CFMG_SIZE = {"CCFMG_5-3": "5-3", "CCFMG_3-1": "3-1", "CCFMG_1-": "1-", "CCFMG_M": "M"}


def text(v):
    return "" if v is None else str(v).strip()


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_dt(v):
    if isinstance(v, datetime):
        return v
    s = text(v)
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
              "%y-%m-%d %H:%M:%S", "%y-%m-%d %H:%M", "%y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def base_code(code: str) -> str:
    """접미 공장번호를 떼어 자재 기본코드로. CCFMG_1-_2 → CCFMG_1-"""
    c = text(code)
    if not c:
        return ""
    for suffix in ("_2", "_6", "_1", "_3", "_4", "_5", "_7"):
        if c.endswith(suffix):
            return c[: -len(suffix)]
    return c


def group_of(code: str) -> str:
    """자재코드 → 묶음 이름. 못 찾으면 ''."""
    b = base_code(code)
    for name, codes in GROUPS.items():
        if b in codes or text(code) in codes:
            return name
    return ""


def read_batches(cfg, log=print, key="material_usage"):
    """원본 → 배치 리스트. 배치 머리행(총중량·혼련시작시각)으로 경계를 잡는다.
    key = "material_usage_binder" 면 바인더유형 판정 전용 범위(1c DB 전체, 사용자 결정 12-09 ①)."""
    schema = core_config.load_schema("material_usage")
    tables = core_sources.load_source(core_config.source_files(cfg, key), schema, log=log)
    batches = []
    skipped = Counter()
    for table in tables:
        cur = None
        for excel_row, row in table.iter_rows():
            total = number(table.value(row, "total_weight"))
            start = as_dt(table.value(row, "knead_start"))
            if total is not None or start is not None:
                cur = {
                    "file": table.file,
                    "excel_row": excel_row,
                    "pallet": table.text(row, "knead_pallet"),
                    "lot": table.text(row, "form_lot"),
                    "product": table.text(row, "product"),
                    "prod_version": table.text(row, "recipe"),
                    "equipment": table.text(row, "equipment"),
                    "shift": table.text(row, "shift"),
                    "work_date": text(table.value(row, "work_date"))[:10],
                    "knead_start": start.isoformat(timespec="minutes") if start else "",
                    "total_weight": total,
                    "order_no": table.text(row, "order_no"),
                    "materials": [],      # [(자재코드, 중량, 수량)]
                    "raw_lots": [],       # [(자재코드, 원료LotNo)]
                }
                batches.append(cur)
            if cur is None:
                skipped["머리행_이전"] += 1
                continue
            code = table.text(row, "used_code")
            if code:
                cur["materials"].append((code, number(table.value(row, "used_weight")),
                                         number(table.value(row, "used_qty"))))
                raw = table.text(row, "raw_lot")
                if raw:
                    for part in raw.split(","):
                        part = part.strip()
                        if part:
                            cur["raw_lots"].append((code, part))
    return batches, skipped


def classify(batches):
    """배치 채택 판정. 쪼개진 배치는 (작업일자, 총중량) 으로 짝을 찾아 합친다."""
    for b in batches:
        b["자재합계"] = float(sum(w for _c, w, _q in b["materials"] if w is not None))
        b["자재종류수"] = len(b["materials"])
        b["자재코드중복"] = len(b["materials"]) - len({c for c, _w, _q in b["materials"]})
        b["합계비율"] = (b["자재합계"] / b["total_weight"]) if b["total_weight"] else None

    key = defaultdict(list)
    for b in batches:
        if b["total_weight"]:
            key[(b["work_date"], round(b["total_weight"], 1))].append(b)

    for b in batches:
        r = b["합계비율"]
        if r is None:
            b["판정"], b["판정사유"] = "제외", "총중량 없음"
            continue
        if COVER_LO <= r <= COVER_HI:
            b["판정"], b["판정사유"] = "사용", "정상"
            b["병합조각수"] = 1
            continue
        if r > COVER_HI:
            b["판정"] = "제외"
            b["판정사유"] = (f"합계 {r * 100:.1f}% 초과"
                            + (f" · 자재코드 중복 {b['자재코드중복']}건" if b["자재코드중복"] else ""))
            continue
        # r < COVER_LO → 쪼개진 배치인지 본다
        grp = key[(b["work_date"], round(b["total_weight"], 1))]
        if len(grp) == 2:
            merged = sum(x["자재합계"] for x in grp)
            mr = merged / b["total_weight"]
            if COVER_LO <= mr <= COVER_HI:
                # 두 조각의 성형 Lot 이 다르면 병합하지 않는다. 합쳐서 한 로트에
                # 넣으면 그 로트의 투입량이 부풀고, 상대 로트는 조각만 남아
                # 합계비율이 90% 아래로 떨어진다(실측 260413P0005 80.7%).
                # 같은 날 같은 총중량이어도 다른 로트로 나간 배치라면 조각이
                # 아니라 별개 배치일 수 있어 가릴 수 없다.
                lots = {x["lot"] for x in grp}
                if len(lots) == 1:
                    b["판정"], b["판정사유"] = "병합", f"조각 2개 합계 {mr * 100:.1f}%"
                    b["병합상대"] = [x["pallet"] for x in grp if x is not b]
                    b["병합후_합계"] = merged
                    b["병합후_비율"] = mr
                    continue
                b["판정"] = "제외"
                b["판정사유"] = (f"합계 {r * 100:.1f}% 미달 · 조각 2개이나 성형Lot 다름"
                                f" ({' / '.join(sorted(lots))})")
                continue
        b["판정"] = "제외"
        b["판정사유"] = f"합계 {r * 100:.1f}% 미달 · 조각 {len(grp)}개"
    return batches


def merge_pairs(batches):
    """병합 판정 배치를 하나로 합친다. 머리 조각(엑셀행이 앞선 쪽)에 모은다."""
    key = defaultdict(list)
    for b in batches:
        if b["판정"] == "병합":
            key[(b["work_date"], round(b["total_weight"], 1), b["lot"])].append(b)
    used = []
    for grp in key.values():
        grp.sort(key=lambda x: (x["file"], x["excel_row"]))
        head, tail = grp[0], grp[1:]
        rec = dict(head)
        rec["materials"] = list(head["materials"])
        rec["raw_lots"] = list(head["raw_lots"])
        for t in tail:
            rec["materials"].extend(t["materials"])
            rec["raw_lots"].extend(t["raw_lots"])
        rec["자재합계"] = float(sum(w for _c, w, _q in rec["materials"] if w is not None))
        rec["자재종류수"] = len(rec["materials"])
        rec["합계비율"] = rec["자재합계"] / rec["total_weight"]
        rec["병합조각수"] = len(grp)
        rec["병합_pallet"] = [x["pallet"] for x in grp]
        used.append(rec)
    return used


def ratios(materials, denom):
    """자재 묶음별 비율(%). 분모는 배치 총중량 — 투입 실제량이어야 한다."""
    acc = defaultdict(float)
    unknown = 0.0
    for code, w, _q in materials:
        if w is None:
            continue
        g = group_of(code)
        if g:
            acc[g] += w
        else:
            unknown += w
    out = {f"원료_{g}_비율": round(acc[g] / denom * 100, 4) for g in GROUPS if acc[g] > 0}
    for g in GROUPS:
        out.setdefault(f"원료_{g}_비율", 0.0)
    out["원료_미분류_비율"] = round(unknown / denom * 100, 4)
    return out


def trial_flags(batch):
    codes = [base_code(c) for c, _w, _q in batch["materials"]]
    trial_mat = sorted({c for c in codes if any(c.startswith(t) for t in TRIAL_MATERIALS)})
    return {
        "시험원료_사용": "Y" if trial_mat else "N",
        "시험원료_코드": " | ".join(trial_mat),
        "개발시험배합": "확인필요",  # 생산버젼으로는 판정 불가 — Dataset 의 배합(G2 배합코드)으로 가린다
    }


def read_cfmg_inbound(cfg):
    """입고검사 원료 LotNo → [(자재코드, 채취일)]. 실연결 시간차 산출용."""
    # 실연결 대상 = material_inbound(CFMG · CFMH · CFMR, 2026-11-25). 없으면 예전처럼 material_cfmg.
    key = "material_inbound" if "material_inbound" in cfg.get("sources", {}) else "material_cfmg"
    if key not in cfg.get("sources", {}):
        return {}
    schema = core_config.load_schema("material_cfmg")
    tables = core_sources.load_source(core_config.source_files(cfg, key), schema,
                                      log=lambda m: None)
    out = defaultdict(list)
    for table in tables:
        for _excel_row, row in table.iter_rows():
            lot = table.text(row, "lot")
            code = table.text(row, "size")
            d = as_dt(table.value(row, "sample_date"))
            if lot and d:
                out[lot].append((code, d))
    return out


def link_raw_lots(batches, inbound):
    """원료 LotNo 실연결: 자재코드 C→T 변환 후 입고 채취일과 시간차 산출."""
    rows, lag_all = [], []
    matched = unmatched = 0
    for b in batches:
        t = as_dt(b["knead_start"]) or as_dt(b["work_date"])
        if t is None:
            continue
        for code, raw in b["raw_lots"]:
            # 사용자재 코드 C… ↔ 입고검사 코드 T… (CCFMG→TCFMG · CCFMH→TCFMH · CCFMR→TCFMR)
            bc = base_code(code)
            want = "T" + bc[1:] if bc.startswith("CCFM") else bc
            recs = inbound.get(raw)
            if not recs:
                unmatched += 1
                continue
            cand = [d for c, d in recs if c == want] or [d for _c, d in recs]
            if not cand:
                unmatched += 1
                continue
            matched += 1
            lag = (t - max(cand)).total_seconds() / 86400
            lag_all.append(lag)
            rows.append([b["lot"], b["pallet"], base_code(code), raw,
                         max(cand).strftime("%Y-%m-%d"), t.strftime("%Y-%m-%d %H:%M"),
                         round(lag, 2)])
    stat = {}
    if lag_all:
        a = np.array(lag_all)
        stat = {
            "건수": len(a), "중앙": round(float(np.median(a)), 2),
            "평균": round(float(a.mean()), 2), "표준편차": round(float(a.std()), 2),
            "P5": round(float(np.percentile(a, 5)), 2),
            "P95": round(float(np.percentile(a, 95)), 2),
            "최소": round(float(a.min()), 2), "최대": round(float(a.max()), 2),
            "창_t45_t0_적중률": round(float(((a >= 0) & (a < 45)).mean()), 4),
            "구창_t90_t30_적중률": round(float(((a >= 30) & (a < 90)).mean()), 4),
        }
    return rows, {"매칭": matched, "미매칭": unmatched, "시간차": stat}


def by_lot(used):
    """로트 단위 집계: 배치 중량으로 가중한 비율 + 플래그."""
    per = defaultdict(list)
    for b in used:
        if b["lot"]:
            per[b["lot"]].append(b)
    out = []
    for lot, bs in sorted(per.items()):
        denom = sum(b["total_weight"] for b in bs)
        acc = defaultdict(float)
        unknown = 0.0
        for b in bs:
            for code, w, _q in b["materials"]:
                if w is None:
                    continue
                g = group_of(code)
                if g:
                    acc[g] += w
                else:
                    unknown += w
        rec = {
            "로트번호": lot,
            "제품": bs[0]["product"],
            "생산버젼": bs[0]["prod_version"],
            "설비": " | ".join(sorted({b["equipment"] for b in bs if b["equipment"]})),
            "배치수": len(bs),
            "총중량합": round(denom, 1),
            "자재합계합": round(sum(b["자재합계"] for b in bs), 1),
            "병합배치수": sum(1 for b in bs if b.get("병합조각수", 1) > 1),
            "원료_자재종류수_중앙": float(np.median([b["자재종류수"] for b in bs])),
            "원료_합계비율": round(sum(b["자재합계"] for b in bs) / denom * 100, 4) if denom else None,
            "원료_Lot추적_비율": round(
                sum(len(b["raw_lots"]) for b in bs)
                / max(1, sum(b["자재종류수"] for b in bs)) * 100, 2),
        }
        for g in GROUPS:
            rec[f"원료_{g}_비율"] = round(acc[g] / denom * 100, 4) if denom else None
        rec["원료_미분류_비율"] = round(unknown / denom * 100, 4) if denom else None
        tf = [trial_flags(b) for b in bs]
        rec["시험원료_사용"] = "Y" if any(x["시험원료_사용"] == "Y" for x in tf) else "N"
        rec["시험원료_코드"] = " | ".join(sorted({c for x in tf for c in x["시험원료_코드"].split(" | ") if c}))
        rec["개발시험배합"] = "확인필요"  # Dataset 의 배합으로 가린다 (사용자재에 배합코드 없음)
        out.append(rec)
    return out


def dispersion(lot_rows):
    """변수별 변동계수 — 로트마다 거의 같은 변수는 모델에 쓸모가 없다."""
    cols = [f"원료_{g}_비율" for g in GROUPS] + ["원료_합계비율", "원료_Lot추적_비율"]
    out = []
    for c in cols:
        v = [r[c] for r in lot_rows if r.get(c) not in (None, 0.0)]
        if len(v) < 10:
            out.append([c, len(v), None, None, None, None, None])
            continue
        a = np.array(v, dtype=float)
        med = float(np.median(a))
        sd = float(a.std())
        out.append([c, len(v), round(med, 4), round(float(np.percentile(a, 10)), 4),
                    round(float(np.percentile(a, 90)), 4), round(sd, 4),
                    round(sd / med * 100, 2) if med else None])
    return out


# 바인더유형 실투입 판정 (2026-11-24 사용자 승인) — 일액형·이액형을 배합코드가 아니라
# 실제로 투입한 바인더 자재로 가린다. 판정 근거는 **그 성형 Lot 으로 기록된 모든 자재 줄**
# (채택·병합·제외 배치 전부)이다. 비율이 아니라 「들어갔나」만 보므로 조각 상태와 무관하다.
# 바인더 줄이 다른 Lot 조각에 기록된 경우는 기록된 Lot 의 근거가 된다(원본 그대로).
BINDER_ONE = set(GROUPS["바인더_일액형"])
BINDER_TWO = set(GROUPS["바인더_이액형"])


def binder_kind(codes) -> str:
    """기본 자재코드 집합 → 일액형 / 이액형 / 혼재 / 미상."""
    one, two = bool(codes & BINDER_ONE), bool(codes & BINDER_TWO)
    if one and two:
        return "혼재"
    if one:
        return "일액형"
    if two:
        return "이액형"
    return "미상"


def binder_mixed_lots(batches, binder_rows):
    """바인더 혼재 로트 → 목록. 로트마다 혼련 배치(채택 · 병합 · 제외 전부)를 시각 순으로 보고 일액형 · 이액형 · 혼재 배치 수,
    처음 · 마지막 혼련, 바인더가 바뀐 횟수, 설비를 센다. 반환 (머리글, 행)."""
    mixed = {(r["로트번호"], r["제품"]) for r in binder_rows if r["바인더유형_실투입"] == "혼재"}
    per = defaultdict(list)
    for b in batches:
        for lot in [x.strip() for x in str(b["lot"] or "").split(",") if x.strip()]:
            if (lot, b["product"]) in mixed:
                per[(lot, b["product"])].append(b)
    heads = ["로트번호", "제품", "혼련배치수", "일액형배치", "이액형배치", "혼재배치", "바인더없는배치", "바인더전환횟수",
             "처음혼련", "마지막혼련", "설비", "판정별배치"]
    rows = []
    for key in sorted(per):
        bs = sorted(per[key], key=lambda b: b["knead_start"] or "")
        kinds = [binder_kind({base_code(c) for c, _w, _q in b["materials"]}) for b in bs]
        seq = [k for k in kinds if k != "미상"]
        c = Counter(kinds)
        rows.append([key[0], key[1], len(bs), c["일액형"], c["이액형"], c["혼재"], c["미상"],
                     sum(1 for i in range(len(seq) - 1) if seq[i] != seq[i + 1]),
                     bs[0]["knead_start"], bs[-1]["knead_start"],
                     " | ".join(sorted({b["equipment"] for b in bs})),
                     " · ".join(f"{k} {v}" for k, v in sorted(Counter(b.get("판정", "") for b in bs).items()))])
    return heads, rows


def binder_by_lot(batches, used):
    """성형 Lot → 바인더 실투입 판정. 배치 비율 분모는 채택 배치(사용 + 병합 후)."""
    # 성형 Lot 칸에 쉼표로 두 로트가 적힌 배치(예: 240311P0046,240311P0047)는 두 로트 모두에
    # 들어간 것이므로 각 로트의 근거로 넣는다. 키는 (로트, 제품) — 제품이 섞이지 않게 한다.
    def lots_of(b):
        return [x.strip() for x in str(b["lot"] or "").split(",") if x.strip()]

    per_lot_codes = defaultdict(set)
    nobind_rows = Counter()
    for b in batches:
        codes = {base_code(c) for c, _w, _q in b["materials"]}
        for lot in lots_of(b):
            key = (lot, b["product"])
            per_lot_codes[key] |= codes & (BINDER_ONE | BINDER_TWO)
            if not codes & (BINDER_ONE | BINDER_TWO):
                nobind_rows[key] += 1
    adopted = defaultdict(Counter)
    for b in used:
        kind = binder_kind({base_code(c) for c, _w, _q in b["materials"]})
        for lot in lots_of(b):
            adopted[(lot, b["product"])][kind] += 1
    out = []
    for key in sorted(per_lot_codes):
        lot, product = key
        kinds = adopted.get(key, Counter())
        n_bind = kinds["일액형"] + kinds["이액형"] + kinds["혼재"]
        out.append({
            "로트번호": lot,
            "제품": product,
            "바인더유형_실투입": binder_kind(per_lot_codes[key]),
            "바인더자재": " | ".join(sorted(per_lot_codes[key])),
            "채택배치수": sum(kinds.values()),
            "일액형배치": kinds["일액형"],
            "이액형배치": kinds["이액형"],
            "혼재배치": kinds["혼재"],
            "바인더없는배치": kinds["미상"],
            "바인더없는조각": nobind_rows[key],
            "이액형_배치비율": round((kinds["이액형"] + kinds["혼재"]) / n_bind * 100, 2) if n_bind else None,
        })
    return out


# 실투입 원료 물성(2026-11-25 사용자 결정 (가)) — 원료 종류 · 물성 항목
FAMILIES = ["CFMG", "CFMR", "CFMH"]
INBOUND_ATTRS = ["MgO", "SiO2", "CaO", "Fe2O3", "Al2O3", "IgLoss", "bulk_density", "porosity", "absorption"]
INBOUND_LABEL = {"MgO": "MgO", "SiO2": "SiO2", "CaO": "CaO", "Fe2O3": "Fe2O3", "Al2O3": "Al2O3",
                 "IgLoss": "IgLoss", "bulk_density": "부피비중", "porosity": "기공율", "absorption": "흡수율"}


def read_inbound_quality(cfg):
    """입고검사 → {(원료 Lot, 자재코드 T…): {물성: 검사번호 평균}}. 값은 원본 그대로 평균만 낸다."""
    key = "material_inbound" if "material_inbound" in cfg.get("sources", {}) else "material_cfmg"
    if key not in cfg.get("sources", {}):
        return {}
    schema = core_config.load_schema("material_cfmg")
    tables = core_sources.load_source(core_config.source_files(cfg, key), schema, log=lambda m: None)
    acc = defaultdict(lambda: defaultdict(list))
    for table in tables:
        for _excel_row, row in table.iter_rows():
            lot, code = table.text(row, "lot"), table.text(row, "size")
            if not lot or not code:
                continue
            for a in INBOUND_ATTRS:
                if table.has_role(a):
                    v = number(table.value(row, a))
                    if v is not None:
                        acc[(lot, code)][a].append(v)
    return {k: {a: float(np.mean(v)) for a, v in d.items()} for k, d in acc.items()}


def inbound_by_lot(used, quality):
    """성형 로트별 실투입 원료 물성: 그 로트가 쓴 원료 Lot 의 입고 성적을 투입 중량으로 가중 평균.

    자재 줄 하나(코드 · 중량)에 원료 Lot 이 여럿 적히면 Lot 별 투입량이 없으므로 중량을 Lot 수로 나눈다.
    입고 성적이 없는 Lot 은 빼고, 원료 종류별 '연결 중량 비율'(성적 있는 중량 / 그 종류 투입 중량)을 함께 남긴다.
    """
    per = defaultdict(lambda: {f: {"w": 0.0, "w_link": 0.0, "acc": defaultdict(float), "wa": defaultdict(float)}
                               for f in FAMILIES})
    for b in used:
        if not b["lot"]:
            continue
        # 같은 자재코드 줄이 한 배치에 여럿이면(자재코드중복) 중량을 합치고 그 코드의 Lot 목록 전체에 나눈다
        w_by_code = defaultdict(float)
        for code, w, _q in b["materials"]:
            if w is not None:
                w_by_code[code] += w
        lots_by_code = defaultdict(list)
        for code, raw in b["raw_lots"]:
            lots_by_code[code].append(raw)
        for code, w in w_by_code.items():
            bc = base_code(code)
            fam = next((f for f in FAMILIES if bc.startswith("C" + f)), None)
            if fam is None:
                continue
            ent = per[b["lot"]][fam]
            ent["w"] += w
            raws = lots_by_code.get(code) or []
            if not raws:
                continue
            share = w / len(raws)
            want = "T" + bc[1:]
            for raw in raws:
                q = quality.get((raw, want))
                if not q:
                    continue
                ent["w_link"] += share
                for a, v in q.items():
                    ent["acc"][a] += v * share
                    ent["wa"][a] += share
    out = {}
    for lot, fams in per.items():
        rec = {}
        for f in FAMILIES:
            e = fams[f]
            rec[f"원료실투입_{f}_연결중량비율"] = round(e["w_link"] / e["w"] * 100, 2) if e["w"] else None
            for a in INBOUND_ATTRS:
                rec[f"원료실투입_{f}_{INBOUND_LABEL[a]}"] = (round(e["acc"][a] / e["wa"][a], 4)
                                                         if e["wa"][a] else None)
        out[lot] = rec
    return out


def main():
    parser = argparse.ArgumentParser(description="혼련 사용 자재 → 원료 투입 비율")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--project-dir")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    if args.project_dir:
        cfg["project_dir"] = str(Path(args.project_dir).resolve())

    batches, skipped = read_batches(cfg, log=lambda m: None)
    classify(batches)
    used = [b for b in batches if b["판정"] == "사용"] + merge_pairs(batches)
    excluded = [b for b in batches if b["판정"] == "제외"]

    lot_rows = by_lot(used)
    quality = read_inbound_quality(cfg)
    inbound_props = inbound_by_lot(used, quality)
    for r in lot_rows:
        r.update(inbound_props.get(r["로트번호"]) or
                 {f"원료실투입_{f}_{x}": None for f in FAMILIES
                  for x in ["연결중량비율"] + [INBOUND_LABEL[a] for a in INBOUND_ATTRS]})
    inbound = read_cfmg_inbound(cfg)
    link_rows, link_scope = link_raw_lots(used, inbound)

    batch_headers = ["파일", "엑셀행", "혼련Pallet", "성형Lot", "제품", "생산버젼", "설비", "근무조",
                     "작업일자", "혼련시작", "총중량", "자재합계", "자재종류수", "합계비율",
                     "판정", "판정사유", "병합조각수"]
    batch_rows = [[b["file"], b["excel_row"], b["pallet"], b["lot"], b["product"], b["prod_version"],
                   b["equipment"], b["shift"], b["work_date"], b["knead_start"],
                   b["total_weight"], round(b["자재합계"], 1), b["자재종류수"],
                   round(b["합계비율"] * 100, 2) if b["합계비율"] is not None else None,
                   b["판정"], b["판정사유"], b.get("병합조각수", 1)]
                  for b in sorted(batches, key=lambda x: (x["file"], x["excel_row"]))]

    lot_headers = list(lot_rows[0].keys()) if lot_rows else []
    # 바인더유형 실투입 판정은 1c 를 (가-1) 범위 밖까지 본다(2026-12-09 사용자 결정 ① — 모든 제품).
    # 원료 비율 · 혼련 조건 등 다른 집계는 지금 범위 그대로. config.db_sources 에 material_usage_binder 가 있을 때만.
    if "material_usage_binder" in (cfg.get("db_sources") or {}):
        wide, _sk = read_batches(cfg, log=lambda m: None, key="material_usage_binder")
        classify(wide)
        wide_used = [b for b in wide if b["판정"] == "사용"] + merge_pairs(wide)
        binder_rows = binder_by_lot(wide, wide_used)
    else:
        binder_rows = binder_by_lot(batches, used)
    binder_headers = list(binder_rows[0].keys()) if binder_rows else []
    # 바인더 혼재 로트 목록(2026-12-09 사용자 요청 — 지시하면 로트 · 제품 · 혼련 배치 수를 보여 줄 수 있게).
    # 한 로트 안에서 일액형 배치와 이액형 배치가 섞인 로트 · 배치 안에 두 바인더가 다 든 로트. 배합은 Dataset 이 붙인다.
    mixed_src = wide if "material_usage_binder" in (cfg.get("db_sources") or {}) else batches
    mixed_headers, mixed_rows = binder_mixed_lots(mixed_src, binder_rows)
    data = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "batch_headers": batch_headers,
        "batches": batch_rows,
        "lot_headers": lot_headers,
        "lots": [[r[h] for h in lot_headers] for r in lot_rows],
        "binder_headers": binder_headers,
        "binder_lots": [[r[h] for h in binder_headers] for r in binder_rows],
        "binder_mixed_headers": mixed_headers,
        "binder_mixed": mixed_rows,
        "raw_lot_link_headers": ["성형Lot", "혼련Pallet", "자재코드", "원료LotNo",
                                 "입고채취일", "혼련시각", "시간차일"],
        "raw_lot_link": link_rows,
        "dispersion_headers": ["변수", "로트수", "중앙", "P10", "P90", "표준편차", "변동계수%"],
        "dispersion": dispersion(lot_rows),
        "groups": {g: GROUPS[g] for g in GROUPS},
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["배치 경계", "총중량 또는 혼련시작시각이 적힌 행이 배치 머리행. 혼련 Pallet No 로 묶지 않는다 — 한 Pallet 에 배치가 여럿 들어간다"],
            ["채택", f"자재합계/총중량 이 {COVER_LO * 100:.0f}~{COVER_HI * 100:.0f}% 인 배치"],
            ["쪼개진 배치", "같은 (작업일자, 총중량) 조각이 정확히 2개이고, **성형 Lot 이 같고**, 합치면 90~110% → 병합. 작업자가 주원료·첨가물을 나눠 입력한 것"],
            ["조각이나 Lot 다름", "조각 2개로 합계는 맞지만 성형 Lot 이 다르면 병합하지 않고 제외한다. 합치면 한 로트의 투입량이 부풀고 상대 로트는 조각만 남는다"],
            ["제외", "조각 3개 이상·짝 없음·합계 110% 초과. 건수와 사유를 기록한다"],
            ["비율 분모", "배치 총중량. 조각을 합치지 않으면 자재 1종 조각이 비율 100% 로 계산된다"],
            ["재생 원료", "폐배토(CRECYCLE)·파연와(CREMGOC_4-)·재생MgO(CCRM96_5-) 를 묶지 않는다 — 재활용 단계가 달라 열이력이 다르다"],
            ["폐배토", "혼련 이상으로 발생(비정상) → 공정 상태 지표로도 쓴다. 파연와는 금형교체·불량선별로 주기적 발생이라 원료 변수로만 쓴다"],
            ["시험 원료", "CCFMI(98.3%급) 만 플래그로 표시하고 모델 변수로 쓰지 않는다. CCFMH · CCFMR 은 정식 원료 — CFMG 와 같이 입도별 비율로 집계(2026-11-25 사용자 확인)"],
            ["배합", "사용자재 원본에는 배합코드가 없다 — MES 생산버젼(M-25FR 전 기간 'M201' 단일)만 있다. 개발시험배합(2T) 판정은 Dataset 의 '배합'(G2 성형 모니터링 배합코드) 으로 한다"],
            ["로트 집계", "배치 총중량으로 가중. 반복 행끼리 조인하지 않는다"],
            ["바인더유형 실투입", "성형 Lot 으로 기록된 모든 자재 줄(채택·병합·제외 배치 전부)에서 TKRM-328 만 → 일액형, TPN_L·TPN_P 만 → 이액형, 둘 다 → 혼재, 없음 → 미상. 들어갔나만 보므로 조각 상태와 무관. 이액형_배치비율 분모 = 채택 배치(사용 + 병합 후) 중 바인더가 있는 배치 (2026-11-24 사용자 승인)"],
            ["원료 Lot 실연결", "사용자재 Lot No(쉼표 분해) = 입고검사 Lot No(CFMG · CFMR · CFMH). 자재코드는 C→T 변환 후 접미 공장번호 제거. 2025-11 부터 입력"],
            ["실투입 원료 물성", "로트가 실제로 쓴 원료 Lot 의 입고 성적(원료 Lot+자재코드의 검사번호 평균)을 그 Lot 이 적힌 자재 줄의 투입 중량으로 가중 평균. 원료 종류(CFMG·CFMR·CFMH)별. 한 자재 줄에 원료 Lot 이 여럿이면 중량을 Lot 수로 나눈다(Lot 별 투입량 미기재). 입고 성적이 없는 Lot 은 빼고 연결 중량 비율로 기록(2026-11-25 사용자 결정)"],
        ],
        "scope": {
            "배치_전체": len(batches),
            "배치_사용": sum(1 for b in batches if b["판정"] == "사용"),
            "배치_병합": sum(1 for b in batches if b["판정"] == "병합"),
            "병합후_배치": len(merge_pairs(batches)),
            "배치_제외": len(excluded),
            "제외_사유": dict(Counter(b["판정사유"].split(" · ")[0].split("%")[0][:12] for b in excluded)),
            "자재코드중복_배치": sum(1 for b in batches if b["자재코드중복"] > 0),
            "로트수": len(lot_rows),
            "제품별_로트": dict(Counter(r["제품"] for r in lot_rows)),
            "시험원료_로트": sum(1 for r in lot_rows if r["시험원료_사용"] == "Y"),
            "개발시험배합_로트": "확인필요 — 사용자재 원본에 배합코드 없음(생산버젼 M201 단일). Dataset 의 배합으로 가린다",
            "원료Lot_실연결": link_scope,
            "바인더_실투입_로트": dict(Counter(r["바인더유형_실투입"] for r in binder_rows)),
            "바인더없는_조각": sum(r["바인더없는조각"] for r in binder_rows),
            "머리행_이전_행": skipped.get("머리행_이전", 0),
        },
    }
    out = Path(args.output_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(data["scope"], ensure_ascii=False))


if __name__ == "__main__":
    main()
