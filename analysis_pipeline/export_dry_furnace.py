"""dry_furnace_hourly.json → 검토용 xlsx (openpyxl, node 불필요)."""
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
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(10, min(24, len(str(hh)) + 3))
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
        ["설비", ", ".join(sc["equipment"])],
        ["시간 수", sc["rows"]],
        ["범위", f"{sc['range'][0]} ~ {sc['range'][1]}"],
        ["로그 갭", f"{sc['gap_count']} 구간 / {sc['gap_hours']} 시간"],
        ["존별 결측", json.dumps(sc["missing"], ensure_ascii=False)],
    ])
    _sheet(wb, "시간별_온도", data["hourly_headers"], data["hourly"])
    if data.get("verification"):
        _sheet(wb, "검증", data["verification_headers"], data["verification"])
    if data["report"].get("gaps"):
        _sheet(wb, "갭_목록", ["시작", "끝", "결측시간"], data["report"]["gaps"])
    _sheet(wb, "집계기준", data["rule_headers"], data["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames}, ensure_ascii=False))


if __name__ == "__main__":
    main()
