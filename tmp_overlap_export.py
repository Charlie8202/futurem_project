"""혼련물 중첩 로트 목록 → 공유용 엑셀.

tmp_overlap_list.build() 결과를 생산부서가 바로 쓸 수 있는 통합문서로 만든다.
읽는 사람이 원본 엑셀에서 해당 행을 찾아갈 수 있도록 파일명·엑셀행을 함께 싣고,
용어와 판정 기준을 '읽는법' 시트에 적는다.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import tmp_overlap_list as ov
from analysis_pipeline.core import config as core_config

HEAD_FILL = PatternFill("solid", fgColor="1F3864")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=10)
TITLE_FONT = Font(bold=True, size=14)
WARN_FILL = PatternFill("solid", fgColor="FCE4D6")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

COLS = [
    ("제품", 10), ("로트번호", 13), ("shape", 11),
    ("최초성형시각", 17), ("혼련최초배출시각", 17), ("시간차_h", 9), ("시간차_분", 9),
    ("중첩구간_성형타수", 15), ("로트_전체성형타수", 15),
    ("직전로트", 13), ("직전로트_혼련최종배출", 19),
    ("성형_설비명", 13), ("성형_ERP자재코드", 19), ("성형_파일", 26), ("성형_엑셀행", 10),
    ("혼련_설비명", 11), ("혼련_자재코드", 14), ("혼련_PalletNo", 14),
    ("혼련_파일", 22), ("혼련_엑셀행", 10),
]

READ_ME = [
    ("무엇을 모은 자료인가", ""),
    ("", "같은 로트번호인데 혼련물 배출시각이 그 로트의 최초 성형시각보다 늦은 경우를 모았습니다."),
    ("", "성형 로트번호는 새 번호로 바뀌었는데 혼련은 이전 로트번호로 계속 배출돼 생긴 기록 불일치입니다."),
    ("", "즉 그 성형은 실제로는 직전 로트의 혼련물을 쓴 것으로 보입니다."),
    ("", ""),
    ("왜 중요한가", ""),
    ("", "혼련-성형 연결을 로트번호로 맞출 수 없어, 혼련물 대기시간·품질 추적 분석의 범위가 줄어듭니다."),
    ("", "현재 혼련 대기시간을 산출할 수 있는 로트는 634개 중 354개(56%)입니다."),
    ("", "로트번호 부여·혼련 기록 시점을 공정 실제와 맞추면 추적 가능 범위가 늘어납니다."),
    ("", ""),
    ("판정 기준", ""),
    ("", "혼련최초배출시각 > 최초성형시각 인 로트만 넣었습니다. 같거나 이른 정상 로트는 제외했습니다."),
    ("", "복수 로트 혼련 행은 적힌 로트 전부에 반영했습니다(쉼표로 적힌 경우)."),
    ("", "배출시각·성형시각이 빈 행은 셀 수 없어 제외했습니다."),
    ("", ""),
    ("열 읽는 법", ""),
    ("시간차_h", "혼련최초배출시각 − 최초성형시각. 클수록 어긋남이 큽니다."),
    ("시간차_분", "같은 값을 분으로 적었습니다. 1분 은 '1분 미만(초 단위)' 을 포함합니다."),
    ("중첩구간_성형타수", "혼련물이 아직 배출되지 않은 동안 돌아간 성형 타 수입니다."),
    ("로트_전체성형타수", "그 로트의 전체 성형 타 수입니다. 중첩구간이 전체에 가까우면 로트 내내 어긋난 것입니다."),
    ("직전로트", "같은 제품에서 이 로트 바로 앞에 성형하던 로트입니다. 이 로트의 혼련물을 썼을 것으로 추정합니다."),
    ("직전로트_혼련최종배출", "직전 로트의 마지막 혼련 배출시각입니다. 이 시각이 최초성형시각보다 이르면 추정이 뒷받침됩니다."),
    ("성형_파일 / 성형_엑셀행", "원본 성형 모니터링 엑셀에서 그 행을 찾는 위치입니다."),
    ("혼련_파일 / 혼련_엑셀행", "원본 혼련 엑셀에서 그 행을 찾는 위치입니다."),
    ("", ""),
    ("원본 파일", ""),
    ("", "혼련: 1_혼련_B7 1호/3호/4호.xlsx, 1_혼련_B7_2호·3호_MY-H53.xlsx"),
    ("", "성형: 2_성형_B7_모니터링.xlsx, 2_성형_B7_모니터링_MY-H53.xlsx"),
    ("", "엑셀행은 각 파일의 실제 행번호입니다(머리글 2행 포함). Ctrl+G 로 이동해 확인하십시오."),
    ("", ""),
    ("주의", ""),
    ("", "'직전로트' 는 성형 시작 순서로 추정한 값입니다. 현장 확인이 필요합니다."),
    ("", "이 자료는 기록 시점의 불일치를 보여주는 것이고, 제품 품질 이상을 뜻하지 않습니다."),
]


def style_header(ws, ncol, freeze="D2"):
    for c in range(1, ncol + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    # freeze_panes 를 두 번 지정하면 selection 요소가 중복돼 Excel 이 복구를 띄운다.
    # 호출부에서 한 번만 정하고 여기서만 설정한다.
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 30


def write_rows(ws, rows):
    ws.append([c for c, _w in COLS])
    for r in rows:
        ws.append([r[c] for c, _w in COLS])
    for i, (_c, w) in enumerate(COLS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    style_header(ws, len(COLS))
    gap_col = [c for c, _w in COLS].index("시간차_h") + 1
    for row in range(2, ws.max_row + 1):
        for c in range(1, len(COLS) + 1):
            ws.cell(row=row, column=c).border = BORDER
        gap = ws.cell(row=row, column=gap_col)
        gap.number_format = "0.0"
        if isinstance(gap.value, (int, float)) and gap.value > 4:
            for c in range(1, len(COLS) + 1):
                ws.cell(row=row, column=c).fill = WARN_FILL


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--output-xlsx", default="혼련물중첩_로트목록.xlsx")
    args = parser.parse_args()
    cfg = core_config.load_config(args.config)

    rows = ov.build(cfg)
    by_p = defaultdict(list)
    for r in rows:
        by_p[r["제품"]].append(r)

    wb = Workbook()

    # 읽는법
    ws = wb.active
    ws.title = "읽는법"
    ws["A1"] = "혼련물 중첩 로트 목록 — 읽는 법"
    ws["A1"].font = TITLE_FONT
    ws.append([])
    for label, text in READ_ME:
        ws.append([label, text])
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 108
    for row in range(2, ws.max_row + 1):
        ws.cell(row=row, column=1).font = Font(bold=True, size=10)
        ws.cell(row=row, column=2).alignment = Alignment(wrap_text=True, vertical="top")

    # 요약
    ws = wb.create_sheet("요약")
    ws.append(["항목", "값"])
    gaps = [r["시간차_h"] for r in rows]
    over4 = sum(1 for g in gaps if g > 4)
    over24 = sum(1 for g in gaps if g > 24)
    shots = sum(r["중첩구간_성형타수"] for r in rows)
    summary = [
        ("중첩 로트 수", len(rows)),
        ("영향 성형 타 수(중첩구간 합)", shots),
        ("시간차 최대 (h)", max(gaps) if gaps else 0),
        ("시간차 중앙값 (h)", sorted(gaps)[len(gaps) // 2] if gaps else 0),
        ("시간차 10분 이하 (기록 시각 오차 수준)", sum(1 for r in rows if r["시간차_분"] <= 10)),
        ("시간차 1h 초과", sum(1 for g in gaps if g > 1)),
        ("시간차 4h 초과 (재고 상한 초과)", over4),
        ("시간차 24h 초과", over24),
    ]
    for p, items in sorted(by_p.items()):
        summary.append((f"{p} 중첩 로트", len(items)))
    for k, v in summary:
        ws.append([k, v])
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 16
    style_header(ws, 2, freeze="A2")

    # 전체 + 제품별
    write_rows(wb.create_sheet("전체목록"), rows)
    for p, items in sorted(by_p.items()):
        write_rows(wb.create_sheet(p[:28]), items)

    out = Path(args.output_xlsx)
    wb.save(out)
    print(f"저장: {out.resolve()}")
    print(f"  시트: {wb.sheetnames}")
    print(f"  중첩 로트 {len(rows)}건 · 영향 성형 타 {shots:,}개")


if __name__ == "__main__":
    main()
