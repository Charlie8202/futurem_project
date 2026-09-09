from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import openpyxl


LOT_PATTERN = re.compile(r"^\d{6}P\d{4}$")
MAJOR_MEASURES = {
    "고압출력압__측정값": "고압측정",
    "진공도": "진공도",
    "성형치수": "성형치수",
    "충진깊이": "충진깊이",
    "성형시간 (sec)": "성형시간",
}
STAT_COLUMNS = {"평균": 5, "표준편차": 6, "최소": 7, "중앙값": 8, "P95": 9, "최대": 10}


def load_common_lots(path: Path) -> set[str]:
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
    return {
        str(value).strip()
        for row in ws.iter_rows(min_row=4, values_only=True)
        for value in row
        if value is not None and LOT_PATTERN.fullmatch(str(value).strip())
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--common-lots-xlsx", required=True)
    args = parser.parse_args()
    json_path = Path(args.input_json)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    common = load_common_lots(Path(args.common_lots_xlsx))
    headers = data["summary_headers"]
    index = {name: i for i, name in enumerate(headers)}
    measured = {(row[0], row[1], row[2], row[3]): row for row in data["measured"]}

    additions = ["공통242개 여부"]
    value_specs = []
    for measure, short_name in MAJOR_MEASURES.items():
        for stat_name, stat_index in STAT_COLUMNS.items():
            output_name = f"{short_name}_{stat_name}"
            if output_name not in headers:
                additions.append(output_name)
                value_specs.append((measure, stat_index))
    for row in data["summary"]:
        key = (row[index["로트번호"]], row[index["설비코드"]], row[index["표준shape"]])
        row.append("Y" if key[0] in common else "N")
        for measure, stat_index in value_specs:
            row.append(measured[(key[0], key[1], key[2], measure)][stat_index])
    headers.extend(additions)

    rows = data["summary"]
    unique_lots = {row[index["로트번호"]] for row in rows}
    key_counts = Counter((row[index["로트번호"]], row[index["설비코드"]], row[index["표준shape"]]) for row in rows)
    source_rows = sum(row[index["G2_전체행수"]] for row in rows)
    all_zero_rows = sum(row[index["전체0행수"]] for row in rows)
    common_index = headers.index("공통242개 여부")
    common_count = sum(row[common_index] == "Y" for row in rows)
    connected_links = sum(link[8] > 0 for link in data["links"])
    missing_links = sum(link[8] == 0 for link in data["links"])
    extra_checks = [
        ["Group 2 전체 원본 행 보존", "PASS" if source_rows == 92354 else "FAIL", f"특성 집계 전 행 합계 {source_rows:,} / 원본 유효 행 92,354"],
        ["전체 로트 수", "PASS" if len(unique_lots) == 303 else "FAIL", f"고유 로트 {len(unique_lots)}개"],
        ["공통 242개 구분", "PASS" if len(common) == 242 and common_count == 242 else "FAIL", f"공통 Y {common_count}개, 나머지 {len(rows) - common_count}개"],
        ["집계 키 중복·누락", "PASS" if len(key_counts) == len(rows) and max(key_counts.values()) == 1 else "FAIL", f"특성 행 {len(rows)}개, 고유 키 {len(key_counts)}개"],
        ["전체 0행 보존", "PASS" if all_zero_rows == 186 else "FAIL", f"전체 0행 {all_zero_rows}개"],
        ["검사 연결 행", "PASS" if len(data["links"]) == len(rows) * 2 else "FAIL", f"G3·G4 연결 키 {len(data['links'])}개, 검사 존재 {connected_links}개, 대상 없음 {missing_links}개"],
    ]
    existing = data.get("verification", [])
    base_rows = existing[:-1] if existing and existing[-1][0] == "종합 재현 검증" else existing
    all_pass = all(row[1] == "PASS" for row in base_rows + extra_checks)
    data["verification"] = base_rows + extra_checks + [["전체 분석 종합 검증", "PASS" if all_pass else "FAIL", "원본 독립 재계산과 전체 건수 검증 모두 일치" if all_pass else "불일치 항목 확인 필요"]]
    data["verification_title"] = "Group 2 전체 303개 로트 검증 요약"
    data["verification_note"] = "전체 결과를 원본 Excel 독립 재계산 및 전체 건수 대조 방식으로 검증했습니다."

    sorted_rows = sorted(rows, key=lambda row: row[index["G2_전체행수"]])
    smallest, median, largest = sorted_rows[0], sorted_rows[len(sorted_rows) // 2], sorted_rows[-1]
    missing = next(row for row in rows if row[index["G3_검사행수"]] == 0 or row[index["G4_검사행수"]] == 0)

    def sample_row(category, row, reason):
        return [category, row[index["로트번호"]], row[index["설비코드"]], row[index["표준shape"]], row[index["G2_전체행수"]], row[index["G3_검사행수"]], row[index["G4_검사행수"]], reason]

    data["sample_headers"] = ["선정유형", "로트번호", "설비코드", "표준shape", "G2행", "G3행", "G4행", "선정이유"]
    data["samples"] = [
        sample_row("행 수 적음", smallest, "전체 로트 중 G2 행 수 최소"),
        sample_row("행 수 중간", median, "G2 행 수 중앙 위치"),
        sample_row("행 수 많음", largest, "전체 로트 중 G2 행 수 최대"),
        ["여러 설비·shape", "해당 사례 없음", "", "", "", "", "", "303개 로트 모두 단일 설비·단일 shape"],
        sample_row("확인필요", missing, "Group 3 또는 Group 4 검사 연결이 없음"),
    ]
    data["summary_sheet_name"] = "전체_로트특성"
    data["summary_title"] = "Group 2 전체 303개 로트 특성표"
    data["summary_note"] = "집계 키는 로트번호 + 설비코드 + 표준 shape이며 공통 242개 여부와 주요 공정 통계를 포함합니다."
    data["link_sheet_name"] = "검사_연결"
    data["verification_sheet_name"] = "검증_요약"
    data["analysis_scope"] = {
        "lots": len(unique_lots), "feature_rows": len(rows), "source_rows": source_rows,
        "common_lots": common_count, "other_lots": len(rows) - common_count,
        "connected_links": connected_links, "missing_links": missing_links,
        "unclear_codes": len(data["unclear"]), "all_zero_rows": all_zero_rows,
    }
    json_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps(data["analysis_scope"], ensure_ascii=False))


if __name__ == "__main__":
    main()
