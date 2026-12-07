"""서버 ORA-01427 로 하루 조회도 안 된 날을 재질별로 나눠 받는다(2026-12-07 사용자 지시 3) — 읽기 전용.

재질 목록 = DB 에 있는 불소성 재질(자재코드 앞부분). 재질마다 `<재질>*` 로 그날 하루를 조회한다.
받은 것은 DB · 원본 보관에 합치고, 오류 나는 재질은 skipped_by_material/<날>.json 에 남긴다.
주의: `<재질>*` 은 앞이 같은 다른 재질도 걸린다(M-25F* 에 M-25FR) — 열쇠로 합치므로 겹쳐도 한 번만 든다.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import sys
import time

from analysis_pipeline.collect import collect_product_inspect as C
from analysis_pipeline.collect import qm_client


def main(days: list[str]) -> int:
    con = C.db()
    mats = sorted({str(json.loads(d).get("MTRL_CD")).split("_")[0] for (d,) in con.execute("SELECT data_json FROM qm_inspect")})
    q = qm_client.Qm()
    if not q.alive():
        q.login()
    out_dir = C.RAW_DIR / "skipped_by_material"
    out_dir.mkdir(exist_ok=True)
    for day in days:
        d = dt.date.fromisoformat(day)
        res = {"day": day, "materials": len(mats), "ok": {}, "error": {}}
        for m in mats:
            cd = C.cond(d, d)
            cd["v_strMtrlCd"] = m + "*"
            try:
                got = q.read("q110207140-service&findAll=1", cd, C.SCREEN)
            except qm_client.SessionExpired:
                raise
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                res["error"][m] = "ORA-01427" if "ORA-01427" in msg else msg[:300]
                C.log(f"{day} 재질 {m} 실패 — {res['error'][m]}")
                time.sleep(C.PAUSE)
                continue
            rows = (got["datasets"].get("findResult") or {}).get("rows", [])
            if rows:
                fid = f"findAll_g{C.PROD_GR}_{d:%Y%m%d}_{d:%Y%m%d}_m{m}"
                p = C.RAW_DIR / str(d.year) / f"{fid}.xml.gz"
                import gzip, hashlib
                with gzip.open(p, "wb") as f:
                    f.write(got["raw"])
                C.check_drm(p)
                con.execute("INSERT OR REPLACE INTO fetch_log VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (fid, C.SCREEN, "findAll", d.isoformat(), d.isoformat(), dt.datetime.now().isoformat(timespec="seconds"),
                             len(rows), len(got["datasets"]["findResult"]["columns"]), p.relative_to(C.RAW_DIR).as_posix(),
                             hashlib.sha256(p.read_bytes()).hexdigest(), json.dumps({"material": m + "*"}, ensure_ascii=False)))
                C.merge_rows(con, fid, "findAll", rows, got["datasets"]["findResult"]["columns"])
                con.commit()
            res["ok"][m] = len(rows)
            time.sleep(C.PAUSE)
        got_n = sum(1 for (dj,) in con.execute("SELECT data_json FROM qm_inspect") if str(json.loads(dj).get("RQST_DT", "")).startswith(day))
        res["db_rows_that_day"] = got_n
        (out_dir / f"{day}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        C.log(f"{day} 재질별 — 성공 {len(res['ok'])} · 실패 {sorted(res['error'])} · 그날 DB 행 {got_n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["2024-10-15", "2023-01-02"]))
