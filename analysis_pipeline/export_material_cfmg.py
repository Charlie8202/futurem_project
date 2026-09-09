"""material_cfmg_lot_quality.json → 검토용 xlsx (openpyxl, node 불필요)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

HEAD_FILL = PatternFill("solid", fgColor="4472C4")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def _sheet(wb, name, headers, rows):
    ws = wb.create_sheet(name[:31])
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    for i, hh in enumerate(headers, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(10, min(36, len(str(hh)) + 3))
    return ws


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--output-xlsx", required=True)
    args = parser.parse_args()
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    sc = data["scope"]
    _sheet(wb, "요약", ["항목", "값"], [
        ["원본 행수", sc["raw_rows"]],
        ["원료 로트+등급 수", sc["lot_grade_keys"]],
        ["고유 원료 로트", sc["unique_lots"]],
        ["BOM 가중치", json.dumps(data["bom_weights"], ensure_ascii=False)],
    ] + [[f"{g} 등급", f"{c['로트수']} 로트, {c['채취일_범위'][0]} ~ {c['채취일_범위'][1]}"]
         for g, c in sc["grade_coverage"].items()])
    _sheet(wb, "원료로트_성적", data["lot_quality_headers"], data["lot_quality"])
    if data.get("verification"):
        _sheet(wb, "검증", data["verification_headers"], data["verification"])
    _sheet(wb, "집계기준", data["rule_headers"], data["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames}, ensure_ascii=False))


if __name__ == "__main__":
    main()
