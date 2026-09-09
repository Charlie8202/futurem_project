"""통합 Dataset JSON → 검토용 xlsx (openpyxl)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD_FILL = PatternFill("solid", fgColor="17365D")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def _sheet(wb, name, headers, rows, wrap_first=False):
    ws = wb.create_sheet(name[:31])
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "C2" if len(headers) > 3 else "A2"
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(11, min(34, len(str(h)) + 3))
    return ws


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--output-xlsx", required=True)
    args = parser.parse_args()
    d = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    sc = d["scope"]

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    _sheet(wb, "요약", ["항목", "값"], [
        ["Universe (로트+shape)", sc["universe_keys"]],
        ["최종 행 수", sc["kept"]],
        ["필터 제외", sc["filtered_out"]],
        ["기간 필터", json.dumps(sc["period"], ensure_ascii=False)],
        ["제품 필터", json.dumps(sc["product_filter"], ensure_ascii=False)],
        ["연결상태", json.dumps(sc["연결상태"], ensure_ascii=False)],
        ["온습도 출처", json.dumps(sc["온습도출처"], ensure_ascii=False)],
        ["4그룹 완비 로트+shape", sc["4그룹완비_Y"]],
        ["소지비중 있는 행", sc["소지비중_있음"]],
        ["최종품질 있는 행", sc["최종품질_있음"]],
    ])
    if d.get("verification"):
        _sheet(wb, "검증", d["verification_headers"], d["verification"])
    _sheet(wb, "통합_Dataset", d["dataset_headers"], d["dataset"])
    _sheet(wb, "미수집변수", d["uncollected_headers"], d["uncollected"])
    _sheet(wb, "집계기준", d["rule_headers"], d["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames, "rows": len(d["dataset"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
