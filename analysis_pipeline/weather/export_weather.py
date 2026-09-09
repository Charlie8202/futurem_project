"""weather_linked.json → 검토용 xlsx (openpyxl, node 불필요)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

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
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(10, min(40, len(str(h)) + 4))
    return ws


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--output-xlsx", required=True)
    args = parser.parse_args()
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    cov = data["coverage"]
    summary_rows = [
        ["기상 범위", f"{cov['기상범위'][0]} ~ {cov['기상범위'][1]}"],
        ["기상 시간 수", cov["기상시간수"]],
        ["G1 연결 혼련행", cov["group1"]["연결행수"]],
        ["G1 매칭 / 매칭율", f"{cov['group1']['매칭']} / {cov['group1']['매칭율']}"],
        ["G1 집계행(로트+혼련설비)", cov["group1"]["집계행수"]],
        ["G2 연결 성형샷", cov["group2"]["연결행수"]],
        ["G2 매칭 / 매칭율", f"{cov['group2']['매칭']} / {cov['group2']['매칭율']}"],
        ["G2 집계행(로트+설비+shape)", cov["group2"]["집계행수"]],
        ["기상 기온·습도 결측", f"{data['weather_report']['missing']['temp']} / {data['weather_report']['missing']['humidity']}"],
        ["기상 시간 간격 이상", data["weather_report"]["gap_count"]],
    ]
    _sheet(wb, "연계_요약", ["항목", "값"], summary_rows)

    if data.get("verification"):
        _sheet(wb, "검증", data["verification_headers"], data["verification"])
    _sheet(wb, "G1_혼련_기상", data["g1_weather_headers"], data["g1_weather"])
    _sheet(wb, "G2_성형_기상", data["g2_weather_headers"], data["g2_weather"])
    _sheet(wb, "집계기준", ["구분", "적용기준"], data["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames}, ensure_ascii=False))


if __name__ == "__main__":
    main()
