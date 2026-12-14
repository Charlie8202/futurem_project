"""품질관리 DB(data/quality.db, 불소성 제품검사) → 검사 All 양식(2행 = 1시료, 53열) — S3 (2026-12-07 사용자 승인).

왜 All 양식인가: 파이프라인의 All 읽기(core/g4_all · product_inspection_pipeline.read_all_samples · verify_lot_dataset)가
위 행의 MES 규격(하한 · 상한)을 직접 읽는다. 같은 양식으로 펼치면 그 코드를 하나도 고치지 않는다.

- 열 대응은 2026-12-07 에 2026년 9,310 시료로 대조해 정했다(측정값 · 규격 · 의뢰 정보 차이 0).
  위 행 = 의뢰 정보 + 규격 하한(항목 첫 칸) · 상한(다음 칸). 아래 행 = 측정값(항목 첫 칸).
- 값은 서버 글자 그대로 옮긴다. 숫자 변환 · 결측 대체 · 줄바꿈 바꾸기를 하지 않는다.
  예외: 검사 차수(INSPT_SEQ)는 서버가 `1.0` 으로 주는데 엑셀은 `1` 이다 — 시료 키(의뢰번호 + 차수)가 글자로 비교되므로
  정수로 떨어지는 값만 `1` 꼴로 적는다(값은 같다). 그 밖 숫자 칸은 그대로(읽는 쪽이 float 로 읽음).
- 시료 순서 = 의뢰번호 · 차수(지금 All 엑셀과 같음 — 연속추정이 파일 안 행 순서를 쓴다).
- 범위(사용자 결정 12-07 (가-1)): 지금 원본이 덮던 범위만 — M-25FR · MY-H53 은 의뢰일 2023-07-07~, 그 밖 재질은 2026-01-01~.
  나머지는 DB 에만 두고 건수만 낸다. config.products 밖 재질도 그대로 넣는다(지금 All 과 같다 — 걸러내기는 뒤 단계 몫).
- 겹친 시료는 DB(서버) 값 기준(사용자 결정) — 커밋 G4 는 reference 로만 두고 읽지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

ALL_TOP = ["No", "의뢰번호", "자재코드", "고객사", "생산 LotNo.", "CHK_VAL", "배합명", "검사\n차수", "중량", "소지\n비중\n(Max)",
           "건조\n시간", "물성"] + [None] * 7 + ["성분"] + [None] * 15 + [
           "온도(℃)", "혼련물\n온도(℃)", "습도(%)", "평가", "검사유형", "의뢰구분", "재검사\n의뢰횟수", "재검사", "제품구분",
           "성형설비명", "의뢰일시", "채취일자", "접수일자", "검사일자", "요청자", "검사자", "검사\n소요\n일수", "비고"]
ALL_TOP_EXTRA = ["추가__대차번호", "추가__성형 조건", "추가__재검사", "추가__성형검사 의뢰번호", "추가__재분석 원 의뢰번호"]
ALL_SUB = [None] * 11 + ["기공율", None, "부피비중", None, "압축강도", None, "열간곡강도\n(at 1400℃)", None,
                         "MgO", None, "F.C", None, "T.C", None, "Al2O3", None, "SiO2", None, "CaO", None, "Fe2O3", None,
                         "Ig-loss", None] + [None] * 18
# 측정 항목 첫 칸(위 행 = 하한 · 다음 칸 = 상한 · 아래 행 = 측정값) → 서버 항목 코드
ITEM_COL = {11: "R6P3N060", 13: "R6P3N090", 15: "R6P3N200", 17: "R6P3N260", 19: "R6P4N080", 21: "R6P4N050",
            23: "R6P4N100", 25: "R6P4N010", 27: "R6P4N090", 29: "R6P4N030", 31: "R6P4N060", 33: "R6P4N070"}
# 위 행 의뢰 정보 열 → 서버 열(대조로 확인). 5 CHK_VAL · 8 중량 · 42 재검사는 지금 All 에서도 늘 빈칸 → 빈칸.
INFO_COL = {1: "RQST_NO", 2: "MTRL_CD", 3: "PRTNR", 4: "WKLY_PLAN_LOT_NO", 6: "MIX_NM", 7: "INSPT_SEQ",
            9: "R4P7N030_VAL", 10: "FCE_IN_STY_HOUR", 35: "R4P7N040_VAL", 36: "R4P7N045_VAL", 37: "R4P7N050_VAL",
            38: "VLTN_CD", 39: "INSPT_PTRN_CD", 40: "AUTO_FG", 41: "REREQ_CNT", 43: "PROD_GR_NM", 44: "R4P7_EQP_NM",
            45: "RQST_DT", 46: "SMPLNG_DT", 47: "RCPT_DT", 48: "INSPT_DT", 49: "RQST_PRSN", 50: "INSPT_PRSN",
            51: "DAY_CNT", 52: "RMRK"}
# (가) 추가 칸(2026-12-07 사용자 승인) — All 양식 53열 뒤에 붙인다. 기존 All 엑셀에는 없다(빈칸 = 지금과 같음).
# core/g4_all 이 이 이름의 칸이 있으면 G4 양식의 같은 칸(대차번호 · 성형 조건 · 재검사)으로 옮긴다.
EXTRA_COL = {"대차번호": "PLT_NO", "성형 조건": "PRSR_PRE", "재검사": "REREQ_NM",
             # 공장 연결 ①②(2026-12-14 사용자 승인 · LOG 86) — 제품검사 산출물이 공장 「미상」 시료의 공장을 찾는 데만 쓴다.
             # G4 양식에는 옮기지 않는다(core/g4_all.LINK_EXTRA).
             "성형검사 의뢰번호": "R4P7_RQST_NO", "재분석 원 의뢰번호": "REREQ_SRC_RQST_NO"}
BASE_WIDTH = 53
WIDTH = BASE_WIDTH + len(EXTRA_COL)
LONG_PRODUCTS = ("M-25FR", "MY-H53")   # 커밋 G4 가 있던 재질 — 2023-07-07~
LONG_FROM = "2023-01-01"     # B4(2026-12-11 사용자 결정 (가)): 수집 사본 전체 — 재질 구분 없이 2023-01-01 부터
OTHER_FROM = "2023-01-01"
OUT_NAME = "4_검사_QMDB_All_불소성.xlsx"   # config.sources.group4 에 이 이름 하나 — 「_All_」 이 들어가 All 읽기 길을 탄다


def _seq(v):
    if v is None:
        return None
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f.is_integer() else v


def in_scope(r: dict) -> str | None:
    """(가-1) 범위 안이면 None, 밖이면 까닭."""
    mat = str(r.get("MTRL_CD") or "").split("_")[0]
    day = str(r.get("RQST_DT") or "")[:10]
    start = LONG_FROM if mat in LONG_PRODUCTS else OTHER_FROM
    if not day:
        return "의뢰일 없음"
    if day < start:
        return f"범위 밖({'M-25FR·MY-H53 ' + LONG_FROM if mat in LONG_PRODUCTS else '그 밖 재질 ' + OTHER_FROM} 전)"
    return None


class QmSchemaError(RuntimeError):
    """DB 에 기대한 서버 열이 없다 — 서버 칸 이름이 바뀌었을 수 있다(조건 ①, 12-07)."""


def required_columns() -> set:
    return (set(INFO_COL.values()) | set(EXTRA_COL.values())
            | {f"{c}_{s}" for c in ITEM_COL.values() for s in ("VAL", "LOW", "UPR")})


def build_rows(db_path: Path):
    """DB → All 양식 행(머리글 2행 포함), 건수 표. 서버 열이 하나라도 DB 에 없으면 멈춘다(조건 ①)."""
    con = sqlite3.connect(db_path)
    have = {c for (c,) in con.execute("SELECT col FROM qm_columns")}
    recs = [json.loads(d) for (d,) in con.execute("SELECT data_json FROM qm_inspect")]
    con.close()
    missing = sorted(required_columns() - have)
    if missing:
        raise QmSchemaError(f"품질관리 DB 에 기대한 서버 열이 없다: {missing} — 서버 칸 이름이 바뀌었는지 확인")
    count = {"DB 시료": len(recs), "넣음": 0}
    keep = []
    for r in recs:
        why = in_scope(r)
        if why:
            count[why] = count.get(why, 0) + 1
            continue
        keep.append(r)
    keep.sort(key=lambda r: (str(r.get("RQST_NO")), float(r.get("INSPT_SEQ") or 0)))
    rows = [list(ALL_TOP) + ALL_TOP_EXTRA, list(ALL_SUB) + [None] * len(EXTRA_COL)]
    for no, r in enumerate(keep, start=1):
        top = [None] * WIDTH
        bot = [None] * WIDTH
        top[0] = str(no)
        for i, c in INFO_COL.items():
            top[i] = _seq(r.get(c)) if c == "INSPT_SEQ" else r.get(c)
        for i, code in ITEM_COL.items():
            top[i] = r.get(f"{code}_LOW")
            top[i + 1] = r.get(f"{code}_UPR")
            bot[i] = r.get(f"{code}_VAL")
        for j, c in enumerate(EXTRA_COL.values()):
            top[BASE_WIDTH + j] = r.get(c)
        rows.append(top)
        rows.append(bot)
    count["넣음"] = len(keep)
    return rows, count


def raw_digest(raw_dir: Path, db_path: Path) -> dict:
    """원본 응답(xml.gz) 묶음 해시 + DB 의 조회 기록 대조(조건 ③). 이미 받은 원본이 바뀌거나 없으면 멈춘다.

    매일 수집으로 원본이 늘어나는 것은 정상 — 기록만 한다. DB 조회 기록(fetch_log.sha256)과 파일 해시가 다르면 = 손상 · 덮어씀."""
    con = sqlite3.connect(db_path)
    logged = {raw: sha for raw, sha in con.execute("SELECT raw_file, sha256 FROM fetch_log")}
    con.close()
    bad, h = [], hashlib.sha256()
    for raw, sha in sorted(logged.items()):
        p = raw_dir / raw
        if not p.exists():
            bad.append(f"없음 {raw}")
            continue
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != sha:
            bad.append(f"바뀜 {raw}")
        h.update(f"{raw}:{got}\n".encode())
    if bad:
        raise RuntimeError(f"품질관리 원본 응답이 조회 기록과 다르다 {len(bad)}건: {bad[:5]}")
    return {"원본_응답_수": len(logged), "원본_묶음_sha256": h.hexdigest()}


def write_extract(db_path: Path, extract_dir: Path) -> dict:
    """All 양식을 추출본 JSON(drm_extract 와 같은 꼴)으로 쓴다 — 스냅숏 · All 읽기가 그대로 읽는다. 반환 건수 · 해시."""
    rows, count = build_rows(db_path)
    data = {"file": OUT_NAME, "kind": "xlsx", "first_row": 1, "first_col": 1,
            "rows": [{"value": r, "Count": WIDTH} for r in rows], "source": "data/quality.db (QM 직접 조회)"}
    extract_dir.mkdir(parents=True, exist_ok=True)
    p = extract_dir / (OUT_NAME + ".json")
    text = json.dumps(data, ensure_ascii=False)
    p.write_text(text, encoding="utf-8")
    count["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    count["file"] = str(p)
    return count
