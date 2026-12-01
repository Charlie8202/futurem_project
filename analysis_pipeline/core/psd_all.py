"""혼련물 입도 All 양식(2026-11 MES 다운로드, `1b_혼련_입도_B67_All_*.xlsx`) → 기존 1b 양식 (2026-12-01 사용자 승인).

All 양식 (54열)
- 머리글 2행. 검사 1건 = 2행: **위 행 = 의뢰 정보 + 관리점별 규격(하한 · 상한 2칸)**, **아래 행 = 측정값**(하한 칸 자리).
- 맨 끝 요약 5쌍(평균 · 표준편차 · 시료수 · 최대값 · 최소값) — 계산값이라 데이터가 아니다(설비명 칸에 그 글자).
- 기존 1b 양식(36열)에는 「검사유형」 열이 있는데 All 양식에는 없다 → 빈칸.

기존 1b 양식(`1b_혼련_입도.xlsx`, 36열, 1행 = 1검사)으로 옮겨 knead_psd_feature_pipeline 을 고치지 않고 쓴다.
값은 바꾸지 않는다 — 측정값은 아래 행, 의뢰 정보는 위 행의 값을 그대로 옮긴다. 채취일자가 1900 · 1663 · 3823 년처럼
이상한 행도 값은 그대로 둔다(집계에서 날짜 없음으로 센다).

규격(위 행)은 검사마다 그 검사의 MES 규격이다 — `spec_rows` 로 따로 낸다(입도 판정 MES 규격 행 일원화, 2026-12-01 사용자 결정).

커밋본 1b 와 겹치는 검사(재질코드 + 의뢰일시 + 설비명 + 검사차수)는 **새 파일 값을 쓴다**(사용자 결정 2026-12-01 — 입도만).
`drop_committed_psd` 가 커밋본 사본에서 겹치는 검사를 뺀다(G2 · G4 는 반대로 All 에서 뺀다).
"""
from __future__ import annotations

from collections import Counter

from analysis_pipeline.core import sources as core_sources

SUMMARY = {"평균", "표준편차", "시료수", "최대값", "최소값", "Cp", "Cpk", "Cpu", "Cpl"}

# 기존 1b 머리글 2행 (커밋본 1b_혼련_입도.xlsx 그대로)
SIEVES = ["8.00+", "8.00~4.00", "4.75+", "4.75~3.35", "4.75~1.00", "4.00~1.00", "3.35+", "2.80+", "2.80~1.00",
          "2.36+", "2.00~1.00", "1.00+", "1.00-", "0.300+", "0.300-", "0.150+", "0.150~0.075", "0.075-", "0.045-"]
LEGACY_TOP = (["No", "재질코드", "의뢰일시", "설비명", "CHK_VAL", "배합\n코드", "검사\n차수", "생산 LotNo.", "입도(%)"]
              + [None] * (len(SIEVES) - 1)
              + ["검사유형", "평가", "제품구분", "의뢰자", "검사자", "채취일자", "완료일자", "샘플\n표기일자", "비고"])
LEGACY_SUB = [None] * 8 + SIEVES + [None] * 9
INFO = ["No", "재질코드", "의뢰일시", "설비명", "CHK_VAL", "배합 코드", "검사 차수", "생산 LotNo.",
        "평가", "제품구분", "의뢰자", "검사자", "채취일자", "완료일자", "샘플 표기일자", "비고"]
# 규격 · 판정용 5개 관리점(기존 집계 PSD_POINTS 와 같은 체)
SPEC_POINTS = {"3.35+": "혼련입도_3.35mm이상", "2.80+": "혼련입도_2.80mm이상", "1.00+": "혼련입도_1.00mm이상",
               "0.300-": "혼련입도_0.300mm이하", "0.075-": "혼련입도_0.075mm이하"}


def _t(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _all_index(rows) -> tuple[dict, dict]:
    """All 머리글 → (정보 열 {이름: 위치}, 체 {체: 하한/측정 칸 위치}). 체는 2칸(하한 · 상한) 중 첫 칸."""
    top = [_t(x).replace("\n", " ") for x in rows[0]]
    sub = [_t(x) for x in rows[1]]
    info = {}
    for name in INFO:
        n = core_sources.norm(name)
        for i, h in enumerate(top):
            if core_sources.norm(h) == n:
                info[name] = i
                break
    missing = [n for n in INFO if n not in info]
    if missing:
        raise ValueError(f"입도 All 머리글에 없는 열: {missing}")
    sieve = {}
    for i, s in enumerate(sub):
        if s in SIEVES and s not in sieve:
            sieve[s] = i
    if len(sieve) != len(SIEVES):
        raise ValueError(f"입도 All 체 열 {len(sieve)}/{len(SIEVES)} — 양식 확인 필요")
    return info, sieve


def pairs(rows):
    """(위 행, 아래 행, 엑셀 행 번호) 목록 + 건수표. 위 행 = No 가 숫자이고 재질코드가 있는 행."""
    info, _ = _all_index(rows)
    out, count = [], Counter()
    i = 2
    while i < len(rows):
        r = rows[i]
        no, mat, eq = _t(r[info["No"]]) if r else "", _t(r[info["재질코드"]]) if r else "", _t(r[info["설비명"]]) if r else ""
        if eq in SUMMARY or (not no and not mat and any(_t(x) in SUMMARY for x in r[:6])):
            count["요약행"] += 1
            i += 1
            continue
        if no.isdigit() and mat:
            bot = rows[i + 1] if i + 1 < len(rows) else None
            if bot is None or _t(bot[info["No"]]):
                count["측정행없음"] += 1
                i += 1
                continue
            out.append((r, bot, i + 1))
            count["검사"] += 1
            i += 2
            continue
        if any(not _blank(x) for x in (r or [])):
            count["기타행"] += 1
        i += 1
    return out, count


def to_legacy_rows(rows):
    """All 행 → 기존 1b 양식 행(머리글 2행 포함). 반환 (행, 건수표)."""
    info, sieve = _all_index(rows)
    width = len(LEGACY_TOP)
    heads = core_sources.combine_headers([LEGACY_TOP, LEGACY_SUB])
    L = {h: i for i, h in enumerate(heads)}
    out = [list(LEGACY_TOP), list(LEGACY_SUB)]
    prs, count = pairs(rows)
    for top, bot, _ex in prs:
        row = [None] * width
        for name in INFO:
            row[L[core_sources.norm(name)]] = top[info[name]]
        for s in SIEVES:
            row[L[f"입도(%)__{core_sources.norm(s)}"]] = bot[sieve[s]]
        out.append(row)
    return out, count


def spec_rows(rows, file_name=""):
    """검사마다 MES 규격 → [재질코드, 의뢰일시, 설비명, 검사차수, 생산LotNo, 채취일자, 관리점, 하한, 상한, 측정값, 파일]."""
    info, sieve = _all_index(rows)
    out = []
    for top, bot, _ex in pairs(rows)[0]:
        for s in SPEC_POINTS:
            j = sieve[s]
            lo, hi = top[j], top[j + 1] if j + 1 < len(top) else None
            if _blank(lo) and _blank(hi):
                continue
            out.append([_t(top[info["재질코드"]]), _t(top[info["의뢰일시"]]), _t(top[info["설비명"]]),
                        _t(top[info["검사 차수"]]), _t(top[info["생산 LotNo."]]), _t(top[info["채취일자"]]), s,
                        None if _blank(lo) else float(lo), None if _blank(hi) else float(hi),
                        None if _blank(bot[j]) else float(bot[j]), file_name])
    return out


def inspection_key(row, idx) -> tuple:
    """검사 키 = (재질코드, 의뢰일시, 설비명, 검사차수) — 글자로 비교. idx = 그 네 열의 위치."""
    return tuple(_t(row[i]) for i in idx)


def drop_committed_psd(committed_files, all_files):
    """커밋본 1b 사본에서 All 에 있는 검사를 뺀다(새 파일 우선 — 2026-12-01 사용자 결정). 스냅숏 사본만 다시 쓴다.

    all_files 는 to_legacy_rows 로 바꾼 사본(1b 양식). 반환 {커밋본 파일: (전, 뺌, 후)}.
    """
    import openpyxl
    heads = core_sources.combine_headers([LEGACY_TOP, LEGACY_SUB])
    idx = [heads.index(core_sources.norm(h)) for h in ("재질코드", "의뢰일시", "설비명", "검사 차수")]
    seen = set()
    for fp in all_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for r in wb.active.iter_rows(min_row=3, values_only=True):
            if r and _t(r[0]).isdigit():
                seen.add(inspection_key(r, idx))
        wb.close()
    report = {}
    for fp in committed_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
        wb.close()
        keep = rows[:2] + [r for r in rows[2:] if not (r and _t(r[0]).isdigit() and inspection_key(r, idx) in seen)]
        n_before = sum(1 for r in rows[2:] if r and _t(r[0]).isdigit())
        n_after = sum(1 for r in keep[2:] if r and _t(r[0]).isdigit())
        report[str(fp)] = (n_before, n_before - n_after, n_after)
        if n_before != n_after:
            out = openpyxl.Workbook(write_only=True)
            ws = out.create_sheet("Sheet1")
            for r in keep:
                ws.append(r)
            out.save(fp)
    return report
