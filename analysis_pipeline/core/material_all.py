"""원료 입고검사(CFMG · CFMH · CFMR) 2026-11 MES 다운로드 → 커밋본 CFMG 49열 양식으로 맞춘다.

새 파일은 값이 없는 입도 구간 열을 MES 가 빼고 내보내 열 수가 다르다(CFMG 42 · CFMH 46 · CFMR 44,
커밋본 `0_원료_CFMG.xlsx` 49열 — 2026-11-25 확인. 새 파일에만 있는 열은 없다). 검증 코드 몇 곳이
열 위치로 읽으므로, 머리글 이름으로 커밋본 자리에 옮기고 없는 열은 빈칸으로 둔다. 값은 바꾸지 않는다.

CFMH · CFMR 은 사용자 결정(2026-11-25)대로 사용자재 실투입 배치의 원료 Lot 실연결에만 쓴다
(config.sources.material_inbound). 원료 물성 feature(CFMG 시간창)에는 넣지 않는다.
"""
from __future__ import annotations

from collections import Counter

from analysis_pipeline.core import sources as core_sources

LEGACY_TOP = ["No", "채취일", "Lot No", "자재코드", "합부", "공급사명", "검사번호", "검사항목"] + [None] * 39 + ["구매오더", "통지내역"]
LEGACY_SUB = [None] * 7 + ["외관", "5.00+", "5.00~4.75", "4.75+", "4.75~3.35", "4.75~2.80", "3.35~2.80", "2.80+",
                           "2.80~2.36", "2.80~1.00", "2.80-", "2.36~2.00", "2.36-", "2.00~1.40", "1.40~1.00", "1.00+",
                           "1.00~0.71", "1.00~0.300", "1.00-", "0.71~0.500", "0.500~0.300", "0.300+", "0.300~0.150",
                           "0.150~0.075", "0.075+", "0.075-", "기공율", "부피비중", "흡수율", "수분", "Al2O3", "CaO",
                           "Fe2O3", "Ig-Loss", "MgO", "SiO2", "백,황갈색 미전융", "갈색 미전융", "미전융 합", "C/S",
                           None, None]


def to_legacy_rows(rows):
    heads = core_sources.combine_headers([rows[0], rows[1]])
    legacy = core_sources.combine_headers([LEGACY_TOP, LEGACY_SUB])
    extra = [h for h in heads if h not in legacy]
    if extra:
        raise ValueError(f"원료 입고검사 파일에 커밋본에 없는 열이 있다: {extra} — 양식 확인 필요")
    pos = {h: i for i, h in enumerate(heads)}
    pick = [pos.get(h) for h in legacy]
    out = [list(LEGACY_TOP), list(LEGACY_SUB)]
    count = Counter()
    for r in rows[2:]:
        if not r or not any(v not in (None, "") for v in r):
            continue
        out.append([r[i] if i is not None and i < len(r) else None for i in pick])
        count["행"] += 1
    count["빈칸으로_채운_열"] = sum(1 for i in pick if i is None)
    return out, count
