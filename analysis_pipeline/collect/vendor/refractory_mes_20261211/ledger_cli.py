"""날 원장의 고르기 · 보기 명령 — 품질관리(``qm.py``)와 MES(``mes.py``)가 같은 원장 꼴(``day_ledger``)을 같은 명령으로 고른다. 망에 닿지 않는다.

부르는 꼴::

    book = Book(path, specs, "qm.py", traces={...}, view=("lot_trace", rebuild))   # 원장 파일 · 원장 정의 · 손 이름 · (공정 추적 뷰)
    book.query(sql, out=None, start=0, most=50, today="20261210")   # SELECT 하나 + missing · filling
    book.status(ledger=None)                                         # 받아 둔 원장 · 날 · 줄 수
    book.catalog(out, catalog_file, title, here)                     # 원장 목록 한 장
    ep_command.table_file("x.md", columns, rows, title)              # 표 전부를 .json · .md 로(ep-login 이 내준다)

원장 하나는 표 하나이고 첫 열이 ``_day`` 다. 날 원장의 받기(어느 날을 받나)는 손마다 다르고(품질관리는 기간의 날 · MES 는 받은 날의 모습),
고르기 · 보기는 같다 — 그 같은 몫이 여기 있다.
"""

from __future__ import annotations

import argparse
import pathlib
import re

import day_ledger
import ledger_catalog
from ep_command import EXIT_ARGS, Stop
import ep_command

MOST_ROWS = 50                                              # --most 의 기본 — 답에 싣는 줄 수


class Book:
    """원장 파일 하나와 그 원장 정의 — 고르기 · 보기 명령의 몸. ``hand`` 는 「다음」 말에 쓰는 손 이름(``qm.py`` · ``mes.py``), ``view`` 는
    (뷰 이름, 뷰를 다시 짓는 함수(db), 뷰가 낡았나(path), 뷰가 잇는 원장 목록) 이다 — 없으면 뷰를 안 다룬다."""

    def __init__(self, path: pathlib.Path, specs: dict, hand: str, view=None):
        self.path, self.specs, self.hand, self.view = pathlib.Path(path), specs, hand, view

    def need(self) -> pathlib.Path:
        if not self.path.is_file():
            raise Stop(EXIT_ARGS, "args", f"원장이 아직 없다({self.path}). 다음: {self.hand} fetch <원장> … 로 먼저 받는다")
        return self.path

    def query(self, sql: str, out: str | None, start: int, most: int, today: str) -> dict:
        """원장에 SELECT 하나 — 읽기 전용 연결이라 원장을 못 바꾼다. 짚은 원장의 그 기간에 안 받은 날이 있으면 ``missing`` 에, 받았지만 줄이
        아직 붙는 날(원장 정의의 ``again`` 안)이 있으면 ``filling`` 에 싣는다 — 둘 다 그 날의 셈이 덜 찼다는 뜻이다. 그 날 하루의 모습 한 벌을
        드는 원장(``kind = "snapshot"``)은 날이 비어도 빠진 날이 아니라 그 날 안 받았을 뿐이라 ``missing`` 에 안 싣는다."""
        path = self.need()
        traced = self.view and re.search(rf"\b{self.view[0]}\b", sql)
        if traced and self.view[2](path):
            with day_ledger.Ledger(path, self.view[0]) as db:   # 앞 판이 지은 뷰는 열이 모자란다 — 고르기 전에 받은 원장으로 다시 짓는다
                self.view[1](db)
        try:
            columns, rows = day_ledger.query(path, sql)
        except day_ledger.sqlite3.Error as exc:
            raise Stop(EXIT_ARGS, "args", f"원장이 SQL 을 거절했다 — {exc}. status 로 원장 · 열 이름을 본다") from exc
        answer = {"count": len(rows), "columns": columns}
        seen = sql + (" " + " ".join(self.view[3]) if traced else "")   # 뷰가 이은 원장도 짚은 것으로 센다
        missing, filling = day_ledger.marks(path, seen, {k: s.get("again", 0) for k, s in self.specs.items()}, today)
        missing = {k: v for k, v in missing.items() if self.specs.get(k, {}).get("kind") != "snapshot"}
        if missing:
            answer["missing"] = {k: spans(v) for k, v in missing.items()}
            add_next(answer, "missing 의 날은 원장에 안 받아 답에서 빠졌다 — 사용자에게 그 날이 빠진 답이라고 말하거나, 묻고 받은 뒤"
                             f"({' · '.join(f'fetch {k}' for k in missing)}) 다시 고른다")
        if filling:
            answer["filling"] = {k: spans(v) for k, v in filling.items()}
            add_next(answer, "filling 의 날은 받은 뒤에 붙은 줄을 아직 안 받아 줄이 늘 수 있다 — 그 날을 낀 합 · 비율 · 추세는 덜 찬 숫자라고 사람에게"
                             f" 함께 말하고, 끝난 기간과 견줄 때는 그 날을 빼거나 같은 길이로 맞춘다. 다시 받으면 채워진다({' · '.join(f'fetch {k}' for k in filling)})")
        if out:
            answer["file"] = ep_command.table_file(out, columns, rows, sql)
        return rows_out(answer, [dict(zip(columns, r)) for r in rows], start, most)

    def status(self, ledger: str | None) -> dict:
        """받아 둔 원장 — 원장마다 받은 날의 토막 · 줄 수, 원장을 주면 그 열까지. 서버에 안 간다."""
        if not self.path.is_file():
            return {"file": str(self.path), "ledgers": {}, "next": f"아직 받은 원장이 없다 — {self.hand} fetch <원장> … 로 받는다"}
        with day_ledger.read_only(self.path) as ro:
            got: dict[str, dict] = {}
            for r in day_ledger.days(ro, ledger):
                g = got.setdefault(r["ledger"], {"days": [], "rows": 0})
                g["days"].append(r["day"])
                g["rows"] += r["rows"]
            answer = {"file": str(self.path), "ledgers": {k: {"days": spans(v["days"]), "rows": v["rows"]} for k, v in got.items()}}
            if ledger:
                answer["columns"] = day_ledger.columns(ro, ledger)
        return answer

    def catalog(self, out: str | None, catalog_file: pathlib.Path, title: str, here: pathlib.Path, traces: dict | None = None) -> dict:
        """원장 목록 한 장 — 받아 둔 원장에서 원장마다 한 줄의 키 · 열 · 빈 칸과 잇는 열을 지어 ``out`` (없으면 스킬의 원장 목록)에 쓴다.
        스킬의 원장 목록은 설정 저장소 안의 스킬에서만 고친다 — 설치된 사본에서 고치면 커밋할 곳이 없고 다음 설치가 덮는다."""
        path = self.need()
        if not out:
            in_repo(here, "원장 목록", "catalog")
        text = ledger_catalog.render(path, self.specs, traces or {}, title, f"{self.hand} catalog")
        target = pathlib.Path(out or catalog_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        nxt = "고친 원장 목록을 커밋한다 — 다른 PC 의 모델이 SQL 을 짜기 전에 읽는다" if not out else "SQL 을 짜기 전에 그 파일의 「한 줄」 · 「잇는 열」을 읽는다"
        return {"file": str(target), "bytes": len(text.encode("utf-8")), "next": nxt}


def in_repo(here: pathlib.Path, what: str, command: str) -> None:
    """스킬의 references 를 고치는 명령은 설정 저장소 안의 스킬에서만 돈다 — 설치된 사본에서 고치면 커밋할 곳이 없고 다음 설치가 덮는다.
    ``here`` 는 스킬의 scripts 폴더다."""
    if not (here.parents[3] / ".git").exists():
        raise Stop(EXIT_ARGS, "args", f"이 스킬은 설치된 사본이라 스킬의 {what}을 고쳐도 다음 설치가 덮는다. 다음: --out <파일.md> 로 이 PC 의"
                                      f" {what}을 짓거나, 설정 저장소의 스킬에서 {command} 를 돌려 커밋한다")


def pairs(items, what: str = "--where") -> dict:
    """「이름=값」 인자들 → dict — 꼴이 아니면 Stop(인자)."""
    out = {}
    for item in items or []:
        name, eq, value = item.partition("=")
        if not eq or not name:
            raise Stop(EXIT_ARGS, "args", f"{what} 는 이름=값 꼴이다: {item!r}")
        out[name] = value
    return out


def add_next(out: dict, line: str) -> None:
    out["next"] = f"{out['next']} · {line}" if out.get("next") else line


def spans(days: list[str]) -> list[str]:
    """날 목록 → 「처음~끝」 이어진 토막들 — 답을 짧게."""
    return [a if a == b else f"{a}~{b}" for a, b in day_ledger.runs(days, 10 ** 6)]


def rows_out(out: dict, rows: list, start: int, most: int) -> dict:
    return ep_command.fit_rows(out, "rows", rows, start, most,
                               lambda n: f"--start {n} 로 이어 본다 · 전부는 --out <파일.json|파일.md>", ep_command.OUT_BYTES)


def add_reading(sub, hand: str) -> None:
    """고르기 · 보기 명령 셋(query · status · catalog)을 해석기에 단다 — 두 손이 같은 인자를 쓴다."""
    p = sub.add_parser("query", help="원장에 SELECT 하나 — 서버에 안 간다. 표는 원장 이름이고 _day(YYYYMMDD) 열이 날이다")
    p.add_argument("sql")
    p.add_argument("--out", metavar="파일.json|파일.md", help="결과 전부를 파일로")
    p.add_argument("--start", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--most", type=int, default=MOST_ROWS, help="답에 싣는 줄 수")
    p.add_argument("--today", metavar="YYYYMMDD", help=argparse.SUPPRESS)   # 검사가 「오늘」을 세운다
    p = sub.add_parser("status", help="받아 둔 원장 · 날 — 원장을 주면 그 열까지. 서버에 안 간다")
    p.add_argument("ledger", nargs="?")
    p = sub.add_parser("catalog", help=f"받아 둔 원장에서 원장 목록(한 줄의 키 · 열 · 잇는 열)을 짓는다 — 서버에 안 간다({hand})")
    p.add_argument("--out", metavar="파일.md", help="스킬의 원장 목록 대신 이 파일에")

