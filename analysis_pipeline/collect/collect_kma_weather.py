"""기상청 API허브 지상관측 시간자료(kma_sfctm3) 수집 — C2 (2026-12-10 사용자 승인). 읽기(조회)만.

- 지점 = config.weather_station(138 포항). 보내는 것은 지점 · 기간 · 인증키뿐이다(회사 데이터 없음).
- 인증키는 저장소 밖 %USERPROFILE%\\.futurem\\kma_api_key.json 의 KMA_API_KEY. 키는 로그 · 파일 · 예외 글에 남기지 않는다
  (응답에 키가 들어 있으면 저장하지 않고 멈춘다).
- 한 달 = 한 번 조회(744시간 · 약 0.2MB · 0.4초). 원본 응답은 바이트 그대로 gzip → raw/kma/sfctm3_<지점>/<연도>/kma_sfctm3_<지점>_<YYYYMM>.txt.gz,
  조회 기록 = data/kma_weather.db fetch_log(원본 파일 SHA-256) — 품질관리 수집과 같은 규칙(run_pipeline db-source-check 가 대조).
- 값 표 rows = 시각(TM) 하나 = 한 줄, 응답의 칸 이름 → 글자 그대로(-9 · -9.0 결측 표시도 그대로). 같은 시각의 값이 바뀌면 최신 값 + row_change 기록.
- 이미 받은 달은 건너뛴다(--refetch 면 다시). 이번 달은 늘 다시 받는다(아직 끝나지 않은 달).
실행: python -X utf8 -m analysis_pipeline.collect.collect_kma_weather --from 2023-01 [--to 2026-12] [--refetch]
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
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
KEY_FILE = Path.home() / ".futurem" / "kma_api_key.json"
URL = "https://apihub.kma.go.kr/api/typ01/url/kma_sfctm3.php"
DB_PATH = PROJECT / "data" / "kma_weather.db"
PAUSE = 1.0
DRM_MARK = b"DRMONE"


def api_key() -> str:
    d = json.loads(KEY_FILE.read_bytes().decode("utf-8-sig"))
    k = str(d.get("KMA_API_KEY") or "").strip()
    if not k:
        raise SystemExit(f"중단: 인증키 파일에 KMA_API_KEY 가 없다 — {KEY_FILE}")
    return k


def db(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS fetch_log(
        fetch_id TEXT PRIMARY KEY, service TEXT, stn TEXT, d_from TEXT, d_to TEXT, fetched_at TEXT,
        n_rows INTEGER, raw_file TEXT, sha256 TEXT);
    CREATE TABLE IF NOT EXISTS rows(row_key TEXT PRIMARY KEY, data_json TEXT, first_fetch TEXT, last_fetch TEXT);
    CREATE TABLE IF NOT EXISTS row_change(row_key TEXT, col TEXT, old_value TEXT, new_value TEXT, old_fetch TEXT, new_fetch TEXT);
    CREATE TABLE IF NOT EXISTS columns(col TEXT PRIMARY KEY);
    """)
    return con


def parse(text: str) -> tuple[list[str], list[dict]]:
    """응답 글 → (칸 이름, 줄 dict). 칸 이름 = 「# YYMMDDHHMI STN ...」 줄. 같은 이름 칸(GST · RN · SD · CA · CT · TE …)은 둘째부터 _2 · _3."""
    head = None
    rows = []
    for line in text.splitlines():
        if line.startswith("# YYMMDDHHMI"):
            raw = line[2:].split()
            seen, head = {}, []
            for h in raw:
                seen[h] = seen.get(h, 0) + 1
                head.append(h if seen[h] == 1 else f"{h}_{seen[h]}")
        elif line and not line.startswith("#"):
            v = line.split()
            if head is None or len(v) != len(head):
                raise RuntimeError(f"응답 줄의 칸 수 {len(v)} ≠ 머리 칸 {0 if head is None else len(head)}")
            rows.append(dict(zip(head, v)))
    if head is None:
        raise RuntimeError("응답에 칸 이름 줄(# YYMMDDHHMI …)이 없다")
    return head, rows


def fetch_month(con, key: str, stn: str, y: int, m: int, raw_root: Path, until: dt.datetime | None = None) -> dict:
    a = dt.datetime(y, m, 1)
    b = (dt.datetime(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(hours=1))
    now = dt.datetime.now().replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=1)
    b = min(b, now, until) if until else min(b, now)
    q = urllib.parse.urlencode({"tm1": a.strftime("%Y%m%d%H00"), "tm2": b.strftime("%Y%m%d%H00"), "stn": stn,
                                "help": "0", "authKey": key})
    try:
        body = urllib.request.urlopen(urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "weather-client"}),
                                      timeout=120).read()
    except Exception as e:  # noqa: BLE001 — 키가 든 URL 을 예외 글에 남기지 않는다
        raise RuntimeError(f"{y}-{m:02d} 조회 실패: {type(e).__name__} {str(e).replace(key, '***')[:200]}") from None
    if key.encode() in body:
        raise RuntimeError(f"{y}-{m:02d}: 응답에 인증키 글자가 들어 있다 — 저장하지 않고 멈춤")
    text = body.decode("euc-kr", "replace")
    head, rows = parse(text)
    bad = [r for r in rows if r.get("STN") != stn]
    if bad:
        raise RuntimeError(f"{y}-{m:02d}: 다른 지점 줄 {len(bad)}개")
    fetch_id = f"kma_sfctm3_{stn}_{y}{m:02d}"
    p = raw_root / str(y) / f"{fetch_id}.txt.gz"
    p.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(p, "wb") as f:
        f.write(body)
    with p.open("rb") as f:
        if DRM_MARK in f.read(16):
            raise RuntimeError(f"저장 파일에 DRM 표식: {p}")
    con.execute("INSERT OR REPLACE INTO fetch_log VALUES(?,?,?,?,?,?,?,?,?)",
                (fetch_id, "kma_sfctm3", stn, a.isoformat(sep=" "), b.isoformat(sep=" "),
                 dt.datetime.now().isoformat(timespec="seconds"), len(rows), p.relative_to(raw_root).as_posix(),
                 hashlib.sha256(p.read_bytes()).hexdigest()))
    for c in head:
        con.execute("INSERT OR IGNORE INTO columns VALUES(?)", (c,))
    changed = 0
    for r in rows:
        k = r["YYMMDDHHMI"]
        old = con.execute("SELECT data_json, last_fetch FROM rows WHERE row_key=?", (k,)).fetchone()
        js = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if old is None:
            con.execute("INSERT INTO rows VALUES(?,?,?,?)", (k, js, fetch_id, fetch_id))
            continue
        cur = json.loads(old[0])
        diff = [(c, cur.get(c), r.get(c)) for c in r if cur.get(c) != r.get(c)]
        if diff:
            changed += 1
            con.executemany("INSERT INTO row_change VALUES(?,?,?,?,?,?)", [(k, c, o, n, old[1], fetch_id) for c, o, n in diff])
        con.execute("UPDATE rows SET data_json=?, last_fetch=? WHERE row_key=?", (js, fetch_id, k))
    con.commit()
    hours = int((b - a).total_seconds() // 3600) + 1
    return {"달": f"{y}-{m:02d}", "줄": len(rows), "시간": hours, "빠진시간": hours - len(rows), "값바뀜": changed}


def main():
    ap = argparse.ArgumentParser(description="기상청 API허브 지상관측 시간자료 수집(읽기)")
    ap.add_argument("--from", dest="d_from", default="2023-01")
    ap.add_argument("--to", dest="d_to", default=dt.date.today().strftime("%Y-%m"))
    ap.add_argument("--stn", default=None, help="지점(기본 config.weather_station)")
    ap.add_argument("--refetch", action="store_true")
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--until", default=None, help="이 날 23시까지만(예 2026-12-10) — 기본은 지금 한 시간 전까지")
    a = ap.parse_args()
    stn = a.stn or json.loads((PROJECT / "analysis_pipeline/config.json").read_text(encoding="utf-8"))["weather_station"]
    key = api_key()
    con = db(Path(a.db))
    raw_root = PROJECT / "raw" / "kma" / f"sfctm3_{stn}"
    have = {r[0] for r in con.execute("SELECT fetch_id FROM fetch_log")}
    y, m = map(int, a.d_from.split("-"))
    y2, m2 = map(int, a.d_to.split("-"))
    this = dt.date.today().strftime("%Y%m")
    out = []
    while (y, m) <= (y2, m2):
        fid = f"kma_sfctm3_{stn}_{y}{m:02d}"
        if fid in have and not a.refetch and f"{y}{m:02d}" != this and f"{y}-{m:02d}" != (a.until or "")[:7]:
            out.append({"달": f"{y}-{m:02d}", "건너뜀": "이미 받음"})
        else:
            until = dt.datetime.fromisoformat(a.until) + dt.timedelta(hours=23) if a.until else None
            r = fetch_month(con, key, stn, y, m, raw_root, until)
            out.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
            time.sleep(PAUSE)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    n = con.execute("SELECT COUNT(*) FROM rows").fetchone()[0]
    print(json.dumps({"조회": sum(1 for r in out if "줄" in r), "건너뜀": sum(1 for r in out if "건너뜀" in r),
                      "DB 시각 줄": n, "빠진시간 합": sum(r.get("빠진시간", 0) for r in out)}, ensure_ascii=False))
    con.close()


if __name__ == "__main__":
    sys.exit(main())
