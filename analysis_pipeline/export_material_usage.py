"""material_usage.json → 검토용 xlsx (openpyxl, node 불필요)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

HEAD_FILL = PatternFill("solid", fgColor="4472C4")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def _sheet(wb, name, headers, rows, freeze="A2"):
    ws = wb.create_sheet(name[:31])
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for row in rows:
        ws.append(row)
    ws.freeze_panes = freeze
    for i, hh in enumerate(headers, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(10, min(32, len(str(hh)) + 3))
    return ws


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-json", required=True)
    parser.add_argument("--output-xlsx", required=True)
    args = parser.parse_args()
    data = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    sc = data["scope"]
    link = sc["원료Lot_실연결"]
    st = link.get("시간차", {})

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    _sheet(wb, "읽는법", ["항목", "설명"], [
        ["이 파일은", "혼련 사용 자재 내역을 배치·로트 단위 원료 투입 비율로 집계한 결과다."],
        ["Dataset 과의 관계", "통합 Dataset 에 아직 넣지 않았다. 상관·분산을 먼저 보고 승인 후 반영한다."],
        ["배치 경계", "총중량·혼련시작시각이 적힌 행이 배치 머리행. 혼련 Pallet No 로 묶으면 안 된다 — 한 Pallet 에 배치가 여럿 들어간다."],
        ["비율 분모", "배치 총중량. 쪼개진 조각을 합치지 않으면 자재 1종 조각이 비율 100% 로 잡힌다."],
        ["재생 원료", "폐배토·파연와·재생MgO 를 묶지 않는다 — 재활용 단계가 달라 열이력이 다르다."],
        ["폐배토", "혼련 이상으로 발생(비정상)해 공정 상태 지표로도 쓴다. 파연와는 금형교체·불량선별로 주기적 발생."],
        ["자재코드 접미", "공장 고유번호(B7=_2). 접두 C=혼련 소비 / T=입고 시험."],
        ["CFMG 4종", "품질 등급이 아니라 입도 구분이다 — 5-3mm·3-1mm·1mm이하·Mill(미분)."],
        ["원본 추적", "'배치' 시트의 파일·엑셀행으로 원본을 바로 찾을 수 있다."],
    ], freeze="A2")

    _sheet(wb, "요약", ["항목", "값"], [
        ["배치 전체", sc["배치_전체"]],
        ["배치 사용(정상)", sc["배치_사용"]],
        ["배치 병합(조각 2개)", f"{sc['배치_병합']}건 → {sc['병합후_배치']}배치"],
        ["배치 제외", sc["배치_제외"]],
        ["자재코드 중복 배치", sc["자재코드중복_배치"]],
        ["로트 수", sc["로트수"]],
        ["제품별 로트", json.dumps(sc["제품별_로트"], ensure_ascii=False)],
        ["시험원료 로트", sc["시험원료_로트"]],
        ["개발시험배합", sc["개발시험배합_로트"]],
        ["원료 Lot 실연결", f"매칭 {link['매칭']} · 미매칭 {link['미매칭']}"],
        ["실연결 시간차 중앙", f"{st.get('중앙')} 일"],
        ["실연결 시간차 P95", f"{st.get('P95')} 일"],
        ["실연결 시간차 최대", f"{st.get('최대')} 일 (장기 재고분)"],
        ["창 [t-45, t) 적중률", f"{st.get('창_t45_t0_적중률', 0) * 100:.1f}%"],
        ["구 창 [t-90, t-30) 적중률", f"{st.get('구창_t90_t30_적중률', 0) * 100:.1f}%"],
    ])

    _sheet(wb, "로트별_원료비율", data["lot_headers"], data["lots"], freeze="B2")
    _sheet(wb, "변수_분산", data["dispersion_headers"], data["dispersion"])
    _sheet(wb, "배치", data["batch_headers"], data["batches"], freeze="C2")
    _sheet(wb, "제외_병합_배치",
           data["batch_headers"],
           [r for r in data["batches"]
            if r[data["batch_headers"].index("판정")] != "사용"], freeze="C2")
    _sheet(wb, "원료Lot_실연결", data["raw_lot_link_headers"], data["raw_lot_link"], freeze="B2")
    _sheet(wb, "자재묶음", ["묶음", "자재코드(공장번호 제외)"],
           [[g, " | ".join(c)] for g, c in data["groups"].items()])
    _sheet(wb, "집계기준", data["rule_headers"], data["rules"])

    out = Path(args.output_xlsx)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(json.dumps({"output": str(out), "sheets": wb.sheetnames,
                      "lots": len(data["lots"]), "batches": len(data["batches"])},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
