"""품질관리(QM) 화면 수집 — 화면마다 설정 하나로 같은 규칙을 쓴다. 읽기 전용 · 이어 받기.

제품검사(collect_product_inspect.py)와 같은 규칙(2026-12-04 · 07 사용자 결정):
- 2023-01-01 ~ 오늘, 해마다 차례로. 한 달 → 실패하면 주 → 주도 실패하면 하루 → 하루도 서버 ORA-01427 이면 그날 건너뛰고 기록.
  그 밖 오류 · 세션 끊김 · 저장 파일 DRM 은 멈춤.
- 1월 · 7월(또는 행이 많은 달)은 주 단위로도 받아 잘림 확인(열쇠 합이 같아야 함).
- 원본 응답은 그대로 gzip(raw/qm/<화면>/<연도>/*.xml.gz). 화면마다 **따로 DB 파일**(data/qm_<화면>.db) — 파이프라인이
  읽는 data/quality.db 와 쓰기가 겹치지 않는다.
- 같은 열쇠의 값이 바뀌면 최신 값 + 변경 기록. 값 차이는 멈추지 않고 기록만.

조건 칸은 사용자가 화면에서 조회한 녹화본(2026-12-07 15:2x)을 그대로 따른다.
실행: python -X utf8 -m analysis_pipeline.collect.collect_qm_screen molding_inspect --years 2026 2025 2024 2023
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from analysis_pipeline.collect import collect_product_inspect as base
from analysis_pipeline.collect import qm_client

PROJECT = base.PROJECT
PAUSE = base.PAUSE


def _molding_cond(a: dt.date, b: dt.date, extra: dict) -> dict:
    """성형 검사실적조회(q110206120) — 녹화본: 재질 · 공장 · 설비 빈칸, 제품구분(v_strProdTp) 20 = 불소성."""
    return {"v_dFrom": a.strftime("%Y%m%d"), "v_dTo": b.strftime("%Y%m%d"), "v_strInsptPtrnCd": "", "v_strMtrlCd": "",
            "v_strMkgFacCd": "", "v_strEqpAsmblyCd": "", "v_strMixCd": "", "v_strProdTp": "20", "v_strLotNo": "",
            "v_strVltnCd": ""}


def _psd_cond(a: dt.date, b: dt.date, extra: dict) -> dict:
    """혼련 관리절목 검사실적조회(q110204130) — 녹화본 두 번째 조회: 공장 빈칸, 제품구분(v_strProdGr) 20 = 불소성(12-07 사용자 결정 1)."""
    return {"v_strMtrlCd": "", "v_strInsptPtrnCd": "", "v_dFrom": a.strftime("%Y%m%d"), "v_dTo": b.strftime("%Y%m%d"),
            "v_strMkgFacCd": "", "v_strEqpAsmblyCd": "", "v_strProdGr": "20", "v_strLotNo": "", "v_strMixCd": ""}


SCREENS = {
    "molding_inspect": {"screen": "q110206120", "service": "q110206120-service&find=1", "cond": _molding_cond,
                        "dataset": "findResult", "key": ("RQST_NO", "INSPT_SEQ"), "date_col": "RQST_DT",
                        "title": "성형 검사실적조회(소지비중) · 불소성"},
    "knead_psd": {"screen": "q110204130", "service": "q110204130-service&find=1", "cond": _psd_cond,
                  "dataset": "findResult", "key": ("RQST_NO", "INSPT_SEQ"), "date_col": "INSPT_DT",
                  "title": "혼련 관리절목 검사실적조회(입도) · 불소성"},
}


class Run:
    """화면 하나의 수집 — 경로 · DB · 기록."""

    def __init__(self, name: str):
        self.name, self.spec = name, SCREENS[name]
        self.raw = PROJECT / "raw" / "qm" / name
        self.raw.mkdir(parents=True, exist_ok=True)
        self.db_path = PROJECT / "data" / f"qm_{name}.db"
        self.progress = self.raw / "progress.json"
        self.status = self.raw / "status.log"
        self.skipped = self.raw / "skipped_days.json"
        self.con = self._db()

    def log(self, msg: str) -> None:
        line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        print(line, flush=True)
        with self.status.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _db(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db_path)
        con.executescript("""
        CREATE TABLE IF NOT EXISTS fetch_log(
            fetch_id TEXT PRIMARY KEY, screen TEXT, service TEXT, d_from TEXT, d_to TEXT, fetched_at TEXT,
            n_rows INTEGER, n_cols INTEGER, raw_file TEXT, sha256 TEXT, params_json TEXT);
        CREATE TABLE IF NOT EXISTS rows(
            row_key TEXT PRIMARY KEY, data_json TEXT, first_fetch TEXT, last_fetch TEXT);
        CREATE TABLE IF NOT EXISTS row_change(
            row_key TEXT, col TEXT, old_value TEXT, new_value TEXT, old_fetch TEXT, new_fetch TEXT);
        CREATE TABLE IF NOT EXISTS columns(col TEXT PRIMARY KEY);
        """)
        return con

    def key_of(self, r: dict) -> str:
        return "|".join(str(r.get(k) or "") for k in self.spec["key"])

    def merge(self, fetch_id: str, rows: list, cols: list) -> None:
        for c in cols:
            self.con.execute("INSERT OR IGNORE INTO columns VALUES(?)", (c,))
        for r in rows:
            k = self.key_of(r)
            if not r.get(self.spec["key"][0]):
                raise RuntimeError(f"{fetch_id}: 열쇠 없는 행")
            old = self.con.execute("SELECT data_json, last_fetch FROM rows WHERE row_key=?", (k,)).fetchone()
            if old is None:
                self.con.execute("INSERT INTO rows VALUES(?,?,?,?)",
                                 (k, json.dumps(r, ensure_ascii=False, sort_keys=True), fetch_id, fetch_id))
                continue
            cur = json.loads(old[0])
            diff = [(c, cur.get(c), r.get(c)) for c in r if c in cur and cur.get(c) != r.get(c)]
            if diff:
                self.con.executemany("INSERT INTO row_change VALUES(?,?,?,?,?,?)",
                                     [(k, c, o, n, old[1], fetch_id) for c, o, n in diff])
            cur.update(r)
            self.con.execute("UPDATE rows SET data_json=?, last_fetch=? WHERE row_key=?",
                             (json.dumps(cur, ensure_ascii=False, sort_keys=True), fetch_id, k))

    def fetch(self, q: qm_client.Qm, a: dt.date, b: dt.date) -> dict:
        """조회 하나 → 원본 보관 · 조회 기록 · DB. 반환 {rows, keys, dup}."""
        sp = self.spec
        fetch_id = f"{self.name}_{a:%Y%m%d}_{b:%Y%m%d}"
        params = sp["cond"](a, b, {})
        got = q.read(sp["service"], params, sp["screen"])
        res = got["datasets"].get(sp["dataset"]) or {"columns": [], "rows": []}
        rows, cols = res["rows"], res["columns"]
        keys = [self.key_of(r) for r in rows]
        p = self.raw / str(a.year) / f"{fetch_id}.xml.gz"
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p, "wb") as f:
            f.write(got["raw"])
        base.check_drm(p)
        self.con.execute("INSERT OR REPLACE INTO fetch_log VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (fetch_id, sp["screen"], sp["service"], a.isoformat(), b.isoformat(),
                          dt.datetime.now().isoformat(timespec="seconds"), len(rows), len(cols),
                          p.relative_to(self.raw).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest(),
                          json.dumps(params, ensure_ascii=False)))
        self.merge(fetch_id, rows, cols)
        self.con.commit()
        time.sleep(PAUSE)
        return {"rows": len(rows), "keys": set(keys), "dup": len(keys) - len(set(keys))}

    def auto_skip(self, d: dt.date) -> None:
        cur = json.loads(self.skipped.read_text(encoding="utf-8")) if self.skipped.exists() else {}
        cur.setdefault(d.isoformat(), {"reason": "ORA-01427", "at": dt.datetime.now().isoformat(timespec="seconds")})
        self.skipped.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")

    def by_days(self, q, a: dt.date, b: dt.date, acc: set, skipped: list) -> None:
        d = a
        while d <= b:
            try:
                r = self.fetch(q, d, d)
            except qm_client.SessionExpired:
                raise
            except Exception as exc:  # noqa: BLE001
                if "ORA-01427" not in str(exc):
                    raise RuntimeError(f"하루 단위도 실패: {d} ({str(exc)[:300]})") from exc
                self.log(f"{d:%Y%m%d} day 건너뜀(자동) — 서버 ORA-01427")
                skipped.append(d.isoformat())
                self.auto_skip(d)
                d += dt.timedelta(days=1)
                continue
            if r["dup"]:
                raise RuntimeError(f"하루 단위 열쇠 겹침: {d}")
            acc |= r["keys"]
            self.log(f"{d:%Y%m%d} day 행 {r['rows']}")
            d += dt.timedelta(days=1)

    def by_weeks(self, q, a: dt.date, b: dt.date) -> tuple[set, list]:
        acc, skipped = set(), []
        for wa, wb in base.weeks(a, b):
            try:
                r = self.fetch(q, wa, wb)
            except qm_client.SessionExpired:
                raise
            except Exception as exc:  # noqa: BLE001 — 주 실패 → 하루씩
                self.log(f"{wa:%Y%m%d}_{wb:%Y%m%d} 주 조회 실패({str(exc)[:120]}) — 하루 단위로 다시")
                self.by_days(q, wa, wb, acc, skipped)
                continue
            if r["dup"]:
                raise RuntimeError(f"주 단위 열쇠 겹침: {wa}~{wb}")
            acc |= r["keys"]
        return acc, skipped

    def main(self, years: list[int], today: dt.date) -> int:
        prog = json.loads(self.progress.read_text(encoding="utf-8")) if self.progress.exists() else {"done": {}}
        q = qm_client.Qm()
        try:
            if not q.alive():
                q.login()
            self.log(f"== {self.spec['title']} · 로그인 {q.user.get('USER_ID')}")
            for y in years:
                self.log(f"== {y}년 시작")
                for a, b in base.months(y, today):
                    pid = f"{a:%Y%m%d}_{b:%Y%m%d}"
                    if pid in prog["done"]:
                        continue
                    mode, split, skipped = "month", None, []
                    try:
                        r = self.fetch(q, a, b)
                        if r["dup"]:
                            raise RuntimeError(f"달 조회 열쇠 겹침 {r['dup']}")
                        keys, n = r["keys"], r["rows"]
                        if a.month in (1, 7) or n >= 3000:
                            wk, _sk = self.by_weeks(q, a, b)
                            split = {"same": wk == keys, "weeks": len(wk), "month": len(keys)}
                            if wk != keys:
                                mode, keys, n = "week", wk | keys, len(wk | keys)
                                self.log(f"{pid} 달 {len(r['keys'])} ≠ 주 합 {len(wk)} — 둘의 합집합 사용")
                    except qm_client.SessionExpired:
                        raise
                    except Exception as exc:  # noqa: BLE001 — 달 실패 → 주
                        self.log(f"{pid} 달 조회 실패({str(exc)[:200]}) — 주 단위로 다시")
                        keys, skipped = self.by_weeks(q, a, b)
                        mode, n = ("week+day" if skipped else "week"), len(keys)
                    prog["done"][pid] = {"mode": mode, "rows": n, "split": split, "skipped": skipped,
                                         "at": dt.datetime.now().isoformat(timespec="seconds")}
                    self.progress.write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
                    self.log(f"{pid} {mode} 행 {n}" + (f" · 주 대조 {split}" if split else ""))
                total = sum(v["rows"] for k, v in prog["done"].items() if k.startswith(str(y)))
                self.log(f"== {y}년 끝 — 행 {total}")
            self.log("ALL DONE")
            return 0
        except qm_client.SessionExpired as exc:
            self.log(f"STOP 세션 끊김: {exc}")
            return 3
        except Exception as exc:  # noqa: BLE001
            self.log(f"STOP 오류: {exc}\n{traceback.format_exc()}")
            return 1
        finally:
            self.con.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("screen", choices=sorted(SCREENS))
    ap.add_argument("--years", type=int, nargs="+", default=[2026, 2025, 2024, 2023])
    ap.add_argument("--today", default=dt.date.today().isoformat())
    args = ap.parse_args()
    return Run(args.screen).main(args.years, dt.date.fromisoformat(args.today))


if __name__ == "__main__":
    sys.exit(main())
