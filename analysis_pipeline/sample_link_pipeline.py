"""샘플 단위 연계 — 소지비중을 측정한 그 벽돌의 최종 물성.

왜 필요한가
- 지금까지는 로트+제품+shape 단위로 집계해 왔다. 그런데 품질 변동의 31~33%가
  로트 '안' 에서 생기고, 로트의 54~69% 가 한 로트 안에서 적합·이탈이 공존한다.
  로트 평균을 라벨로 쓰면 그 절반이 부정확하다.
- 내화물은 혼합물이라 같은 로트라도 벽돌마다 다르다. 샘플 단위 연결이
  데이터 신뢰도의 전제다(2026-10-20 사용자 지적).

어떻게 연결하나
- G3 성형검사의 `제품검사 의뢰번호` 가 그 샘플이 넘어간 후공정 검사 의뢰번호다.
  G4 의 `의뢰번호` 와 같은 값이고, 양쪽 모두 `차수` 1·2 로 2매를 구분한다.
  → (제품검사 의뢰번호, 차수) 가 벽돌 1매의 식별자다.
- MES 검사항목 마스터의 '표본추출수 2' 와 일치한다. 같은 2매를 성형검사에서
  소지비중으로, 후공정에서 물성·화학으로 측정한다.

한계
- G3 의 `제품검사 의뢰번호` 채움률은 13.3% 다(후공정으로 넘어간 샘플만 기록).
  나머지는 소지비중만 측정하고 끝난 샘플이라 연결 대상이 아니다.
- 로트 단위 Dataset 을 대체하지 않는다. 별도 산출물로 낸다 —
  로트 단위 분석(혼련·성형 조건 연계)과 샘플 단위 분석(소지비중→물성)은
  쓰임이 다르다.

읽기 전용. 원본을 고치지 않는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")


def txt(value) -> str:
    return "" if value is None else str(value).strip()


def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_g3(cfg):
    """G3 → {(제품검사의뢰번호, 차수): 성형검사 측정값}."""
    schema = core_config.load_schema("group3")
    tables = core_sources.load_source(core_config.source_files(cfg, "group3"), schema,
                                      log=lambda m: None)
    out = {}
    skipped = Counter()
    for table in tables:
        if not table.has_role("final_req_no"):
            skipped["제품검사의뢰번호_열없음"] += 1
            continue
        idx = {r: table.index(r) for r in
               ("final_req_no", "req_no", "material", "lot", "round", "unit_weight",
                "green_volume", "green_density", "temp", "mix_temp", "humidity",
                "inspect_type", "evaluation", "sample_time", "molder")}
        for excel_row, row in table.iter_rows():
            final_req = txt(row[idx["final_req_no"]])
            if not final_req:
                skipped["후공정_미연계"] += 1
                continue
            lot = txt(row[idx["lot"]])
            if not LOT_PATTERN.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            rnd = txt(row[idx["round"]])
            if not rnd:
                skipped["차수없음"] += 1
                continue
            product, shape = core_products.split_material(cfg, txt(row[idx["material"]]))
            key = (final_req, rnd)
            if key in out:
                skipped["키중복"] += 1
                continue
            out[key] = {
                "제품검사의뢰번호": final_req,
                "차수": rnd,
                "성형검사_의뢰번호": txt(row[idx["req_no"]]),
                "로트번호": lot,
                "제품": product,
                "표준shape": shape,
                "성형기": txt(row[idx["molder"]]),
                "단중": num(row[idx["unit_weight"]]),
                "소지부피": num(row[idx["green_volume"]]),
                "소지비중": num(row[idx["green_density"]]),
                "성형_온도": num(row[idx["temp"]]),
                "성형_혼련물온도": num(row[idx["mix_temp"]]),
                "성형_습도": num(row[idx["humidity"]]),
                "성형검사_유형": txt(row[idx["inspect_type"]]),
                "성형검사_평가": txt(row[idx["evaluation"]]),
                "채취일시": core_sources.to_datetime(row[idx["sample_time"]]),
                "_file": Path(table.file).name,
                "_row": excel_row,
            }
    return out, dict(skipped)


def load_g4(cfg):
    """G4 → {(의뢰번호, 차수): 후공정 검사 측정값}."""
    schema = core_config.load_schema("group4")
    tables = core_sources.load_source(core_config.source_files(cfg, "group4"), schema,
                                      log=lambda m: None)
    out = {}
    skipped = Counter()
    for table in tables:
        idx = {r: table.index(r) for r in
               ("req_no", "material", "lot", "round", "cart_no", "weight",
                "green_density_max", "dry_time", "porosity", "bulk_density", "ccs",
                "hmor", "chem_MgO", "chem_TC", "chem_Al2O3", "chem_SiO2",
                "chem_CaO", "chem_Fe2O3", "evaluation", "inspect_type", "retest",
                "product_class", "sample_date", "mold_equipment")}
        for excel_row, row in table.iter_rows():
            req = txt(row[idx["req_no"]])
            rnd = txt(row[idx["round"]])
            if not req or not rnd:
                skipped["키없음"] += 1
                continue
            lot = txt(row[idx["lot"]])
            if not LOT_PATTERN.fullmatch(lot):
                skipped["로트형식"] += 1
                continue
            product, shape = core_products.split_material(cfg, txt(row[idx["material"]]))
            key = (req, rnd)
            if key in out:
                # 재검사로 같은 (의뢰번호,차수) 가 반복될 수 있다 — 최초 기록을 쓴다
                skipped["키중복(재검사 추정)"] += 1
                continue
            out[key] = {
                "후공정_의뢰번호": req,
                "차수": rnd,
                "로트번호": lot,
                "제품": product,
                "표준shape": shape,
                "대차번호": txt(row[idx["cart_no"]]),
                "중량": num(row[idx["weight"]]),
                "소지비중Max": num(row[idx["green_density_max"]]),
                "건조시간": num(row[idx["dry_time"]]),
                "기공률": num(row[idx["porosity"]]),
                "부피비중": num(row[idx["bulk_density"]]),
                "압축강도": num(row[idx["ccs"]]),
                "열간곡강도": num(row[idx["hmor"]]),
                "제품_MgO": num(row[idx["chem_MgO"]]),
                "제품_TC": num(row[idx["chem_TC"]]),
                "제품_Al2O3": num(row[idx["chem_Al2O3"]]),
                "제품_SiO2": num(row[idx["chem_SiO2"]]),
                "제품_CaO": num(row[idx["chem_CaO"]]),
                "제품_Fe2O3": num(row[idx["chem_Fe2O3"]]),
                "후공정_평가": txt(row[idx["evaluation"]]),
                "후공정_검사유형": txt(row[idx["inspect_type"]]),
                "재검사": txt(row[idx["retest"]]),
                "제품구분": txt(row[idx["product_class"]]),
                "후공정_채취일자": core_sources.to_datetime(row[idx["sample_date"]]),
                "성형설비명": txt(row[idx["mold_equipment"]]),
                "_file": Path(table.file).name,
                "_row": excel_row,
            }
    return out, dict(skipped)


HEADERS = [
    "제품검사의뢰번호", "차수", "로트번호", "제품", "표준shape", "성형기", "대차번호",
    # 성형 검사 (중간 관문)
    "단중", "소지부피", "소지비중", "성형_온도", "성형_혼련물온도", "성형_습도",
    "성형검사_유형", "성형검사_평가", "채취일시",
    # 후공정 검사 (최종)
    "중량", "소지비중Max", "건조시간", "기공률", "부피비중", "압축강도", "열간곡강도",
    "제품_MgO", "제품_TC", "제품_Al2O3", "제품_SiO2", "제품_CaO", "제품_Fe2O3",
    "후공정_평가", "후공정_검사유형", "재검사", "제품구분", "후공정_채취일자",
    # 추적
    "성형검사_의뢰번호", "후공정_의뢰번호", "G3_파일", "G3_엑셀행", "G4_파일", "G4_엑셀행",
]


def build(cfg):
    g3, g3_skip = load_g3(cfg)
    g4, g4_skip = load_g4(cfg)

    rows = []
    for key, a in sorted(g3.items()):
        b = g4.get(key)
        if b is None:
            continue
        if a["로트번호"] != b["로트번호"]:
            # 로트가 어긋나면 연결 근거가 깨진다 — 보존하지 않고 센다
            continue
        rec = {
            "제품검사의뢰번호": a["제품검사의뢰번호"], "차수": a["차수"],
            "로트번호": a["로트번호"], "제품": a["제품"] or b["제품"],
            "표준shape": a["표준shape"] or b["표준shape"],
            "성형기": a["성형기"], "대차번호": b["대차번호"],
            "성형검사_의뢰번호": a["성형검사_의뢰번호"],
            "후공정_의뢰번호": b["후공정_의뢰번호"],
            "G3_파일": a["_file"], "G3_엑셀행": a["_row"],
            "G4_파일": b["_file"], "G4_엑셀행": b["_row"],
        }
        for k in ("단중", "소지부피", "소지비중", "성형_온도", "성형_혼련물온도",
                  "성형_습도", "성형검사_유형", "성형검사_평가"):
            rec[k] = a[k]
        rec["채취일시"] = (a["채취일시"].strftime("%Y-%m-%d %H:%M:%S")
                       if a["채취일시"] else "")
        for k in ("중량", "소지비중Max", "건조시간", "기공률", "부피비중", "압축강도",
                  "열간곡강도", "제품_MgO", "제품_TC", "제품_Al2O3", "제품_SiO2",
                  "제품_CaO", "제품_Fe2O3", "후공정_평가", "후공정_검사유형",
                  "재검사", "제품구분"):
            rec[k] = b[k]
        rec["후공정_채취일자"] = (b["후공정_채취일자"].strftime("%Y-%m-%d %H:%M:%S")
                           if b["후공정_채취일자"] else "")
        rows.append([rec.get(h) for h in HEADERS])

    # 연결 실패 사유
    lot_mismatch = sum(1 for k, a in g3.items()
                       if k in g4 and a["로트번호"] != g4[k]["로트번호"])
    g3_only = sum(1 for k in g3 if k not in g4)
    g4_only = sum(1 for k in g4 if k not in g3)

    scope = {
        "샘플_연결": len(rows),
        "G3_후공정연계_샘플": len(g3),
        "G4_전체_샘플": len(g4),
        "G3만_있음": g3_only,
        "G4만_있음": g4_only,
        "로트_불일치": lot_mismatch,
        "제품별": dict(Counter(r[HEADERS.index("제품")] for r in rows)),
        "G3_제외행": g3_skip,
        "G4_제외행": g4_skip,
    }
    return rows, scope


def verify(rows, scope):
    """산출물 자체 검증 — 키 유일성·값 범위·로트 일치."""
    checks = []
    idx = {h: i for i, h in enumerate(HEADERS)}

    keys = [(r[idx["제품검사의뢰번호"]], r[idx["차수"]]) for r in rows]
    checks.append(["키 유일성 (의뢰번호+차수)",
                   "PASS" if len(keys) == len(set(keys)) else "FAIL",
                   f"{len(keys):,}행 / 고유 {len(set(keys)):,}"])

    bad_round = [r for r in rows if r[idx["차수"]] not in ("1", "2")]
    checks.append(["차수는 1 또는 2", "PASS" if not bad_round else "FAIL",
                   f"그 밖의 차수 {len(bad_round)}건"])

    # 소지비중·물성이 둘 다 있는 행 수 (연결의 실익)
    both = sum(1 for r in rows
               if r[idx["소지비중"]] is not None and r[idx["압축강도"]] is not None)
    checks.append(["소지비중·압축강도 동시 보유", "PASS" if both else "FAIL",
                   f"{both:,} / {len(rows):,}"])

    # 한 의뢰번호에 차수 2개가 쌍으로 있는지
    per_req = Counter(r[idx["제품검사의뢰번호"]] for r in rows)
    pairs = sum(1 for v in per_req.values() if v == 2)
    checks.append(["의뢰번호당 2매 쌍", "PASS" if pairs else "FAIL",
                   f"2매 {pairs:,} · 1매 {sum(1 for v in per_req.values() if v == 1):,}"])

    checks.append(["로트 불일치 제외", "PASS", f"{scope['로트_불일치']}건 제외"])
    overall = all(c[1] == "PASS" for c in checks)
    checks.append(["종합", "PASS" if overall else "FAIL",
                   f"샘플 {len(rows):,}건 연결"])
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    rows, scope = build(cfg)
    checks = verify(rows, scope)

    out = {
        "headers": HEADERS,
        "samples": rows,
        "scope": scope,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["연결 키", "G3 '제품검사 의뢰번호' + '차수' = G4 '의뢰번호' + '차수'. 벽돌 1매의 식별자다"],
            ["단위", "샘플(벽돌 1매). 로트 단위 Dataset 을 대체하지 않고 따로 낸다"],
            ["표본추출수", "MES 검사항목 마스터가 물성 3개를 표본 2개·불량허용 0 으로 검사한다. 차수 1·2 가 그 2매다"],
            ["연결 범위", "G3 의 제품검사 의뢰번호가 채워진 샘플만. 채움률 13.3% — 후공정으로 넘어간 샘플에만 기록된다"],
            ["로트 불일치", "같은 의뢰번호인데 G3·G4 의 로트가 다르면 연결 근거가 깨지므로 제외하고 건수를 센다"],
            ["재검사", "같은 (의뢰번호, 차수) 가 반복되면 최초 기록을 쓴다"],
            ["원본 추적", "G3·G4 의 파일명과 엑셀 행번호를 함께 싣는다"],
        ],
        "verification_headers": ["항목", "결과", "비고"],
        "verification": checks,
    }
    path = Path(args.output_json)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, allow_nan=False),
                    encoding="utf-8")
    print(json.dumps({"샘플_연결": len(rows), "제품별": scope["제품별"],
                      "G3만": scope["G3만_있음"], "G4만": scope["G4만_있음"],
                      "로트불일치": scope["로트_불일치"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
