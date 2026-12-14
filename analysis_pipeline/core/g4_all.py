"""후공정 검사 All 양식(2026-11 MES 다운로드) → 기존 G4 양식으로 바꾼다.

All 양식 (`4_검사_B7_All_*.xlsx`, 53열)
- 머리글 2행. 시료 1건 = 2행: **위 행 = 의뢰 정보 + 규격(하한·상한)**, **아래 행 = 측정값**(사용자 확인 2026-11-25).
  물성·성분 블록은 항목마다 2칸(하한 · 상한)이고, 아래 행은 그 첫 칸에만 측정값이 있다.
- 맨 끝 요약 5쌍(평균·표준편차·시료수·최대값·최소값) — 계산값이라 데이터가 아니다.
- 의뢰 묶음 사이 빈 행 1개는 원래 양식의 구분 행(번호 연속, 2026-11-25 점검).

기존 G4 양식 (`4_검사_B7_M-25FR.xlsx`, 60열, 1행 = 1시료)으로 옮겨, 기존 집계 코드(group4_feature_pipeline 등)를
고치지 않고 쓴다. All 양식에 없는 열(대차번호 · 성형조건 · Cr2O3 · 건조/소성 후 물성 · 습식 · 점도 · 설비명)은 빈칸이다.
값은 바꾸지 않는다 — 측정값은 아래 행, 의뢰 정보는 위 행의 값을 그대로 옮긴다.

규격(위 행)은 `specs_from_rows` 로 따로 모은다 → quality_specs 근거(재질별 규격 행 빈도).
"""
from __future__ import annotations

from collections import Counter, defaultdict

from analysis_pipeline.core import sources as core_sources

SUMMARY = {"평균", "표준편차", "시료수", "최대값", "최소값"}

# 기존 G4 머리글 2행(커밋본 4_검사_B7_M-25FR.xlsx 그대로). 줄바꿈은 정규화 뒤 같아지므로 공백으로 둔다.
LEGACY_TOP = (["No", "의뢰번호", "자재코드", "고객사", "생산 LotNo.", "대차번호", "CHK_VAL", "배합명", "검사 차수", "중량",
               "소지 비중 (Max)", "성형 조건", "건조 시간", "물성"] + [None] * 3 + ["성분"] + [None] * 8 + ["물성"] + [None] * 7
              + ["성분"] + [None] * 5 + ["점도", "온도(℃)", "혼련물 온도(℃)", "습도(%)", "평가", "검사유형", "의뢰구분",
              "재검사 의뢰횟수", "재검사", "제품구분", "설비명", "성형설비명", "의뢰일시", "채취일자", "접수일자", "검사일자",
              "요청자", "검사자", "검사 소요 일수", "비고"])
LEGACY_SUB = ([None] * 13 + ["기공율", "부피비중", "압축강도", "열간곡강도 (at 1400℃)", "MgO", "F.C", "T.C", "Cr2O3", "Al2O3",
               "SiO2", "CaO", "Fe2O3", "Ig-loss", "부피비중 (Dry×24hrs)", "부피비중 (1500℃×3hrs)", "기공율 (Dry×24hrs)",
               "기공율 (1500℃×3hrs)", "압축강도 (Dry×24hrs)", "압축강도 (1500℃×3hrs)", "곡강도 (1500℃×3hrs)",
               "곡강도 (Dry×24hrs)", "MgO(습식)", "SiO2(습식)", "CaO(습식)", "Al2O3(습식)", "Cr2O3(습식)", "Fe2O3(습식)"]
              + [None] * 20)

# 의뢰 정보(위 행에서 그대로 옮기는 열): 기존 머리글 → All 머리글(정규화 이름)
INFO_COLS = ["No", "의뢰번호", "자재코드", "고객사", "생산 LotNo.", "CHK_VAL", "배합명", "검사 차수", "중량",
             "소지 비중 (Max)", "건조 시간", "온도(℃)", "혼련물 온도(℃)", "습도(%)", "평가", "검사유형", "의뢰구분",
             "재검사 의뢰횟수", "재검사", "제품구분", "성형설비명", "의뢰일시", "채취일자", "접수일자", "검사일자",
             "요청자", "검사자", "검사 소요 일수", "비고"]
# 측정 항목: (기존 블록, 항목) → All 머리글 첫 칸(하한/측정값 칸)
MEASURES = [("물성", "기공율"), ("물성", "부피비중"), ("물성", "압축강도"), ("물성", "열간곡강도 (at 1400℃)"),
            ("성분", "MgO"), ("성분", "F.C"), ("성분", "T.C"), ("성분", "Al2O3"), ("성분", "SiO2"), ("성분", "CaO"),
            ("성분", "Fe2O3"), ("성분", "Ig-loss")]


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


# 검사 All 53열 머리글(정규화 뒤) — 2026-12-07 받은 All 43개 모두 이 꼴 하나. 독립 검증(verify_lot_dataset)이 열 번호로 읽으므로
# 양식이 바뀌면(열 하나라도 늘거나 줄거나 자리가 바뀌면) 멈춘다(조건 ②). 뒤에 붙은 「추가__」 칸은 53열 밖이라 허용.
ALL_HEADS = ['No', '의뢰번호', '자재코드', '고객사', '생산 LotNo.', 'CHK_VAL', '배합명', '검사 차수', '중량', '소지 비중 (Max)',
             '건조 시간', '물성__기공율', '물성', '물성__부피비중', '물성__2', '물성__압축강도', '물성__3', '물성__열간곡강도 (at 1400℃)',
             '물성__4', '성분__MgO', '성분', '성분__F.C', '성분__2', '성분__T.C', '성분__3', '성분__Al2O3', '성분__4', '성분__SiO2',
             '성분__5', '성분__CaO', '성분__6', '성분__Fe2O3', '성분__7', '성분__Ig-loss', '성분__8', '온도(℃)', '혼련물 온도(℃)',
             '습도(%)', '평가', '검사유형', '의뢰구분', '재검사 의뢰횟수', '재검사', '제품구분', '성형설비명', '의뢰일시', '채취일자',
             '접수일자', '검사일자', '요청자', '검사자', '검사 소요 일수', '비고']
# (가) 추가 칸 → 기존 G4 양식 칸(2026-12-07). 품질관리 DB 를 펼친 All(core/qm_g4)에만 있다. 없으면 지금처럼 빈칸.
EXTRA_TO_LEGACY = {"추가__대차번호": "대차번호", "추가__성형 조건": "성형 조건", "추가__재검사": "재검사"}
# 공장 연결 ①②(2026-12-14) 칸 — 기존 G4 양식에 자리가 없어 옮기지 않는다(제품검사 산출물만 읽는다).
LINK_EXTRA = ("추가__성형검사 의뢰번호", "추가__재분석 원 의뢰번호")


def check_all_heads(rows) -> list:
    """All 머리글 2행이 기대한 53열 그대로인지(조건 ②). 반환 = 뒤에 붙은 추가 칸 이름. 다르면 ValueError."""
    heads = core_sources.combine_headers([rows[0], rows[1]])
    if heads[:len(ALL_HEADS)] != ALL_HEADS:
        diff = [(i, a, b) for i, (a, b) in enumerate(zip(heads, ALL_HEADS)) if a != b][:5]
        raise ValueError(f"G4 All 머리글이 기대한 53열과 다르다(앞 5개 차이 {diff} · 열 수 {len(heads)}) — 양식이 바뀌었는지 확인")
    extra = heads[len(ALL_HEADS):]
    bad = [h for h in extra if h not in EXTRA_TO_LEGACY and h not in LINK_EXTRA]
    if bad:
        raise ValueError(f"G4 All 53열 뒤에 모르는 칸 {bad}")
    return extra


def _legacy_index() -> dict:
    heads = core_sources.combine_headers([LEGACY_TOP, LEGACY_SUB])
    return {h: i for i, h in enumerate(heads)}


def _all_index(rows) -> dict:
    heads = core_sources.combine_headers([rows[0], rows[1]])
    idx = {h: i for i, h in enumerate(heads)}
    for blk, item in MEASURES:
        key = f"{blk}__{item}"
        if key not in idx:
            raise ValueError(f"G4 All 머리글에 '{key}' 가 없다 — 양식이 바뀌었는지 확인")
    for name in INFO_COLS:
        if core_sources.norm(name) not in idx:
            raise ValueError(f"G4 All 머리글에 '{name}' 가 없다 — 양식이 바뀌었는지 확인")
    return idx


def pairs(rows):
    """(위 행, 아래 행, 원본 위 행 번호) 시료 쌍과 건수 표. 요약 행은 빼고 센다."""
    out, count = [], Counter()
    i = 2
    while i < len(rows):
        r = rows[i]
        no = "" if r[0] is None else str(r[0]).strip()
        if no.isdigit():
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            nno = "" if nxt is None or nxt[0] is None else str(nxt[0]).strip()
            if nxt is None or nno:
                raise ValueError(f"G4 All {i + 1}행: 시료 아래 측정값 행이 없다 — 2행 짝이 깨졌다")
            kind = core_sources.norm(r[8]) if len(r) > 8 else ""
            if kind in SUMMARY:
                count["요약행"] += 1
            else:
                out.append((r, nxt, i + 1))
                count["시료"] += 1
                if all(_blank(v) for v in nxt):
                    count["측정값_전부빈칸"] += 1
            i += 2
            continue
        count["구분행(빈)" if all(_blank(v) for v in r) else "번호없는행"] += 1
        i += 1
    return out, count


def to_legacy_rows(rows):
    """All 양식 행 → 기존 G4 양식 행(머리글 2행 포함). 반환 (행 목록, 건수 표)."""
    extra = check_all_heads(rows)
    a = _all_index(rows)
    l_idx = _legacy_index()
    width = len(LEGACY_TOP)
    out = [list(LEGACY_TOP), list(LEGACY_SUB)]
    sample_pairs, count = pairs(rows)
    for top, bot, _excel in sample_pairs:
        row = [None] * width
        for name in INFO_COLS:
            row[l_idx[core_sources.norm(name)]] = top[a[core_sources.norm(name)]]
        for blk, item in MEASURES:
            row[l_idx[f"{blk}__{core_sources.norm(item)}"]] = bot[a[f"{blk}__{core_sources.norm(item)}"]]
        for h in extra:
            if h in LINK_EXTRA:
                continue
            row[l_idx[core_sources.norm(EXTRA_TO_LEGACY[h])]] = top[a[h]] if a[h] < len(top) else None
        out.append(row)
    if extra:
        count["추가칸"] = len(extra)
    if count["번호없는행"]:
        raise ValueError(f"G4 All: 번호 없는 값 행 {count['번호없는행']}개 — 양식 확인 필요")
    return out, count


def specs_from_rows(rows):
    """위 행의 규격(하한·상한)을 재질별로 모은다 → {자재코드 앞부분(재질): {항목: Counter((하한, 상한))}}."""
    a = _all_index(rows)
    heads = core_sources.combine_headers([rows[0], rows[1]])
    a_named = {f"{b}__{core_sources.norm(it)}" for b, it in MEASURES}
    out = defaultdict(lambda: defaultdict(Counter))
    sample_pairs, _ = pairs(rows)
    for top, _bot, _excel in sample_pairs:
        code = "" if top[a["자재코드"]] is None else str(top[a["자재코드"]]).strip()
        product = code.rsplit("_", 1)[0] if "_" in code else code
        for blk, item in MEASURES:
            i = a[f"{blk}__{core_sources.norm(item)}"]
            # 항목마다 2칸: 이름 칸 = 하한(아래 행은 측정값), 바로 다음 이름 없는 칸 = 상한
            lo = top[i]
            hi = top[i + 1] if i + 1 < len(heads) and heads[i + 1].split("__")[0] == blk \
                and heads[i + 1] not in a_named else None
            lo = None if _blank(lo) else str(lo).strip()
            hi = None if _blank(hi) else str(hi).strip()
            out[product][item][(lo, hi)] += 1
    return out


def sample_key(row) -> tuple:
    """기존 G4 양식 행의 시료 키 = (의뢰번호, 자재코드, 검사 차수). 글자로 비교한다."""
    def t(v):
        if v is None:
            return ""
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v).strip()
    return (t(row[1]), t(row[2]), t(row[8]))


def drop_committed(all_files, committed_files):
    """All 양식에서 바꾼 G4 사본에서, 커밋본 G4 에 이미 있는 시료를 뺀다(사용자 결정 2026-11-25 (가)).

    커밋본 = 2026-08-31 이전까지의 기준 원본(M-25FR · MY-H53). 겹치는 시료는 커밋본 값을 쓰고,
    All 에서는 커밋본에 없는 시료만 더한다 — 7월 말 의뢰분처럼 All 에 없는 시료를 잃지 않는다.
    파일을 제자리에서 다시 쓴다(스냅숏 사본만 — 원본은 건드리지 않는다). 반환 {파일: (전, 뺌, 후)}.
    """
    import openpyxl
    seen = set()
    for fp in committed_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        for r in wb.active.iter_rows(min_row=3, values_only=True):
            if r and r[0] not in (None, "") and str(r[0]).strip().isdigit():
                seen.add(sample_key(r))
        wb.close()
    report = {}
    for fp in all_files:
        wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
        rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
        wb.close()
        keep = rows[:2] + [r for r in rows[2:] if sample_key(r) not in seen]
        report[str(fp)] = (len(rows) - 2, len(rows) - len(keep), len(keep) - 2)
        out = openpyxl.Workbook(write_only=True)
        ws = out.create_sheet("Sheet1")
        for r in keep:
            ws.append(r)
        out.save(fp)
    return report
