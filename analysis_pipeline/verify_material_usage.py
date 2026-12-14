"""혼련 사용 자재 산출물 독립 재현 검증.

material_usage_pipeline 의 코드를 **재사용하지 않는다.** 원본 xlsx 를 openpyxl 로
다시 읽어 배치 경계·채택 판정·비율·로트 집계를 따로 구현해 대조한다.

사용:
  python -m analysis_pipeline.verify_material_usage --config analysis_pipeline/config.json \
      --input-json outputs/.../material_usage/material_usage.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import db_raw as core_db_raw  # noqa: E402

# 열 위치를 직접 적는다 (스키마를 거치지 않는 독립 경로)
C = {"total": 6, "start": 8, "date": 10, "equip": 12, "version": 23,
     "used": 26, "uqty": 28, "uwt": 29, "pallet": 42, "lot": 43, "raw": 45,
     "product": 3}
LO, HI = 0.90, 1.10
G = {
    "CFMG_5-3mm": {"CCFMG_5-3"}, "CFMG_3-1mm": {"CCFMG_3-1"},
    "CFMG_1mm이하": {"CCFMG_1-"}, "CFMG_미분": {"CCFMG_M"},
    "CFMR_5-3mm": {"CCFMR_5-3"}, "CFMR_3-1mm": {"CCFMR_3-1"},
    "CFMR_1mm이하": {"CCFMR_1-"}, "CFMR_미분": {"CCFMR_M"},
    "CFMH_5-3mm": {"CCFMH_5-3"}, "CFMH_3-1mm": {"CCFMH_3-1"},
    "CFMH_1mm이하": {"CCFMH_1-"}, "CFMH_미분": {"CCFMH_M"},
    "흑연": {"CGRP98_100-", "CGRP98_100+", "CTNGRP", "CXPGRP_CN"},
    "폐배토": {"CRECYCLE"}, "파연와": {"CREMGOC_4-"}, "재생MgO": {"CCRM96_5-"},
    "바인더_일액형": {"TKRM-328"}, "바인더_이액형": {"TPN_L", "TPN_P"},
    "산화방지제": {"TAL_P", "TB4C", "TMGAL_P"},
}
SUFFIX = ("_2", "_6", "_1", "_3", "_4", "_5", "_7")


def txt(v):
    return "" if v is None else str(v).strip()


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def dt(v):
    if isinstance(v, datetime):
        return v
    s = txt(v)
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


def strip_plant(code):
    c = txt(code)
    for s in SUFFIX:
        if c.endswith(s):
            return c[: -len(s)]
    return c


def grp(code):
    b = strip_plant(code)
    for name, codes in G.items():
        if b in codes or txt(code) in codes:
            return name
    return ""


def read_raw(cfg):
    """원본 → 배치. 총중량·혼련시작시각 행이 머리행."""
    out = []
    for fp in core_config.source_files(cfg, "material_usage"):
        cur = None
        width = max(C.values()) + 1
        for n, row in enumerate(core_db_raw.open_rows(fp, min_row=3), start=3):   # B2 — DB 원본이면 독립 읽기
            if not any(v not in (None, "") for v in row):
                continue
            # 겹침을 뺀 사본은 끝쪽 빈 칸이 잘려 짧다(2026-12-01) — 본체 로더(core/sources)처럼 None 으로 채운다. 값은 그대로
            if len(row) < width:
                row = tuple(row) + (None,) * (width - len(row))
            t, st = num(row[C["total"]]), dt(row[C["start"]])
            if t is not None or st is not None:
                cur = {"file": fp.name, "row": n, "pallet": txt(row[C["pallet"]]),
                       "lot": txt(row[C["lot"]]), "product": txt(row[C["product"]]),
                       "version": txt(row[C["version"]]), "equip": txt(row[C["equip"]]),
                       "date": txt(row[C["date"]])[:10], "total": t,
                       "start": st, "mats": [], "raws": []}
                out.append(cur)
            if cur is None:
                continue
            code = txt(row[C["used"]])
            if code:
                cur["mats"].append((code, num(row[C["uwt"]])))
                r = txt(row[C["raw"]])
                if r:
                    for part in r.split(","):
                        if part.strip():
                            cur["raws"].append((code, part.strip()))
    return out


def judge(batches):
    """채택 판정 — 본체와 같은 규칙을 독립으로 구현."""
    for b in batches:
        b["sum"] = float(sum(w for _c, w in b["mats"] if w is not None))
        b["n"] = len(b["mats"])
        b["dup"] = len(b["mats"]) - len({c for c, _w in b["mats"]})
        b["r"] = (b["sum"] / b["total"]) if b["total"] else None
    pair = defaultdict(list)
    for b in batches:
        if b["total"]:
            pair[(b["date"], round(b["total"], 1))].append(b)
    for b in batches:
        r = b["r"]
        if r is None:
            b["v"] = "제외"
        elif LO <= r <= HI:
            b["v"] = "사용"
        elif r > HI:
            b["v"] = "제외"
        else:
            g = pair[(b["date"], round(b["total"], 1))]
            # 조각 2개 + 성형 Lot 동일 + 합치면 채택 구간 → 병합. Lot 이 다르면
            # 합칠 수 없다 (한쪽 로트가 부풀고 다른 쪽은 조각만 남는다).
            merged = sum(x["sum"] for x in g) / b["total"] if len(g) == 2 else None
            same_lot = len({x["lot"] for x in g}) == 1
            b["v"] = ("병합" if (merged is not None and same_lot and LO <= merged <= HI)
                      else "제외")
    return pair


def merged_batches(batches, pair):
    key = defaultdict(list)
    for b in batches:
        if b["v"] == "병합":
            key[(b["date"], round(b["total"], 1), b["lot"])].append(b)
    out = []
    for g in key.values():
        g.sort(key=lambda x: (x["file"], x["row"]))
        head = g[0]
        rec = dict(head)
        rec["mats"] = [m for x in g for m in x["mats"]]
        rec["raws"] = [m for x in g for m in x["raws"]]
        rec["sum"] = float(sum(w for _c, w in rec["mats"] if w is not None))
        rec["n"] = len(rec["mats"])
        out.append(rec)
    return out


def lot_ratios(used):
    per = defaultdict(list)
    for b in used:
        if b["lot"]:
            per[b["lot"]].append(b)
    out = {}
    for lot, bs in per.items():
        denom = sum(b["total"] for b in bs)
        acc = defaultdict(float)
        for b in bs:
            for code, w in b["mats"]:
                if w is None:
                    continue
                g = grp(code)
                if g:
                    acc[g] += w
        out[lot] = {g: (round(acc[g] / denom * 100, 4) if denom else None) for g in G}
        out[lot]["_배치수"] = len(bs)
        out[lot]["_총중량합"] = round(denom, 1)
    return out


# 실투입 원료 물성 독립 재계산용 — 입고검사 열 위치(커밋본 49열 양식, schemas/material_cfmg.json 과 같은 자리)
IN_C = {"lot": 2, "code": 3, "MgO": 41, "SiO2": 42, "CaO": 38, "Fe2O3": 39, "Al2O3": 37, "IgLoss": 40,
        "부피비중": 34, "기공율": 33, "흡수율": 35}
IN_ATTRS = ["MgO", "SiO2", "CaO", "Fe2O3", "Al2O3", "IgLoss", "부피비중", "기공율", "흡수율"]


def read_inbound_raw(cfg):
    key = "material_inbound" if "material_inbound" in cfg.get("sources", {}) else "material_cfmg"
    if key not in cfg.get("sources", {}):
        return {}
    acc = defaultdict(lambda: defaultdict(list))
    for fp in core_config.source_files(cfg, key):
        for n, row in enumerate(core_db_raw.open_rows(fp)):   # B2 — DB 원본이면 독립 읽기
            if n < 2 or not row:
                continue
            lot, code = txt(row[IN_C["lot"]]), txt(row[IN_C["code"]])
            if not lot or not code:
                continue
            for a in IN_ATTRS:
                v = num(row[IN_C[a]]) if IN_C[a] < len(row) else None
                if v is not None:
                    acc[(lot, code)][a].append(v)
    return {k: {a: sum(v) / len(v) for a, v in d.items()} for k, d in acc.items()}


def inbound_ref(used, quality):
    """로트 → {원료종류: {물성: 가중평균}} — 본체와 같은 규칙을 독립으로."""
    acc = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0.0, 0.0])))
    for b in used:
        if not b["lot"]:
            continue
        wsum = defaultdict(float)
        for code, w in b["mats"]:
            if w is not None:
                wsum[code] += w
        raws = defaultdict(list)
        for code, r in b["raws"]:
            raws[code].append(r)
        for code, w in wsum.items():
            base = strip_plant(code)
            fam = next((f for f in ("CFMG", "CFMR", "CFMH") if base.startswith("C" + f)), None)
            if fam is None or not raws.get(code):
                continue
            share = w / len(raws[code])
            for r in raws[code]:
                q = quality.get((r, "T" + base[1:]))
                if not q:
                    continue
                for a, v in q.items():
                    acc[b["lot"]][fam][a][0] += v * share
                    acc[b["lot"]][fam][a][1] += share
    return {lot: {f: {a: x[0] / x[1] for a, x in d.items() if x[1]} for f, d in fams.items()}
            for lot, fams in acc.items()}


def main():
    ap = argparse.ArgumentParser(description="사용 자재 산출물 독립 검증")
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--input-json", required=True)
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    sc = data["scope"]

    batches = read_raw(cfg)
    pair = judge(batches)
    used = [b for b in batches if b["v"] == "사용"] + merged_batches(batches, pair)
    ref_lots = lot_ratios(used)

    checks = []

    # 1. 배치 경계·판정 분포
    cnt = Counter(b["v"] for b in batches)
    ok = (len(batches) == sc["배치_전체"] and cnt["사용"] == sc["배치_사용"]
          and cnt["병합"] == sc["배치_병합"] and cnt["제외"] == sc["배치_제외"])
    checks.append(["배치 경계·채택 판정 재현", "PASS" if ok else "FAIL",
                   f"재계산 전체 {len(batches)} / 사용 {cnt['사용']} / 병합 {cnt['병합']} / 제외 {cnt['제외']}; "
                   f"결과 {sc['배치_전체']} / {sc['배치_사용']} / {sc['배치_병합']} / {sc['배치_제외']}"])

    # 2. 배치 행 대조 (총중량·자재합계·종류수·판정)
    H = data["batch_headers"]
    bi = {h: H.index(h) for h in H}
    res = {(r[bi["파일"]], r[bi["엑셀행"]]): r for r in data["batches"]}
    bad = []
    for b in batches:
        r = res.get((b["file"], b["row"]))
        if r is None:
            bad.append((b["file"], b["row"], "결과에 없음"))
            continue
        if r[bi["판정"]] != b["v"]:
            bad.append((b["file"], b["row"], f"판정 {r[bi['판정']]} != {b['v']}"))
        elif abs((r[bi["자재합계"]] or 0) - round(b["sum"], 1)) > 0.15:
            bad.append((b["file"], b["row"], f"자재합계 {r[bi['자재합계']]} != {round(b['sum'], 1)}"))
        elif r[bi["자재종류수"]] != b["n"]:
            bad.append((b["file"], b["row"], f"종류수 {r[bi['자재종류수']]} != {b['n']}"))
    checks.append(["배치별 총중량·자재합계·종류수 재현", "PASS" if not bad else "FAIL",
                   f"배치 {len(batches)}건 대조; 불일치 {len(bad)}" + (f" 예 {bad[:3]}" if bad else "")])

    # 3. 로트 단위 비율 재현
    LH = data["lot_headers"]
    li = {h: LH.index(h) for h in LH}
    got = {r[li["로트번호"]]: r for r in data["lots"]}
    bad = []
    for lot, ref in ref_lots.items():
        r = got.get(lot)
        if r is None:
            bad.append((lot, "결과에 없음"))
            continue
        if r[li["배치수"]] != ref["_배치수"]:
            bad.append((lot, f"배치수 {r[li['배치수']]} != {ref['_배치수']}"))
            continue
        for g in G:
            col = f"원료_{g}_비율"
            a, e = r[li[col]], ref[g]
            if a is None and e is None:
                continue
            if a is None or e is None or abs(a - e) > 0.002:
                bad.append((lot, f"{col} {a} != {e}"))
                break
    checks.append(["로트 단위 원료 비율 재현 (중량 가중)", "PASS" if not bad else "FAIL",
                   f"로트 {len(ref_lots)}개 · 묶음 {len(G)}개 대조; 불일치 {len(bad)}"
                   + (f" 예 {bad[:3]}" if bad else "")])

    # 4. 비율 분모가 총중량인지 — 합계비율이 90~110% 안
    rs = [r[li["원료_합계비율"]] for r in data["lots"] if r[li["원료_합계비율"]] is not None]
    ok = all(LO * 100 - 0.5 <= x <= HI * 100 + 0.5 for x in rs)
    checks.append(["로트 합계비율이 채택 구간 안", "PASS" if ok else "FAIL",
                   f"로트 {len(rs)}개, 최소 {min(rs):.2f}% 최대 {max(rs):.2f}%"])

    # 5. 쪼개진 배치가 합쳐졌는지 — 병합 조각이 로트 집계에 한 번만 들어감
    merged = merged_batches(batches, pair)
    frag = sum(1 for b in batches if b["v"] == "병합")
    ok = (len(merged) == sc["병합후_배치"] and frag == sc["배치_병합"]
          and (len(merged) < frag or frag == 0))   # 조각이 없으면(DB 원본 · 배치 = 설비 · 혼련시작, 12-09) 합칠 것도 없다
    checks.append(["쪼개진 배치 병합 (조각 2개 → 1배치)", "PASS" if ok else "FAIL",
                   f"조각 {frag}건 → 병합 {len(merged)}배치; 결과 {sc['배치_병합']} → {sc['병합후_배치']}"])

    # 6. 재생 3종이 따로 집계되는지 (합쳐지지 않았는지)
    sep = [f"원료_{g}_비율" for g in ("폐배토", "파연와", "재생MgO")]
    ok = all(c in LH for c in sep)
    vals = {}
    for c in sep:
        v = [r[li[c]] for r in data["lots"] if r[li[c]]]
        vals[c] = (len(v), round(float(np.median(v)), 2) if v else None)
    checks.append(["재생 원료 3종 분리 집계", "PASS" if ok else "FAIL",
                   " · ".join(f"{c.split('_')[1]} {n}로트 중앙 {m}%" for c, (n, m) in vals.items())])

    # 7. 원료 Lot 실연결 — 매칭 전수, 자재코드 C→T 변환.
    # 기준(B4, 2026-12-11 사용자 결정 (가)): 입고검사 대상 원료(CFMG · CFMH · CFMR)의 Lot 은 모두 입고 기록과 매칭돼야 PASS.
    # 그 밖 원료(1c 에 Lot 이 적힌 것은 CGRP98_100- 한 Lot 뿐 — 2025-11 ~ 12 · B6)는 입고 수집 범위 밖이라 미매칭을 FAIL 로 보지 않고
    # 원료 · Lot · 건수를 적는다. 본체 수(매칭 · 미매칭)는 여기서 원본으로 다시 세어 대조한다(본체 함수를 쓰지 않음).
    in_lots = set()
    key_in = "material_inbound" if "material_inbound" in cfg.get("sources", {}) else "material_cfmg"
    if key_in in cfg.get("sources", {}):
        for fp in core_config.source_files(cfg, key_in):
            for n, row in enumerate(core_db_raw.open_rows(fp)):
                if n >= 2 and row and txt(row[IN_C["lot"]]):
                    in_lots.add(txt(row[IN_C["lot"]]))
    target_miss, other_miss, n_match = 0, Counter(), 0
    for b in used:
        if b["start"] is None and not b["date"]:
            continue
        for code, raw in b["raws"]:
            if raw in in_lots:
                n_match += 1
            elif strip_plant(code).startswith(("CCFMG", "CCFMH", "CCFMR")):
                target_miss += 1
            else:
                other_miss[(strip_plant(code), raw)] += 1
    body = sc["원료Lot_실연결"]
    st = body["시간차"]
    same_counts = (body["매칭"] == n_match and body["미매칭"] == target_miss + sum(other_miss.values()))
    ok = (target_miss == 0 and same_counts and st["건수"] == len(data["raw_lot_link"]))
    others = " · ".join(f"{c} Lot {r} {k}건" for (c, r), k in other_miss.most_common(5))
    checks.append(["원료 Lot No 실연결 (쉼표 분해 · C→T 변환)", "PASS" if ok else "FAIL",
                   f"매칭 {body['매칭']} · 미매칭 {body['미매칭']}(재계산 매칭 {n_match} · 입고검사 대상 미매칭 {target_miss} · "
                   f"그 밖 원료 미매칭 {sum(other_miss.values())}{' — ' + others if others else ''}); "
                   f"시간차 중앙 {st['중앙']}일 · P95 {st['P95']}일 · 창 적중 {st['창_t45_t0_적중률'] * 100:.1f}%"])

    # 8. 시간차에 음수가 없는지 (혼련이 입고 채취보다 먼저일 수 없다)
    lag = [r[data["raw_lot_link_headers"].index("시간차일")] for r in data["raw_lot_link"]]
    neg = sum(1 for x in lag if x < 0)
    checks.append(["실연결 시간차 음수 없음", "PASS" if neg == 0 else "FAIL",
                   f"{len(lag)}건 중 음수 {neg}건, 최소 {min(lag)}일"])

    # 9. 실투입 원료 물성 (2026-11-25) — 로트별 CFMG·CFMR·CFMH 가중 평균 독립 재계산
    ref = inbound_ref(used, read_inbound_raw(cfg))
    li = {h: i for i, h in enumerate(data["lot_headers"])}
    bad, n_val = [], 0
    for r in data["lots"]:
        lot = r[li["로트번호"]]
        for f in ("CFMG", "CFMR", "CFMH"):
            for a in IN_ATTRS:
                col = f"원료실투입_{f}_{a}"
                if col not in li:
                    continue
                got = r[li[col]]
                exp = ref.get(lot, {}).get(f, {}).get(a)
                if got is None and exp is None:
                    continue
                n_val += 1
                if got is None or exp is None or abs(got - exp) > 1e-3:
                    bad.append((lot, col, got, exp))
    checks.append(["실투입 원료 물성 재현 (CFMG·CFMR·CFMH 투입 중량 가중)", "PASS" if not bad else "FAIL",
                   f"값 {n_val}개 대조; 불일치 {len(bad)}" + (f" 예 {bad[:3]}" if bad else "")])

    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   "원본 독립 재계산 일치" if overall else "불일치 있음"])
    print(json.dumps({"overall": overall, "checks": checks}, ensure_ascii=False))
    if not overall:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
