"""혼련 사용자재 All(1c, 2026-11 MES 다운로드) → 혼련 조건(G1) 양식 사본.

2026-09~11 은 G1 혼련 원본(`1_혼련_B7 N호`)이 없다. 1c 는 G1 의 42열을 모두 담는다(2026-11-25 커밋본 대조:
B7 #1 2,683배치 전부 · 조건값 차이 0, LOG 52). 1c 는 배치 1개 = 머리행(총중량 · 혼련시작시각 · 바인더온도가 있는 행)
+ 자재행 여러 개다. **배치마다 머리행 1개만** G1 42열로 옮긴다 — 자재행끼리 묶어 행 수를 곱하지 않는다.

대상 혼련기는 config.knead_condition_equipment(설비명 앞머리)로 고른다. 2026-11-25 사용자 결정 (나):
혼련 조건은 B7 혼련기에서만 수집된다 — B6 1c 는 혼련시간 · 혼련물온도 · 모터전류가 전부 비어 있고
바인더온도도 B7 과 수준이 달라(중앙 10.9~156.6℃) 조건 변수로 쓰지 않는다. B6 수집이 시작되면 config 에 더한다.

값은 바꾸지 않는다(머리행의 셀 그대로).
"""
from __future__ import annotations

from collections import Counter

from analysis_pipeline.core import sources as core_sources

# 기존 G1 머리글 2행(커밋본 1_혼련_B7 N호.xlsx 그대로 — 줄바꿈은 정규화 뒤 같아진다)
G1_TOP = ["SEQ", "공정", "자재코드", "재질", "수량", "단중", "총중량", "근무조", "혼련시작시각", "배출시각", "작업일자", "작업자",
          "설비명", "바인더온도", None, "배토온도", None, None, "저장위치명", "보관위치명", "ERP자재", "생산 버젼",
          "협력작업 방법구분", "Scrap 수량", "원료투입(초)", None, "액상투입(초)", None, "미분투입(초)", None,
          "배출전 혼련시간 (초)", "총 혼련시간 (초)", "혼련물 온도", "열풍로 온도", "Mixer모터 전류값", "혼련 Pallet No",
          "성형 Lot No", "오더번호", "오더유형", "ERP전송", None, "등록일시"]
G1_SUB = [None] * 13 + ["1", "2", "1", "2", "3"] + [None] * 6 + ["소요시간", "혼련시간", "소요시간", "혼련시간", "소요시간", "혼련시간"] \
    + [None] * 9 + ["구분", "일시", None]


def _t(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def to_g1_rows(rows, equipment_prefixes):
    """1c All 행 → G1 양식 행(머리글 2행 포함). 반환 (행, 건수표)."""
    heads = core_sources.combine_headers([rows[0], rows[1]])
    g1_heads = core_sources.combine_headers([G1_TOP, G1_SUB])
    missing = [h for h in g1_heads if h not in heads]
    if missing:
        raise ValueError(f"1c All 에 G1 열이 없다: {missing}")
    pick = [heads.index(h) for h in g1_heads]
    i_start, i_total, i_equip = heads.index("혼련시작시각"), heads.index("총중량"), heads.index("설비명")
    prefixes = tuple(p.replace(" ", "") for p in equipment_prefixes)
    out = [list(G1_TOP), list(G1_SUB)]
    count = Counter()
    for r in rows[2:]:
        if not r or not any(v not in (None, "") for v in r):
            continue
        cell = lambda i: r[i] if i < len(r) else None   # 사본을 다시 쓰면 끝의 빈 칸이 잘려 행이 짧아진다
        is_head = _t(cell(i_start)) != "" or _t(cell(i_total)) != ""
        if not is_head:
            count["자재행"] += 1
            continue
        equip = _t(cell(i_equip)).replace(" ", "")
        if not equip.startswith(prefixes):
            count["배치_대상외설비"] += 1
            continue
        count["배치"] += 1
        out.append([r[i] if i < len(r) else None for i in pick])
    return out, count


# ── 커밋본과 겹치는 배치 빼기 (2026-12-01 — 1c All 2026-01~08 반영) ─────────────────────────────
# 1c All(B7 전 재질)은 2026-01~08 커밋본(G1 `1_혼련_B7 N호` · 1c `…_M-25FR_2308-2608`, M-25FR · MY-H53)과 기간이 겹친다.
# 겹치는 배치는 커밋본 값(값 차이 0 — 2026-12-01 대조: G1 2,978 · 1c 2,892배치)을 쓰고 All 에서 뺀다. 두 번 들어가면
# 혼련 조건 평균 · 사용자재 비율이 틀어진다. 배치 키 = (설비명 공백 제거, 혼련시작시각 분 단위).

def _batch_key(equip, start) -> tuple:
    return (_t(equip).replace(" ", ""), _t(start)[:16])


def committed_batch_keys(files) -> set:
    """커밋본 G1 · 1c 파일 → 배치 키 집합. 머리글 1행에서 「설비명」 · 「혼련시작시각」 위치를 찾는다."""
    import openpyxl
    keys = set()
    for fp in files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        it = wb.active.iter_rows(values_only=True)
        head = [_t(x) for x in next(it)]
        next(it, None)
        i_s, i_e = head.index("혼련시작시각"), head.index("설비명")
        for r in it:
            if r and i_s < len(r) and _t(r[i_s]):
                keys.add(_batch_key(r[i_e], r[i_s]))
        wb.close()
    return keys


def drop_committed_batches(rows, keys):
    """1c All 행(머리글 2행 포함)에서 커밋본에 있는 배치를 통째로 뺀다(머리행 + 그 뒤 자재행). 반환 (행, 뺀 배치 수, 남긴 배치 수)."""
    head = [_t(x) for x in rows[0]]
    i_s, i_e, i_w = head.index("혼련시작시각"), head.index("설비명"), head.index("총중량")
    out, drop, keep, skipping = list(rows[:2]), 0, 0, False
    cell = lambda r, i: r[i] if i < len(r) else None
    for r in rows[2:]:
        if r and (_t(cell(r, i_s)) or _t(cell(r, i_w))):        # 배치 머리행 — 새 배치 시작
            skipping = _batch_key(cell(r, i_e), cell(r, i_s)) in keys
            drop += skipping
            keep += not skipping
        if not skipping:
            out.append(r)
    return out, drop, keep
