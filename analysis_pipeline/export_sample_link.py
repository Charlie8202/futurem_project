"""샘플 단위 연계 → Excel.

소지비중을 측정한 그 벽돌의 최종 물성을 1:1 로 이은 표를 사람이 열어볼 수
있게 낸다. 원본 추적 정보(G3·G4 파일명·엑셀행)를 함께 실어 현장에서 확인할
수 있게 한다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD_FILL = PatternFill("solid", fgColor="1F3864")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=10)
GROUP_FILL = PatternFill("solid", fgColor="D9E1F2")

READ_ME = [
    ("무엇을 모은 자료인가", ""),
    ("", "성형검사에서 소지비중을 측정한 그 벽돌이 후공정 검사로 넘어가 물성·화학을"),
    ("", "측정받은 것을 1:1 로 이었습니다. 한 행이 벽돌 1매입니다."),
    ("", ""),
    ("연결 키", ""),
    ("", "성형검사(G3)의 '제품검사 의뢰번호' + '차수' = 후공정검사(G4)의 '의뢰번호' + '차수'"),
    ("", "MES 검사항목 마스터가 물성 3개를 '표본추출수 2 · 불량허용수 0' 으로 검사합니다."),
    ("", "차수 1·2 가 그 2매입니다."),
    ("", ""),
    ("왜 샘플 단위인가", ""),
    ("", "품질 변동의 31~33% 가 로트 '안' 에서 생깁니다(소지비중 실측)."),
    ("", "로트의 54~69% 는 한 로트 안에서 적합과 이탈이 함께 나타납니다."),
    ("", "로트 평균을 쓰면 그 변동이 사라지고 라벨의 절반이 부정확해집니다."),
    ("", "내화물은 혼합물이라 같은 로트라도 벽돌마다 다릅니다."),
    ("", ""),
    ("범위와 한계", ""),
    ("", "G3 의 '제품검사 의뢰번호' 가 채워진 샘플만 연결됩니다(채움률 13.3%)."),
    ("", "나머지는 소지비중만 측정하고 후공정으로 넘기지 않은 샘플입니다."),
    ("", "로트 단위 통합 Dataset 을 대체하지 않습니다 — 쓰임이 다릅니다."),
    ("", "로트 단위: 혼련·성형 조건과 품질의 관계. 샘플 단위: 중간 관문과 최종 물성의 관계."),
    ("", ""),
    ("열 묶음", ""),
    ("식별", "제품검사의뢰번호 · 차수 · 로트번호 · 제품 · shape · 성형기 · 대차번호"),
    ("성형 검사", "단중 · 소지부피 · 소지비중 · 성형 시점 온습도 · 평가"),
    ("후공정 검사", "중량 · 건조시간 · 기공률 · 부피비중 · 압축강도 · 열간곡강도 · 화학 6종 · 평가"),
    ("추적", "G3·G4 의 파일명과 엑셀 행번호 — 원본에서 Ctrl+G 로 이동해 확인하십시오"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-json", required=True)
    ap.add_argument("--output-xlsx", required=True)
    args = ap.parse_args()

    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    headers = data["headers"]
    rows = data["samples"]

    wb = Workbook()

    ws = wb.active
    ws.title = "읽는법"
    ws["A1"] = "샘플 단위 연계 — 읽는 법"
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for label, text in READ_ME:
        ws.append([label, text])
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 104
    for r in range(2, ws.max_row + 1):
        ws.cell(row=r, column=1).font = Font(bold=True, size=10)
        ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")

    ws = wb.create_sheet("요약")
    ws.append(["항목", "값"])
    sc = data["scope"]
    for k, v in sc.items():
        ws.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v])
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 60
    for c in range(1, 3):
        ws.cell(row=1, column=c).fill = HEAD_FILL
        ws.cell(row=1, column=c).font = HEAD_FONT
    ws.freeze_panes = "A2"

    ws = wb.create_sheet("샘플연계")
    ws.append(headers)
    for r in rows:
        ws.append(r)
    for i, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=i)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = max(9, min(18, len(h) + 4))
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    ws = wb.create_sheet("집계기준")
    ws.append(data["rule_headers"])
    for r in data["rules"]:
        ws.append(r)
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 104
    for r in range(2, ws.max_row + 1):
        ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    for c in range(1, 3):
        ws.cell(row=1, column=c).fill = HEAD_FILL
        ws.cell(row=1, column=c).font = HEAD_FONT

    ws = wb.create_sheet("검증")
    ws.append(data["verification_headers"])
    for r in data["verification"]:
        ws.append(r)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 10
    ws.column_dimensions["C"].width = 44
    for c in range(1, 4):
        ws.cell(row=1, column=c).fill = HEAD_FILL
        ws.cell(row=1, column=c).font = HEAD_FONT

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames,
                      "rows": len(rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
