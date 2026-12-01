"""연속추정 로트 연결 (2026-11-30 사용자 승인 — 「같은 날」 엄격 조건).

제품검사 시료 중 생산 LotNo 칸도 비고도 로트를 알려 주지 않는 시료를, 같은 검사 파일 안에서 **같은 자재코드가 끊기지 않고
이어지는 행 묶음**의 로트로 잇는다. 아래 조건을 모두 만족할 때만 잇는다(시험 정답률 99.41%, LOG 57절):

1. 묶음 안에 알려진 로트(원본 LotNo · 비고 로트번호 · 비고 의뢰번호)가 **정확히 1개**
2. 시료의 채취일이 그 로트의 알려진 시료 중 하나와 **같은 날**(달력 날짜) — 로트 기재 시료보다 이른 날은 잇지 않는다
3. 시료의 생산 LotNo 칸이 **비어 있다** — S형 번호(260722S0013 등) 처럼 값이 있는데 로트 꼴이 아닌 시료는 로트에서 제외(사용자 결정)

용도: **사내 참고 통계 · 판정에만** 들어간다. 고객사 판정(core/lot_specs.customer_verdicts)은 생산 LotNo 칸 시료만 쓴다.
G4 로트 집계(group4_feature_pipeline)와 제품검사 산출물(product_inspection_pipeline)이 이 함수 하나를 같이 쓴다 —
두 곳의 연결이 어긋나지 않게. 독립 검증(verify_lot_dataset)은 이 모듈을 쓰지 않고 다시 구현해 대조한다.
"""
from __future__ import annotations

SOURCE = "연속추정"


def infer_same_day(items):
    """items: 시료 목록 — 각 dict 에 file · row(파일 안 행 순서) · material · lot(알려진 로트, 없으면 '') ·
    lotno_raw(생산 LotNo 칸 글자) · day(채취 datetime 또는 None).

    반환: {items 의 위치: 추정 로트}. items 는 고치지 않는다.
    """
    order = sorted(range(len(items)), key=lambda i: (items[i]["file"], items[i]["row"]))
    out = {}
    blk = []

    def flush(block):
        known = [items[i] for i in block if items[i]["lot"]]
        lots = {k["lot"] for k in known}
        if len(lots) != 1:
            return
        lot = next(iter(lots))
        days = {k["day"].date() for k in known if k["day"] is not None}
        for i in block:
            it = items[i]
            if it["lot"] or it["lotno_raw"] or it["day"] is None:
                continue
            if it["day"].date() in days:
                out[i] = lot

    prev = None
    for i in order:
        key = (items[i]["file"], items[i]["material"])
        if key != prev and blk:
            flush(blk)
            blk = []
        blk.append(i)
        prev = key
    if blk:
        flush(blk)
    return out
