from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import products as core_products  # noqa: E402
from analysis_pipeline.core import sources as core_sources  # noqa: E402

LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")
SETTING_COLUMNS = [
    "저압__1", "저압__2", "저압__3", "저압__4", "저압__5", "저압__6", "고압출력압__설정치"
]
MEASURE_COLUMNS = [
    "고압출력압__측정값", "진공도", "성형치수", "충진깊이",
    "차저시간(Sec)__제품 취출", "차저시간(Sec)__Charger 전진", "차저시간(Sec)__Charger 후진",
    "진공 시간 (Sec)", "가압 시간 (Sec)", "탈형 및 제품 취출 시간 (Sec)", "성형시간 (sec)",
]
PROCESS_NUMERIC = SETTING_COLUMNS + MEASURE_COLUMNS


def _cfg_from(project_or_cfg):
    if isinstance(project_or_cfg, dict):
        return project_or_cfg
    return {"project_dir": str(Path(project_or_cfg).resolve()),
            "sources": {"group2": "2_*.xlsx", "group3": "3_*.xlsx", "group4": "4_*.xlsx"}}


def load_group2(project_or_cfg) -> tuple[pd.DataFrame, list[str]]:
    cfg = _cfg_from(project_or_cfg)
    schema = core_config.load_schema("group2")
    tables = core_sources.load_source(core_config.source_files(cfg, "group2"), schema, log=lambda m: None)
    headers = tables[0].headers
    parts = []
    for table in tables:
        if table.headers != headers:
            raise ValueError(f"Group 2 머리글 구조가 다릅니다: {table.file}")
        part = pd.DataFrame(list(table.rows), columns=headers)
        part["_excel_row"] = list(table.excel_rows)
        part["_file"] = table.file
        parts.append(part)
    frame = pd.concat(parts, ignore_index=True) if len(parts) > 1 else parts[0]
    table = tables[0]
    hdr = {role: headers[table.index(role)] for role in
           ("lot", "code", "time", "mold_seq", "equipment", "equipment_name", "ng",
            "pallet")}
    frame["_lot"] = frame[hdr["lot"]].astype(str).str.strip()
    frame["_code"] = frame[hdr["code"]].astype(str).str.strip()
    frame["_time"] = pd.to_datetime(frame[hdr["time"]], errors="coerce")
    frame["_seq"] = pd.to_numeric(frame[hdr["mold_seq"]], errors="coerce")
    frame["_equipment"] = frame[hdr["equipment"]]
    frame["_equipment_name"] = frame[hdr["equipment_name"]]
    frame["_ng"] = frame[hdr["ng"]]
    numeric = frame[PROCESS_NUMERIC].apply(pd.to_numeric, errors="coerce")
    frame["_all_zero"] = numeric.eq(0).all(axis=1)
    # 재료번호(Pallet No) 공백 = 로트 전환 치수 조정 후 폐기된 성형품 (2026-10-19 사용자 확인).
    # 근거: 공백 행의 96.1% 가 로트 선두에 몰리고 NG 기록률이 77.7%(정상 3.6%)다.
    # 치수·깊이가 양극단으로 흩어져(P10 -7.3 ~ P90 +9.4) 분산을 키우므로 수치 통계에서 뺀다.
    # 비가동 0행(_all_zero)과는 다른 집단이다 — 겹침 263행뿐. 별도 플래그로 센다.
    # 빈칸은 원본에 따라 "" 또는 None(→ pandas NaN)으로 온다. NaN 은 astype(str) 하면 'nan' 이 되므로
    # isna() 로 먼저 가린다(2026-11-25 — Excel 추출 원본은 빈칸이 None 이라 조정품 1,351타가 빠질 뻔했다).
    pal = frame[hdr["pallet"]]
    frame["_adjust"] = pal.isna() | pal.astype(str).str.strip().isin(["", "nan", "None"])
    return frame, headers


def load_inspections(project_or_cfg, schema_name: str, sample_role: str) -> pd.DataFrame:
    cfg = _cfg_from(project_or_cfg)
    schema = core_config.load_schema(schema_name)
    tables = core_sources.load_source(core_config.source_files(cfg, schema_name), schema, log=lambda m: None)
    records = []
    for table in tables:
        ci = {r: table.index(r) for r in ("material", "lot", "req_no", sample_role)}
        for excel_row, row in table.iter_rows():
            lot = "" if row[ci["lot"]] is None else str(row[ci["lot"]]).strip()
            if not LOT_PATTERN.match(lot):
                continue
            code = "" if row[ci["material"]] is None else str(row[ci["material"]]).strip()
            request = "" if row[ci["req_no"]] is None else str(row[ci["req_no"]]).strip()
            records.append({
                "file": table.file, "excel_row": excel_row, "lot": lot, "code": code,
                "request": request, "sample_raw": row[ci[sample_role]],
            })
    frame = pd.DataFrame(records)
    frame["sample_time"] = pd.to_datetime(frame["sample_raw"], errors="coerce")
    split = frame["code"].map(lambda c: core_products.split_material(cfg, c))
    frame["product"] = [p for p, _ in split]
    frame["shape"] = [s or None for _, s in split]
    return frame


def build_mapping(cfg, g2: pd.DataFrame, g3: pd.DataFrame, g4: pd.DataFrame):
    lot2 = {k: set(v) for k, v in g2.groupby("_lot")["_code"]}
    lot3 = {k: set(v) for k, v in g3.groupby("lot")["code"]}
    lot4 = {k: set(v) for k, v in g4.groupby("lot")["code"]}
    count2 = g2.groupby("_code").agg(rows=("_code", "size"), lots=("_lot", "nunique")).to_dict("index")
    count3 = g3.groupby("code").agg(rows=("code", "size"), lots=("lot", "nunique")).to_dict("index")
    count4 = g4.groupby("code").agg(rows=("code", "size"), lots=("lot", "nunique")).to_dict("index")
    rows, mapping, mapped3, mapped4 = [], {}, set(), set()
    for code2 in sorted(count2):
        product2, raw_shape, extra = core_products.split_recipe(cfg, code2)
        paired3, paired4 = Counter(), Counter()
        for lot, codes in lot2.items():
            if code2 not in codes:
                continue
            for code in lot3.get(lot, set()):
                paired3[code] += 1
            for code in lot4.get(lot, set()):
                paired4[code] += 1
        # 제품이 다른 코드는 근거로 쓰지 않는다 (같은 로트번호를 다른 제품이 쓸 수 있음).
        codes3 = sorted(c for c in paired3 if core_products.split_material(cfg, c)[0] == product2)
        codes4 = sorted(c for c in paired4 if core_products.split_material(cfg, c)[0] == product2)
        shapes = set()
        for code in codes3 + codes4:
            _, shape_part = core_products.split_material(cfg, code)
            if shape_part:
                shapes.add(shape_part)
        shape = next(iter(shapes)) if len(shapes) == 1 else ""
        if shape and codes3 and codes4:
            status = "정확히 대응"
        elif shape and codes3:
            status = "G3 근거 대응"
        elif shape and codes4:
            status = "G4 근거 대응"
        else:
            status = "확인 필요"
        mapping[code2] = {
            "shape": shape, "status": status, "g3": codes3, "g4": codes4,
            "rawshape": raw_shape, "extra": extra, "product": product2,
        }
        mapped3.update(codes3)
        mapped4.update(codes4)
        evidence = "; ".join(
            [f"G3 {c}:{paired3[c]}개 공통로트" for c in codes3]
            + [f"G4 {c}:{paired4[c]}개 공통로트" for c in codes4]
        )
        rows.append([
            code2, product2, raw_shape, extra, shape, " | ".join(codes3), " | ".join(codes4),
            int(count2[code2]["rows"]), int(count2[code2]["lots"]), int(sum(paired3.values())),
            int(sum(paired4.values())), status, evidence,
        ])
    unclear = []
    for row in rows:
        if row[11] != "정확히 대응":
            unclear.append(["G2", row[0], row[4], row[11], row[12]])
    for code, stat in sorted(count3.items()):
        if code not in mapped3:
            unclear.append(["G3", code, core_products.split_material(cfg, code)[1],
                            "G2 대응 코드 없음", f"{int(stat['rows'])}행, {int(stat['lots'])}로트"])
    for code, stat in sorted(count4.items()):
        if code not in mapped4:
            unclear.append(["G4", code, core_products.split_material(cfg, code)[1],
                            "G2 대응 코드 없음", f"{int(stat['rows'])}행, {int(stat['lots'])}로트"])
    return rows, mapping, unclear


def fnum(value):
    return None if pd.isna(value) else float(value)


def first(values):
    """유효값이 없으면 None (제품 분리로 유효행 0 인 그룹이 생길 수 있다)."""
    return None if len(values) == 0 else fnum(values.iloc[0])


def last(values):
    return None if len(values) == 0 else fnum(values.iloc[-1])


def aggregate(g2: pd.DataFrame, g3: pd.DataFrame, g4: pd.DataFrame, mapping: dict, lots: list[str]):
    g2 = g2.copy()
    g2["_shape"] = g2["_code"].map(lambda x: mapping.get(x, {}).get("shape", ""))
    g2["_map_status"] = g2["_code"].map(lambda x: mapping.get(x, {}).get("status", "확인 필요"))
    g2["_product"] = g2["_code"].map(lambda x: mapping.get(x, {}).get("product", ""))
    summary, measured, settings, links = [], [], [], []
    for lot in lots:
        lot_rows = g2[g2["_lot"] == lot].copy()
        if lot_rows.empty:
            continue
        shape_count = int(lot_rows["_shape"].nunique())
        for (equipment, product, shape), group in lot_rows.groupby(
                ["_equipment", "_product", "_shape"], dropna=False):
            group = group.sort_values(["_time", "_excel_row"])
            # 수치 통계는 비가동 0행과 조정품(재료번호 공백)을 뺀 행으로만 낸다.
            # 두 제외 사유는 집단이 다르므로 건수를 따로 기록한다.
            valid = group[~group["_all_zero"] & ~group["_adjust"]]
            codes2 = " | ".join(sorted(group["_code"].unique()))
            map_status = " | ".join(sorted(group["_map_status"].unique()))
            target3 = g3[(g3["lot"] == lot) & (g3["product"] == product) & (g3["shape"] == shape)]
            target4 = g4[(g4["lot"] == lot) & (g4["product"] == product) & (g4["shape"] == shape)]
            codes3 = " | ".join(sorted(target3["code"].unique()))
            codes4 = " | ".join(sorted(target4["code"].unique()))
            early3 = target3["sample_time"].min() if len(target3) else pd.NaT
            early4 = target4["sample_time"].min() if len(target4) else pd.NaT
            before3 = int((group["_time"] <= early3).sum()) if pd.notna(early3) else 0
            before4 = int((group["_time"] <= early4).sum()) if pd.notna(early4) else 0
            delta = group["_seq"].diff()
            gaps = int((delta > 1).sum())
            missing_seq = int((delta[delta > 1] - 1).sum())
            ng_values = group["_ng"].fillna("").astype(str).str.strip()
            ng_count = int(ng_values.ne("").sum())
            if len(target3) and len(target4):
                link_status = "G2·G3·G4 연결"
            elif len(target3):
                link_status = "G2·G3 연결, G4 없음"
            elif len(target4):
                link_status = "G2·G4 연결, G3 없음"
            else:
                link_status = "검사 연결 없음"
            mean = lambda c: fnum(pd.to_numeric(valid[c], errors="coerce").mean())
            p95 = lambda c: fnum(pd.to_numeric(valid[c], errors="coerce").quantile(0.95))
            summary.append([
                lot, str(equipment), str(group["_equipment_name"].iloc[0]), product, shape, codes2, codes3, codes4,
                map_status, shape_count, "Y" if shape_count > 1 else "N", len(group), len(valid),
                int(group["_all_zero"].sum()), float(group["_all_zero"].mean()),
                int(group["_adjust"].sum()), float(group["_adjust"].mean()),
                group["_time"].min().strftime("%Y-%m-%d %H:%M:%S"),
                group["_time"].max().strftime("%Y-%m-%d %H:%M:%S"), gaps, missing_seq, ng_count,
                float(ng_count / len(group)), len(target3), len(target4),
                early3.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(early3) else "", before3,
                early4.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(early4) else "", before4, link_status,
                mean("고압출력압__측정값"), mean("진공도"), mean("성형치수"), mean("충진깊이"),
                mean("성형시간 (sec)"), p95("성형시간 (sec)"),
            ])
            for target_name, target, cutoff in [("G3", target3, early3), ("G4", target4, early4)]:
                if len(target):
                    latest = target["sample_time"].max()
                    links.append([
                        lot, str(equipment), product, shape, codes2, target_name, " | ".join(sorted(target["file"].unique())),
                        " | ".join(sorted(target["code"].unique())), int(target["request"].nunique()), len(target),
                        cutoff.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(cutoff) else "",
                        latest.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(latest) else "",
                        int((group["_time"] <= cutoff).sum()) if pd.notna(cutoff) else 0,
                        int((group["_time"] <= latest).sum()) if pd.notna(latest) else 0, "일치", "연결 가능",
                    ])
                else:
                    links.append([lot, str(equipment), product, shape, codes2, target_name, "", "", 0, 0, "", "", 0, 0,
                                  "대상 없음", "연결 대상 없음"])
            for column in MEASURE_COLUMNS:
                series = pd.to_numeric(valid[column], errors="coerce")
                values = series.dropna()
                sequence = valid.loc[series.notna(), "_seq"].astype(float)
                slope = None
                if len(values) >= 2 and sequence.nunique() > 1:
                    slope = float(np.polyfit(sequence, values.astype(float), 1)[0] * 100)
                measured.append([
                    lot, str(equipment), product, shape, column, len(values), fnum(values.mean()),
                    fnum(values.std(ddof=1)) if len(values) > 1 else 0.0, fnum(values.min()), fnum(values.median()),
                    fnum(values.quantile(0.95)), fnum(values.max()), first(values), last(values), slope,
                ])
            for column in SETTING_COLUMNS:
                values = pd.to_numeric(valid[column], errors="coerce").dropna()
                settings.append([
                    lot, str(equipment), product, shape, column, len(values), first(values), last(values),
                    fnum(values.min()), fnum(values.max()), int(values.nunique()),
                    int((values.diff().fillna(0) != 0).sum()),
                ])
    return summary, links, measured, settings


def rows_match(current, reference, key_indexes, tolerance=1e-9):
    def keyed(rows):
        return {tuple(row[i] for i in key_indexes): row for row in rows}
    a, b = keyed(current), keyed(reference)
    if set(a) != set(b):
        return False, f"키 불일치: 현재 {len(a)}, 기준 {len(b)}"
    for key in a:
        if len(a[key]) != len(b[key]):
            return False, f"열 수 불일치: {key}"
        for x, y in zip(a[key], b[key]):
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                if not math.isclose(float(x), float(y), rel_tol=tolerance, abs_tol=tolerance):
                    return False, f"숫자 불일치 {key}: {x} != {y}"
            elif x != y:
                return False, f"값 불일치 {key}: {x} != {y}"
    return True, f"{len(a)}개 키 일치"


def verify(data, reference_path: Path):
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    checks = []
    specs = [
        ("shape 대응표", "mapping", [0]),
        ("시범 로트 요약·행 수·shape", "summary", [0, 1, 4]),
        ("검사 연결 및 채취 cutoff", "links", [0, 1, 2, 4]),
        ("측정값 평균·표준편차·P95", "measured", [0, 1, 2, 3]),
        ("설정값 통계", "settings", [0, 1, 2, 3]),
        ("전체 0행·순번 공백", "summary", [0, 1, 4]),
    ]
    for name, section, keys in specs:
        ok, detail = rows_match(data[section], reference[section], keys)
        checks.append([name, "PASS" if ok else "FAIL", detail])
    return checks


def main():
    parser = argparse.ArgumentParser(description="Group 2·3·4 로트·설비·제품·shape 특성 집계")
    parser.add_argument("--config", help="config.json 경로.")
    parser.add_argument("--project-dir", help="config 대신 직접 지정.")
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--pilot-lots", nargs="*")
    parser.add_argument("--all-lots", action="store_true")
    parser.add_argument("--reference-json")
    args = parser.parse_args()

    if args.config:
        cfg = core_config.load_config(args.config)
        if args.project_dir:
            cfg["project_dir"] = str(Path(args.project_dir).resolve())
    elif args.project_dir:
        cfg = _cfg_from(args.project_dir)
    else:
        parser.error("--config 또는 --project-dir 중 하나가 필요합니다.")

    g2, _ = load_group2(cfg)
    g3 = load_inspections(cfg, "group3", "sample_time")
    g4 = load_inspections(cfg, "group4", "sample_date")
    mapping_rows, mapping, unclear = build_mapping(cfg, g2, g3, g4)
    lots = sorted(g2["_lot"].unique()) if args.all_lots else list(args.pilot_lots or [])
    if not lots:
        parser.error("--pilot-lots 또는 --all-lots가 필요합니다.")
    summary, links, measured, settings = aggregate(g2, g3, g4, mapping, lots)
    status = Counter(row[11] for row in mapping_rows)
    data = {
        "coverage_headers": ["구분", "대상", "유효행수", "고유코드수", "고유로트수"],
        "coverage": [
            ["G2", "2_성형_B7_모니터링.xlsx", len(g2), int(g2["_code"].nunique()), int(g2["_lot"].nunique())],
            ["G3", "3_성형_B7_검사실적.xlsx", len(g3), int(g3["code"].nunique()), int(g3["lot"].nunique())],
            ["G4", "검사 B7 1·3·4호 합계", len(g4), int(g4["code"].nunique()), int(g4["lot"].nunique())],
        ],
        "mapping_summary_headers": ["지표", "개수"],
        "mapping_summary": [
            ["G2 전체 코드", len(mapping_rows)], ["G3·G4 모두 대응", status["정확히 대응"]],
            ["G3만 대응", status["G3 근거 대응"]], ["확인 필요", status["확인 필요"]],
            ["확정 표준 shape", len({r[4] for r in mapping_rows if r[4]})],
            ["G2 대응이 없는 G3 코드", sum(r[0] == "G3" for r in unclear)],
            ["G2 대응이 없는 G4 코드", sum(r[0] == "G4" for r in unclear)],
        ],
        "map_headers": ["G2_원본코드", "표준제품명", "G2_원본shape부분", "G2_기타정보", "표준shape",
                        "G3_원본코드", "G4_원본코드", "G2_행수", "G2_로트수", "G3_공통로트근거",
                        "G4_공통로트근거", "대응상태", "판단근거"],
        "mapping": mapping_rows,
        "summary_headers": ["로트번호", "설비코드", "설비명", "제품", "표준shape", "G2_원본코드",
                            "G3_원본코드", "G4_원본코드", "shape대응상태", "로트내shape수", "shape혼재",
                            "G2_전체행수", "G2_통계사용행수", "전체0행수", "전체0행비율",
                            "조정품행수", "조정품비율", "생산시작", "생산종료",
                            "순번공백사건", "추정누락순번", "NG구분기록수", "NG구분기록률", "G3_검사행수",
                            "G4_검사행수", "G3_최초채취", "G3채취이전_G2행수", "G4_최초채취",
                            "G4채취이전_G2행수", "연결상태", "고압측정_평균", "진공도_평균", "성형치수_평균",
                            "충진깊이_평균", "성형시간_평균", "성형시간_P95"],
        "summary": summary,
        "link_headers": ["로트번호", "설비코드", "제품", "표준shape", "G2_원본코드", "대상그룹", "검사파일",
                         "검사_원본코드", "의뢰번호수", "검사행수", "최초채취일시", "최종채취일시",
                         "최초채취이전_G2행수", "최종채취이전_G2행수", "shape검증", "연결결과"],
        "links": links,
        "measure_headers": ["로트번호", "설비코드", "제품", "표준shape", "측정항목", "유효행수", "평균", "표준편차",
                            "최소", "중앙값", "P95", "최대", "최초값", "최종값", "성형순번100당_추세"],
        "measured": measured,
        "setting_headers": ["로트번호", "설비코드", "제품", "표준shape", "설정항목", "유효행수", "최초값", "최종값",
                            "최소", "최대", "고유값수", "변경횟수"],
        "settings": settings,
        "unclear_headers": ["그룹", "원본코드", "shape후보", "상태", "근거"],
        "unclear": unclear,
        "rule_headers": ["구분", "적용기준"],
        "rules": [
            ["대상 제품", "config.products 선언 (M-25FR·MY-H53)"],
            ["G2 코드", "<배합접두어>-<원본 shape>-<접미사> 구조를 원본 그대로 보존 (접미사 PH12·KY12·KY22·PMT2 등)"],
            ["G3·G4 코드", "<자재접두어>_<shape> 구조를 원본 그대로 보존"],
            ["표준 shape", "같은 로트에 존재하는 G3·G4 자재코드의 shape로 확정"],
            ["구분기호", "G2의 / 및 문자 표기를 임의 치환하지 않고 로트 공존 근거로 대응"],
            ["집계키", "로트번호 + 설비코드 + 표준 shape"],
            ["shape 혼재", "shape별 행을 분리하고 서로 다른 shape의 측정값을 합산하지 않음"],
            ["전체 0행", "18개 공정값 모두 0인 행은 수치 통계에서 제외하고 건수·비율 보존"],
            ["조정품(재료번호 공백)", "주간계획번호는 있으나 재료번호(Pallet No)가 없는 행은 로트 전환 치수 조정 후 폐기된 성형품이다. 수치 통계에서 제외하고 건수·비율 보존. 근거: 96.1%가 로트 선두에 몰리고 NG 기록률 77.7%(정상 3.6%). 전체 0행과는 다른 집단(겹침 263행)이라 따로 집계"],
            ["NG구분", "불량률로 해석하지 않고 기록 건수·비율만 집계"],
            ["검사 연결", "G3·G4를 먼저 로트·shape 단위로 확인하여 직접 반복행 결합을 방지"],
            ["시간 기준", "검사 채취일시별로 그 이전 G2 행 수를 별도 산출"],
            ["현재 범위", f"선택된 {len(lots)}개 로트만 집계"],
        ],
    }
    if args.reference_json:
        data["verification_headers"] = ["검증항목", "결과", "상세"]
        data["verification"] = verify(data, Path(args.reference_json))
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({
        "output": str(output), "lots_requested": len(lots), "summary_rows": len(summary),
        "mapping_rows": len(mapping_rows), "verification": data.get("verification", []),
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except core_sources.SchemaError as exc:
        import sys as _sys
        print(str(exc), file=_sys.stderr)
        raise SystemExit(3)

