"""성형 모니터링 All 양식(2026-11 MES 다운로드, `2_성형_B7_모니터링_?호_All_*.xlsx`) 처리.

1. 양식 맞추기(`to_legacy_rows`)
   All 양식은 기존 27열 + 「충진깊이 /성형치수」 1열(28열)이다. 이 열은 MES 가 계산해 준 충진비율이고,
   우리가 계산하는 충진비율(= 충진깊이 / 성형치수)과 같다(2026-11-25 실측 336,585타 일치, 성형치수 0 인 1,864타 제외).
   사용자 결정 (가)(2026-11-25): **원본에는 보존하고(추출 .json), 분석은 지금처럼 직접 계산한다.**
   그래서 실행용 사본에서는 이 열을 빼 기존 27열 양식으로 맞추고(기존 코드는 머리글이 같아야 읽는다),
   빼기 전에 「MES 열 = 계산 충진비율」 검증을 건수로 남긴다.
2. 커밋본과 겹치는 타 빼기(`drop_committed`)
   커밋본 G2(~2026-08-31, M-25FR · MY-H53)와 All(2026-08~11, 전 재질)이 2026-08 에 겹친다 —
   8월 M-25FR 5,093타가 키·값 모두 같다(2026-11-25 대조). 사용자 결정: 겹치는 타는 커밋본 값을 쓰고
   All 에서는 커밋본에 없는 타만 더한다. 키 = 작업일자 + 설비코드 + 주간계획번호 + Pallet No + ERP자재코드 + 성형 순번.
"""
from __future__ import annotations

from collections import Counter

from analysis_pipeline.core import sources as core_sources

RATIO_HEADER = "충진깊이 /성형치수"
KEY_HEADERS = ["작업일자", "설비코드", "주간계획번호", "재료번호 (Pallet No)", "ERP자재코드", "성형 순번"]
TOL = 0.0051            # MES 열은 소수 둘째 자리 반올림 값이다


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _t(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def to_legacy_rows(rows):
    """All 양식 → 기존 27열 양식. 반환 (행, 건수표 — 충진비율 검증 포함)."""
    heads = core_sources.combine_headers([rows[0], rows[1]])
    if core_sources.norm(RATIO_HEADER) not in heads:
        raise ValueError(f"성형 All 머리글에 '{RATIO_HEADER}' 가 없다 — 양식 확인 필요")
    ir = heads.index(core_sources.norm(RATIO_HEADER))
    idp, ids = heads.index("충진깊이"), heads.index("성형치수")
    count = Counter()
    for r in rows[2:]:
        if not r or not _t(r[0]).isdigit():
            continue
        count["타"] += 1
        mes = _num(r[ir]) if ir < len(r) else None
        depth, dim = _num(r[idp]), _num(r[ids])
        if mes is None:
            count["MES충진비율_빈칸"] += 1
        elif dim is None or depth is None or dim <= 0:
            count["성형치수0이하_비교불가"] += 1
        elif abs(depth / dim - mes) <= TOL:
            count["MES충진비율_일치"] += 1
        else:
            count["MES충진비율_불일치"] += 1
    out = [list(r[:ir]) + list(r[ir + 1:]) for r in rows]
    return out, count


def key_of(row, idx) -> tuple:
    return tuple(_t(row[i]) if i < len(row) else "" for i in idx)


def drop_committed(all_files, committed_files):
    """All 사본에서 커밋본 G2 에 이미 있는 타를 뺀다. 스냅숏 사본만 다시 쓴다. 반환 {파일: (전, 뺌, 후)}."""
    import openpyxl

    def key_index(header_rows):
        heads = core_sources.combine_headers(header_rows)
        return [heads.index(core_sources.norm(h)) for h in KEY_HEADERS]

    seen = set()
    for fp in committed_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        it = wb.active.iter_rows(values_only=True)
        idx = key_index([next(it), next(it)])
        for r in it:
            if r and _t(r[0]).isdigit():
                seen.add(key_of(r, idx))
        wb.close()
    report = {}
    for fp in all_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
        wb.close()
        idx = key_index(rows[:2])
        # 2026-01~07 All 몇 개에 칸이 하나도 없는 행이 있다(2026-12-01 — 1호 2605 · 2606 · 3호 2601-2602 · 4호 2605). 타가 아니므로 그대로 둔다
        is_shot = lambda r: bool(r) and _t(r[0]).isdigit()
        keep = rows[:2] + [r for r in rows[2:] if not (is_shot(r) and key_of(r, idx) in seen)]
        n_before = sum(1 for r in rows[2:] if is_shot(r))
        n_after = sum(1 for r in keep[2:] if is_shot(r))
        report[str(fp)] = (n_before, n_before - n_after, n_after)
        if n_before != n_after:
            out = openpyxl.Workbook(write_only=True)
            ws = out.create_sheet("Sheet1")
            for r in keep:
                ws.append(r)
            out.save(fp)
    return report
