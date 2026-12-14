"""품질관리 「제품 검사실적조회」(q110207140) 전 재질 수집 — 읽기 전용 · 이어 받기.

사용자 결정(2026-12-04 · 12-07)
- 2026 → 2025 → 2024 → 2023 **불소성 전 재질**(12-07 정정 — 「전 재질」은 불소성 전 재질. 소성 · 부정형 · CIP 는
  제조공정 데이터와 연계가 확실하지 않아 받지 않는다). 한 달씩 조회, 실패하면 그 달을 주 단위로 다시 조회.
- 조회 = findAll + 제품구분(v_strProdGr) 20(불소성) 한 종. 불소성 행은 find40 · find21 전용 열에 값이 없다
  (12-07 확인 — 2026-01~08 불소성 7,032행 중 예외는 CM-1 선변화율 22건, CM-1 은 config.products 밖).
  find20(불소성 화면)은 101열이라 findAll 보다 열이 적다(R6P4N040 등 빠짐) — findAll 을 쓴다.
- 원본 응답은 그대로 gzip 으로 보관(raw/qm/product_inspect/), 매니페스트에 조건 · 시각 · 행 수 · SHA-256.
- DB(data/quality.db)는 원본에서 만든다. 같은 시료 값이 바뀌면 최신 값 + 변경 기록(qm_inspect_change).
- 값 차이는 멈추지 않고 기록만. 멈추는 것: 주 단위도 실패 · 세션 끊김 · 저장 파일 DRM.

진행 기록 raw/qm/product_inspect/progress.json — 끝난 기간은 건너뛴다(끊겨도 이어 받기).
실행: python -X utf8 -m analysis_pipeline.collect.collect_product_inspect --years 2026 2025 2024 2023
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import gzip
import hashlib
import json
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from analysis_pipeline.collect import ep_guard, qm_client

PROJECT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT / "raw" / "qm" / "product_inspect_unfired"
DB_PATH = PROJECT / "data" / "quality.db"   # 12-07 오전 전 재질 수집분(2026-01~08)은 data/quality_allprod_20261207.db 로 분리
PROGRESS = RAW_DIR / "progress.json"
STATUS = RAW_DIR / "status.log"
SCREEN = "q110207140"
EVENTS = ["findAll"]
PROD_GR = "20"       # 불소성
PAUSE = 3            # 조회 사이 쉬는 초 — 운영 서버를 함께 쓴다
DRM_MARK = b"DRMONE"
FIRST_DAY = dt.date(2023, 1, 1)   # 수집 시작 — 분석 기간(config.period, 2023-08-01~)보다 앞까지 받는다(2026-12-07 사용자 지시)
KEY = ("RQST_NO", "INSPT_SEQ")
# 서버 오류로 하루 조회도 안 되는 날 — 받지 않고 기록만(2026-12-07 사용자 지시: 10-15 제외하고 16~21 이어 받기).
SKIP_DAYS = {"2024-10-15": "서버 ORA-01427(단일 행 하위 질의에 2개 이상 행) — 하루 조회도 실패, 사용자 지시로 제외"}
SKIPPED_FILE = "skipped_days.json"   # 자동으로 건너뛴 날 목록(RAW_DIR 아래) — 보고 · 나중 재시도용


def auto_skip(d: dt.date) -> None:
    """자동으로 건너뛴 날을 파일에 남긴다(같은 날은 한 번)."""
    p = RAW_DIR / SKIPPED_FILE
    cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    cur.setdefault(d.isoformat(), {"reason": "ORA-01427", "at": dt.datetime.now().isoformat(timespec="seconds")})
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def cond(d_from: dt.date, d_to: dt.date) -> dict:
    """녹화본(2026-12-04)의 조건 칸 그대로 — 재질은 빈칸(전체), 제품구분 불소성(20), 날짜 기준 R(의뢰일)."""
    return {"v_strMtrlCd": "", "v_strInsptPtrnCd": "", "v_dFrom": d_from.strftime("%Y%m%d"),
            "v_dTo": d_to.strftime("%Y%m%d"), "v_strProdGr": PROD_GR, "v_strVltnCd": "", "v_strLotNo": "",
            "v_strEqpCd": "", "v_strUnitWgtTp": "", "p_strMixNm": "", "p_strDtTp": "R", "p_strWgtYN": "N",
            "p_strPltNo": ""}


def log(msg: str) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with STATUS.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def months(year: int, today: dt.date):
    for m in range(1, 13):
        a = dt.date(year, m, 1)
        b = dt.date(year, m, calendar.monthrange(year, m)[1])
        if b < FIRST_DAY or a > today:
            continue
        yield max(a, FIRST_DAY), min(b, today)


def weeks(a: dt.date, b: dt.date):
    while a <= b:
        e = min(a + dt.timedelta(days=6), b)
        yield a, e
        a = e + dt.timedelta(days=1)


def check_drm(path: Path) -> None:
    with path.open("rb") as f:
        if DRM_MARK in f.read(16):
            raise RuntimeError(f"저장 파일에 DRM 표식: {path}")


# ── DB ────────────────────────────────────────────────────────────────
def db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS fetch_log(
        fetch_id TEXT PRIMARY KEY, screen TEXT, event TEXT, d_from TEXT, d_to TEXT, fetched_at TEXT,
        n_rows INTEGER, n_cols INTEGER, raw_file TEXT, sha256 TEXT, summary_json TEXT);
    CREATE TABLE IF NOT EXISTS qm_inspect(
        rqst_no TEXT, inspt_seq TEXT, data_json TEXT, first_fetch TEXT, last_fetch TEXT,
        PRIMARY KEY(rqst_no, inspt_seq));
    CREATE TABLE IF NOT EXISTS qm_inspect_change(
        rqst_no TEXT, inspt_seq TEXT, col TEXT, old_value TEXT, new_value TEXT, old_fetch TEXT, new_fetch TEXT);
    CREATE TABLE IF NOT EXISTS qm_columns(col TEXT PRIMARY KEY, first_event TEXT);
    """)
    return con


def merge_rows(con: sqlite3.Connection, fetch_id: str, event: str, rows: list, columns: list) -> dict:
    """한 조회의 행을 DB 에 합친다 — 값은 받은 글자 그대로(빈칸은 '' 와 None 을 가른다). 반환 건수 표."""
    stat = {"new": 0, "same": 0, "changed_rows": 0, "changed_cells": 0}
    for c in columns:
        con.execute("INSERT OR IGNORE INTO qm_columns VALUES(?,?)", (c, event))
    for r in rows:
        k = (r.get("RQST_NO"), r.get("INSPT_SEQ"))
        if not k[0]:
            raise RuntimeError(f"{fetch_id}: 의뢰번호 없는 행")
        old = con.execute("SELECT data_json, last_fetch FROM qm_inspect WHERE rqst_no=? AND inspt_seq=?", k).fetchone()
        if old is None:
            con.execute("INSERT INTO qm_inspect VALUES(?,?,?,?,?)",
                        (*k, json.dumps(r, ensure_ascii=False, sort_keys=True), fetch_id, fetch_id))
            stat["new"] += 1
            continue
        cur = json.loads(old[0])
        diff = [(c, cur.get(c), r.get(c)) for c in r if c in cur and cur.get(c) != r.get(c)]
        added = {c: r[c] for c in r if c not in cur}
        if diff:
            stat["changed_rows"] += 1
            stat["changed_cells"] += len(diff)
            con.executemany("INSERT INTO qm_inspect_change VALUES(?,?,?,?,?,?,?)",
                            [(*k, c, o, n, old[1], fetch_id) for c, o, n in diff])
        else:
            stat["same"] += 1
        cur.update(r)
        con.execute("UPDATE qm_inspect SET data_json=?, last_fetch=? WHERE rqst_no=? AND inspt_seq=?",
                    (json.dumps(cur, ensure_ascii=False, sort_keys=True), fetch_id, *k))
        del added
    return stat


# ── 조회 하나 ─────────────────────────────────────────────────────────
def fetch(q: qm_client.Qm, con, event: str, a: dt.date, b: dt.date) -> dict:
    """조회 하나 → 원본 보관 · 매니페스트 · DB. 반환 {rows, keys, dup, summary_cnt}."""
    fetch_id = f"{event}_g{PROD_GR}_{a:%Y%m%d}_{b:%Y%m%d}"
    got = q.read(f"q110207140-service&{event}=1", cond(a, b), SCREEN)
    res = got["datasets"].get("findResult") or {"columns": [], "rows": []}
    rows, cols = res["rows"], res["columns"]
    keys = [(r.get("RQST_NO"), r.get("INSPT_SEQ")) for r in rows]
    dup = len(keys) - len(set(keys))
    raw_path = RAW_DIR / str(a.year) / f"{fetch_id}.xml.gz"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(raw_path, "wb") as f:
        f.write(got["raw"])
    check_drm(raw_path)
    sha = hashlib.sha256(raw_path.read_bytes()).hexdigest()
    summ = (got["datasets"].get("findMtrlQltCdCnt") or {}).get("rows") or []
    con.execute("INSERT OR REPLACE INTO fetch_log VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (fetch_id, SCREEN, event, a.isoformat(), b.isoformat(), dt.datetime.now().isoformat(timespec="seconds"),
                 len(rows), len(cols), raw_path.relative_to(RAW_DIR).as_posix(), sha,
                 json.dumps(summ, ensure_ascii=False)))
    stat = merge_rows(con, fetch_id, event, rows, cols)
    con.commit()
    return {"rows": len(rows), "keys": set(keys), "dup": dup, "stat": stat}


def fetch_period(q, con, a: dt.date, b: dt.date) -> dict:
    """한 기간을 조회 3종으로. 셋의 열쇠 집합이 다르거나 열쇠가 겹치면 잘림 · 이상으로 본다."""
    out = {}
    for ev in EVENTS:
        out[ev] = fetch(q, con, ev, a, b)
        time.sleep(PAUSE)
    ks = [out[ev]["keys"] for ev in EVENTS]
    ok = all(k == ks[0] for k in ks) and all(out[ev]["dup"] == 0 for ev in EVENTS)
    return {"ok": ok, "rows": out["findAll"]["rows"], "detail": {ev: {"rows": out[ev]["rows"], "dup": out[ev]["dup"],
            **out[ev]["stat"]} for ev in EVENTS}, "keys": ks[0]}


def split_check(q, con, a: dt.date, b: dt.date, whole_keys: set) -> bool:
    """잘림 확인 — 달을 주 단위(findAll)로 다시 받아 열쇠 합이 같으면 통과. 주 단위 결과도 DB 에 합쳐진다."""
    acc = set()
    for wa, wb in weeks(a, b):
        r = fetch(q, con, "findAll", wa, wb)
        time.sleep(PAUSE)
        if r["dup"]:
            raise RuntimeError(f"주 단위 조회 열쇠 겹침: {wa}~{wb}")
        acc |= r["keys"]
    return acc == whole_keys, len(acc), len(whole_keys)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", default=[2026, 2025, 2024, 2023])
    ap.add_argument("--today", default=dt.date.today().isoformat())
    ap.add_argument("--split-all", action="store_true", help="모든 달을 주 단위로도 받아 잘림을 확인")
    args = ap.parse_args()
    today = dt.date.fromisoformat(args.today)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    prog = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {"done": {}}
    q = qm_client.Qm()
    con = db()
    try:
        # 받아 둔 MEQM 쿠키가 있으면 그대로 쓴다 — EP SSO 토큰은 한 번 쓰면 다시 못 쓴다(12-07 확인).
        # 2026-12-11 사용자 결정: 다시 설 때는 사람의 평소 Edge EP 로그인만 빌린다(ep_guard) — 안 서면 멈추고 알린다(종료 3)
        ep_guard.stand(q)
        log(f"로그인 {q.user.get('USER_ID')}")
        for y in args.years:
            log(f"== {y}년 시작")
            for a, b in months(y, today):
                pid = f"{a:%Y%m%d}_{b:%Y%m%d}"
                if pid in prog["done"]:
                    continue
                mode = "month"
                try:
                    r = fetch_period(q, con, a, b)
                    if not r["ok"]:
                        raise RuntimeError(f"조회 3종 열쇠 불일치 · 겹침 {r['detail']}")
                    split = None
                    if args.split_all or a.month in (1, 7) or r["rows"] >= 3000:
                        same, n_w, n_m = split_check(q, con, a, b, r["keys"])
                        split = {"same": same, "weeks": n_w, "month": n_m}
                        if not same:
                            mode = "week"
                            log(f"{pid} 달 조회 {n_m} ≠ 주 합 {n_w} — 주 단위 결과 사용")
                except qm_client.SessionExpired:
                    raise
                except Exception as exc:  # noqa: BLE001 — 달 조회 실패 → 주 단위
                    log(f"{pid} 달 조회 실패({exc}) — 주 단위로 다시")
                    mode = "week"
                    acc = set()
                    days_used = []
                    skipped = []
                    for wa, wb in weeks(a, b):
                        try:
                            rw = fetch_period(q, con, wa, wb)
                        except qm_client.SessionExpired:
                            raise
                        except Exception as wexc:  # noqa: BLE001 — 주 실패 → 그 주를 하루씩(12-07 사용자 지시 1)
                            log(f"{wa:%Y%m%d}_{wb:%Y%m%d} 주 조회 실패({str(wexc)[:120]}) — 하루 단위로 다시")
                            d = wa
                            while d <= wb:
                                if d.isoformat() in SKIP_DAYS:
                                    log(f"{d:%Y%m%d} day 건너뜀 — {SKIP_DAYS[d.isoformat()]}")
                                    skipped.append(d.isoformat())
                                    d += dt.timedelta(days=1)
                                    continue
                                try:
                                    rd = fetch_period(q, con, d, d)
                                except qm_client.SessionExpired:
                                    raise
                                except Exception as dexc:  # noqa: BLE001 — 하루도 실패
                                    # 서버 ORA-01427(중복 기록)만 건너뛰고 기록(12-07 사용자 지시 「오류 나는 날은 자동으로 건너뛰고
                                    # 기록하며 이어 받기」). 그 밖의 오류는 멈추고 보고.
                                    if "ORA-01427" not in str(dexc):
                                        raise RuntimeError(f"하루 단위도 실패: {d} ({str(dexc)[:300]})") from dexc
                                    log(f"{d:%Y%m%d} day 건너뜀(자동) — 서버 ORA-01427")
                                    skipped.append(d.isoformat())
                                    auto_skip(d)
                                    d += dt.timedelta(days=1)
                                    continue
                                if not rd["ok"]:
                                    raise RuntimeError(f"하루 단위 이상: {d} {rd['detail']}")
                                acc |= rd["keys"]
                                days_used.append(d.isoformat())
                                log(f"{d:%Y%m%d} day 행 {rd['rows']}")
                                d += dt.timedelta(days=1)
                            continue
                        if not rw["ok"]:
                            raise RuntimeError(f"주 단위도 이상: {wa}~{wb} {rw['detail']}")
                        acc |= rw["keys"]
                    if days_used or skipped:
                        mode = "week+day"
                    r = {"rows": len(acc), "detail": {"days": days_used, "skipped": skipped} if (days_used or skipped) else "week", "keys": acc}
                    split = None
                prog["done"][pid] = {"mode": mode, "rows": r["rows"], "split": split,
                                     "detail": r["detail"] if mode != "week" else "week",
                                     "at": dt.datetime.now().isoformat(timespec="seconds")}
                PROGRESS.write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
                log(f"{pid} {mode} 행 {r['rows']}" + (f" · 주 대조 {split}" if split else ""))
            n = sum(v["rows"] for k, v in prog["done"].items() if k.startswith(str(y)))
            log(f"== {y}년 끝 — 행 {n}")
        log("ALL DONE")
        return 0
    except (qm_client.SessionExpired, ep_guard.EpNotStanding) as exc:
        log(f"STOP 세션 끊김: {exc}")
        return 3
    except Exception as exc:  # noqa: BLE001
        log(f"STOP 오류: {exc}\n{traceback.format_exc()}")
        return 1
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
