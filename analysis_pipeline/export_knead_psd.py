"""knead_psd_lot_features.json → 검토용 xlsx (openpyxl, node 불필요)."""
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
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(10, min(38, len(str(h)) + 3))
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
        ["연결 행수 (생산LotNo 있음)", sc["linked_rows"]],
        ["미연결 행수 (생산LotNo 없음)", sc["unlinked_rows"]],
        ["무효 행수 (재질코드 != MM-25FR)", sc["invalid"].get("재질코드", 0)],
        ["로트 수", sc["lot_keys"]],
    ])
    _sheet(wb, "로트별_입도특성", data["summary_headers"], data["summary"])
    _sheet(wb, "관리점별_통계", data["measure_headers"], data["measures"])
    if data.get("verification"):
        _sheet(wb, "검증", data["verification_headers"], data["verification"])
    _sheet(wb, "미연결_입도기록", data["unlinked_headers"], data["unlinked"])
    _sheet(wb, "집계기준", data["rule_headers"], data["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames}, ensure_ascii=False))


if __name__ == "__main__":
    main()
