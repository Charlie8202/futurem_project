"""날 원장 — 화면 서비스로 받은 표를 이 PC 의 SQLite 한 파일에 날 단위로 쌓는다. 품질관리(``qm.sqlite``)와 MES(``mes.sqlite``)가 같은
꼴로 쓴다. 망에 닿지 않는다.

부르는 꼴::

    path = ledger_path("qm.sqlite", "QM_LEDGER")       # 데이터 뿌리(D) 아래, 없으면 %LOCALAPPDATA%(C) 아래 — 환경값이 이긴다
    db = Ledger(path, "firing")                        # 파일이 없으면 만든다 · 그 원장의 잠금을 쥔다
    db.put("firing", "20261203", columns, types, rows) # 그 날을 통째로 바꿔 끼운다(줄이 없는 날도 「받았다」로 남는다)
    db.put_span("firing", "20261201", "20261203", columns, types, rows)   # 묶음의 줄을 _day 로 갈라 날마다 put
    plan = runs(to_fetch(first, last, today, have, again=7), chunk=31)   # 받을 날(안 받은 날 · 다시 받을 날)을 묶음으로
    db.day("firing", "20261203")                       # {"rows", "fetched_at"} 이나 None
    db.view("lot_trace", {"firing": "SELECT … FROM firing", …})   # 받아 둔 원장의 갈래만 이은 뷰
    with read_only(path) as ro:
        days(ro, "firing"); columns(ro, "firing")      # 받아 둔 날 목록 · 받아 둔 열
    cols, rows = query(path, "SELECT … FROM firing WHERE _day BETWEEN '20261201' AND '20261209'")
    missing, filling = marks(path, sql, {"firing": 7}, "20261210")   # 짚은 기간의 안 받은 날 · 받았지만 그 뒤 붙은 검사를 아직 안 받은 날

원장 하나는 표 하나다(이름은 원장 정의의 이름). 표의 열은 서버가 낸 열 그대로에 ``_day``(``YYYYMMDD``)를 앞에 더한다. 날마다 받은 때와
줄 수는 ``_days`` 표가 든다. 한 날을 바꿔 끼우는 일은 한 거래다 — 도중에 죽어도 반쯤 바뀐 날이 안 남는다. 한 원장을 받는 손은 한 번에
하나다 — 같은 날을 둘이 바꿔 끼우면 뒤엣것이 앞엣것을 지운다. 잠금 · 읽기 전용 연결 · 기간 판정은 원장 바탕(ep-login 의 ``ledger_core``)이 든다.
"""

from __future__ import annotations

import os
import pathlib
import re
import sqlite3
import sys
import time
from datetime import date, timedelta

EP_LOGIN_SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "ep-login" / "scripts"   # 형제 스킬 — 데이터 뿌리의 규칙을 내준다
if str(EP_LOGIN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(EP_LOGIN_SCRIPTS))
from data_root import data_home  # noqa: E402
import ledger_core  # noqa: E402
from ledger_core import BadLedger, Busy, columns, named, query, quoted, read_only  # noqa: E402,F401 — 부르는 쪽이 day_ledger 에서 찾는 이름

DATA_DIR = "refractory-mes"       # 데이터 뿌리 아래 이 스킬의 폴더 — 품질관리 · MES 원장과 MES 손이 남기는 것이 한 폴더다

DAYS = "_days"
LOCK_SUFFIX = ".lock"     # 원장 파일 곁의 원장마다의 잠금(``ledger_core.hold``)
BUSY_WAIT = 600           # 다른 원장의 받기가 한 날을 바꿔 끼우는 동안 기다리는 초
DAY_LITERAL = re.compile(r"'((?:19|20)\d{6})'")   # SQL 의 날 값 — 해를 19 · 20 으로 열어 의뢰번호 같은 8 자리 수를 날로 안 읽는다
DAY_FORMAT = "%Y%m%d"


def home() -> pathlib.Path:
    """이 스킬의 PC 자리 — 데이터 뿌리(``PAISETUP_DATA_ROOT`` — 사내 PC 는 D 드라이브)의 ``refractory-mes``, 뿌리가 없으면
    ``%LOCALAPPDATA%\\refractory-mes``."""
    return data_home(DATA_DIR, pathlib.Path(os.environ.get("LOCALAPPDATA") or pathlib.Path.home()) / DATA_DIR)


def ledger_path(file: str, env: str) -> pathlib.Path:
    """원장 파일의 자리 — 환경값 ``env``(검사가 임시 자리를 세운다)가 이기고, 없으면 ``home()`` 아래 ``file``. 곁에 원장마다의 잠금 파일이 선다."""
    if os.environ.get(env):
        return pathlib.Path(os.environ[env])
    return home() / file


def day_range(first: str, last: str) -> list[str]:
    """``YYYYMMDD`` 두 끝을 포함하는 날 목록."""
    d, end, out = parse_day(first), parse_day(last), []
    while d <= end:
        out.append(d.strftime(DAY_FORMAT))
        d += timedelta(days=1)
    return out


def parse_day(day: str) -> date:
    """``YYYYMMDD`` 나 ``YYYY-MM-DD`` → date — 꼴이 아니면 ValueError."""
    return date(int(day[:4]), int(day[4:6]), int(day[6:8])) if re.fullmatch(r"\d{8}", day) else date.fromisoformat(day)


def to_fetch(first: str, last: str, today: str, have: set, again: int) -> list[str]:
    """기간 안에서 받을 날 — 안 받은 날과, 오늘부터 거슬러 ``again`` 날 안의 날(뒤늦게 붙는 줄을 다시 받는다). 오늘 뒤의 날은 뺀다."""
    since = (parse_day(today) - timedelta(days=again)).strftime(DAY_FORMAT)
    return [d for d in day_range(first, min(last, today)) if d not in have or d > since]


def runs(days: list[str], chunk: int) -> list[tuple[str, str]]:
    """받을 날을 이어진 날끼리 ``chunk`` 날까지 묶은 (처음, 끝) 목록 — 이미 받은 날을 사이에 두고 건너뛴다."""
    out: list[list[str]] = []
    for d in days:
        last = out[-1] if out else None
        nxt = last and (parse_day(last[-1]) + timedelta(days=1)).strftime(DAY_FORMAT)
        if last and d == nxt and len(last) < chunk:
            last.append(d)
        else:
            out.append([d])
    return [(r[0], r[-1]) for r in out]


DAY_VALUE = re.compile(r"^\s*(?:((?:19|20)\d{2})[-./]?(\d{2})[-./]?(\d{2})|(\d{2})[-./]?(\d{2})[-./]?(\d{2})(?!\d))")
# 「2026-12-03 09:46」 · 「20261203」 · 「20261201165735000」(datetime 열 — 시각이 바로 붙는다) · 「26-12-01」(선별) · 「2026.12.03」.
# 네 자리 해는 19 · 20 으로 열고, 두 자리 해는 뒤에 숫자가 이으면 날이 아니다(「261201077」은 의뢰번호)


def day_of(value: str) -> str:
    """날 열의 값 → ``YYYYMMDD`` — 두 자리 해는 2000 년대다. 날로 안 읽히면 빈 글자."""
    m = DAY_VALUE.match(value or "")
    if not m:
        return ""
    if m.group(1):
        return m.group(1) + m.group(2) + m.group(3)
    return "20" + m.group(4) + m.group(5) + m.group(6)


class Ledger:
    """원장 파일 하나를 받는 쪽 — 쓰기 연결 하나와 그 원장의 잠금을 든다. 읽기만 하는 쪽은 이것을 열지 않고 ``read_only`` 로 연다."""

    def __init__(self, path: pathlib.Path, ledger: str):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.held = ledger_core.hold(self.path.with_name(f"{self.path.name}.{named(ledger)}{LOCK_SUFFIX}"), ledger)
        self.db = sqlite3.connect(self.path, timeout=BUSY_WAIT)
        self.db.execute(f"CREATE TABLE IF NOT EXISTS {DAYS} (ledger TEXT, day TEXT, rows INTEGER, fetched_at REAL, PRIMARY KEY (ledger, day))")
        self.db.commit()

    def close(self) -> None:
        self.db.close()
        if self.held:
            self.held.close()      # 닫으면 OS 가 잠금을 푼다
            self.held = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def put(self, ledger: str, day: str, cols: list[str], types: list[str], rows: list[dict]) -> None:
        """그 날을 통째로 바꿔 끼운다 — 지우고 넣고 날 기록을 고치는 일이 한 거래다. 표가 없으면 열에 맞춰 짓고(수 꼴 열은 REAL), 받아 둔 열과
        다르면 ``BadLedger``(서버가 열을 바꿨다 — 부르는 쪽이 사람에게 말하고 원장을 다시 짓게 한다). 줄은 {열: 값} 이고 없는 열은 NULL 이다.
        열도 줄도 없으면(읽기를 하나도 안 보낸 날 — 열쇠가 없는 날) 「받았다 · 0 줄」만 남긴다."""
        if not cols and not rows:
            with self.db:
                self.db.execute(f"INSERT OR REPLACE INTO {DAYS} VALUES (?, ?, 0, ?)", (named(ledger), day, time.time()))
            return
        have = columns(self.db, named(ledger))
        if have and have != list(cols):
            raise BadLedger(f"원장 {ledger} 의 열이 서버가 낸 열과 다르다 — 화면 서비스가 바뀌었다(받아 둔 {len(have)} 열 · 받은 {len(cols)} 열)")
        if not have:
            spec = ", ".join(f"{quoted(c)} {'REAL' if t.lower() in NUMERIC else 'TEXT'}" for c, t in zip(cols, types))
            self.db.execute(f"CREATE TABLE {quoted(ledger)} (_day TEXT, {spec})")
            self.db.execute(f"CREATE INDEX {quoted(ledger + '_day')} ON {quoted(ledger)} (_day)")
        marks = ", ".join("?" * (len(cols) + 1))
        with self.db:
            self.db.execute(f"DELETE FROM {quoted(ledger)} WHERE _day = ?", (day,))
            self.db.executemany(f"INSERT INTO {quoted(ledger)} VALUES ({marks})", ([day, *(r.get(c) for c in cols)] for r in rows))
            self.db.execute(f"INSERT OR REPLACE INTO {DAYS} VALUES (?, ?, ?, ?)", (ledger, day, len(rows), time.time()))

    def put_span(self, ledger: str, first: str, last: str, cols: list[str], types: list[str], rows: list[dict]) -> None:
        """한 묶음(``first`` ~ ``last``)의 줄을 줄의 ``_day`` 로 갈라 날마다 ``put`` 한다 — 줄이 없는 날도 「받았다 · 0 줄」로 바꿔 끼운다."""
        by_day: dict[str, list] = {d: [] for d in day_range(first, last)}
        for row in rows:
            by_day[row["_day"]].append(row)
        for day, got in by_day.items():
            self.put(ledger, day, cols, types, got)

    def view(self, name: str, selects: dict[str, str]) -> list[str]:
        """뷰 ``name`` 을 받아 둔 원장의 ``selects``(원장 → 그 원장 하나를 읽는 SELECT) 를 UNION ALL 로 이어 다시 짓는다 — 표가 없는 원장의
        갈래는 뺀다(없는 표를 짚은 뷰는 고를 때 깨진다). 든 원장 목록을 낸다 · 하나도 없으면 뷰를 지우기만 한다."""
        have = [ledger for ledger in selects if columns(self.db, ledger)]
        with self.db:
            self.db.execute(f"DROP VIEW IF EXISTS {quoted(named(name))}")
            if have:
                self.db.execute(f"CREATE VIEW {quoted(name)} AS " + "\nUNION ALL ".join(selects[ledger] for ledger in have))
        return have

    def day(self, ledger: str, day: str) -> dict | None:
        r = self.db.execute(f"SELECT rows, fetched_at FROM {DAYS} WHERE ledger = ? AND day = ?", (ledger, day)).fetchone()
        return r and {"rows": r[0], "fetched_at": r[1]}


NUMERIC = ("int", "float", "bigdecimal", "decimal")   # XPlatform 열 꼴 가운데 수 — 나머지(string · date · datetime · blob)는 글로 넣는다


def days(conn: sqlite3.Connection, ledger: str | None = None) -> list[dict]:
    """받아 둔 날 — 원장 · 날 차례로. 원장을 안 주면 전부. 원장 파일에 날 기록표가 아직 없으면 빈 목록."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (DAYS,)).fetchone():
        return []
    sql = f"SELECT ledger, day, rows, fetched_at FROM {DAYS}" + (" WHERE ledger = ?" if ledger else "") + " ORDER BY ledger, day"
    return [{"ledger": a, "day": b, "rows": c, "fetched_at": d} for a, b, c, d in conn.execute(sql, (ledger,) if ledger else ())]


def _is_day(text: str) -> bool:
    try:
        parse_day(text)
        return True
    except ValueError:
        return False


def _shift(day: str, by: int) -> str:
    return (parse_day(day) + timedelta(days=by)).strftime(DAY_FORMAT)


def _prefix(text: str) -> tuple[str, str] | None:
    """LIKE 의 앞 글자가 덮는 (처음, 끝) 날 — 해(「2026」) · 달(「202612」) · 날(「20261203」)만 칸이다."""
    try:
        if len(text) == 4:
            return f"{text}0101", f"{text}1231"
        if len(text) == 6:
            first = parse_day(f"{text}01")
            return first.strftime(DAY_FORMAT), _shift((first + timedelta(days=32)).replace(day=1).strftime(DAY_FORMAT), -1)
        return (text, text) if len(text) == 8 and _is_day(text) else None
    except ValueError:
        return None


DAY = ledger_core.Period("_day", DAY_LITERAL, _is_day, _shift, day_range, DAYS, "day", _prefix)   # 원장의 기간 칸 — 날


def marks(path: pathlib.Path, sql: str, again: dict[str, int], today: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """SQL 이 짚은 원장마다 그 기간의 (안 받은 날, 덜 찬 날) — 둘 다 원장 → 날 목록이고 빈 원장은 안 싣는다. 기간은 SQL 이 ``_day`` 를 견줘
    막은 처음 ~ 끝이고 막지 않은 끝은 오늘이다 — 오늘 뒤의 날은 받을 수 없어 안 센다(``ledger_core.coverage``). 덜 찬 날은 받아 둔 날 가운데
    받은 때가 그 날부터 ``again[원장]`` 날이 차기 전인 날이다 — 그 뒤에 붙은 검사를 아직 안 받았다. 안 받은 날은 셈에서 조용히 빠지고 덜 찬
    날은 셈이 아직 는다 — 부르는 쪽이 사람에게 말하거나 받게 한다."""
    covered = ledger_core.coverage(path, sql, DAY, until=today)
    missing = {ledger: gone for ledger, (gone, _) in covered.items() if gone}
    filling: dict[str, list[str]] = {}
    with read_only(path) as ro:
        fetched = {(r["ledger"], r["day"]): r["fetched_at"] for r in days(ro)}
    for ledger, (_, kept) in covered.items():
        late = again.get(ledger, 0)
        open_ = [d for d in kept if late and fetched[(ledger, d)] < _closes(d, late)]
        if open_:
            filling[ledger] = open_
    return missing, filling


def _closes(day: str, late: int) -> float:
    """그 날의 검사가 다 붙는 때(초) — 그 날부터 ``late`` 날 뒤의 0 시(이 PC 의 시각)."""
    return time.mktime((parse_day(day) + timedelta(days=late)).timetuple())
