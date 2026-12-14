"""품질관리(QM · ``qm.poscochemtech.com``) 검사실적의 손 — 화면 서비스로 받아 이 PC 의 원장(SQLite 한 파일)에 날 단위로 쌓고, SQL 로 골라
JSON · MD 로 꺼낸다. 로그인이 없다 — 품질관리는 세션 없이 읽기를 받는다.

부르는 꼴 · 명령마다의 인자 · 종료 값은 ``--help`` 가 낸다. 이 머리말은 고치는 사람이 읽는 계약만 든다.

- 원장 정의 — ``qm_ledgers.toml`` 의 한 벌이 원장 하나다(칸의 뜻은 그 파일의 머리). 받는 쪽은 ``qm_source.ScreenSource``, 쌓는 쪽은
  ``day_ledger`` 다 — DB 직접 연결로 바꿀 때는 같은 ``fetch`` 답을 내는 받는 쪽만 갈아 끼운다
- 받기 — ``fetch`` 는 기간 안의 안 받은 날과 정의의 ``again`` 안의 날을 ``chunk`` 날씩 묶어 받고, 받은 줄을 날마다 바꿔 끼운다(줄 없는
  날도 「받았다」로 남는다). 오늘 뒤의 날은 안 받는다. 원장 하나를 받는 손은 한 번에 하나다(``day_ledger.Busy``)
- 읽기만 — ``call`` 은 처음 보는 화면을 재는 자리이고 읽기 동작(``READ_ACTION``)만 보낸다. 그 밖의 동작과 ERP 로 보내는 서비스는 거절한다
- 공정 추적 — 추적 갈래(``qm_ledgers.toml`` 의 ``[trace.*]``)에 든 원장을 받으면 뷰 ``lot_trace`` 를 받아 둔 원장만으로 다시 짓는다 —
  로트 · 공정 · 날 · 의뢰번호 · 차수 · 자재 · 판정 · 팔레트 · 원장 · 원장 줄 번호 한 줄씩. 검사값은 ``ledger`` 원장에 ``row_id``(rowid)로 다시 붙어 읽는다
- 원장 목록 — ``catalog`` 는 받아 둔 원장에서 원장마다 한 줄의 키(잰 것) · 열 · 빈 칸 · 잇는 열을 ``references/LEDGERS.md`` 에 짓는다(``ledger_catalog``)
- 내는 것 — 표준 출력에 JSON 하나 · ``OUT_BYTES`` 를 안 넘는다. 표 전부는 ``--out`` 의 ``.json`` · ``.md`` 로 — ``.csv`` · ``.txt`` 는
  Fasoo DRM 이 감싸 다른 프로그램이 못 읽어 안 쓴다
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
EP_LOGIN_SCRIPTS = HERE.parents[1] / "ep-login" / "scripts"
for _where in (HERE, EP_LOGIN_SCRIPTS):   # -I 로 돌면 제 폴더도 sys.path 에 없다
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))

import ep_command  # noqa: E402
from ep_command import EXIT_ARGS, EXIT_OK, EXIT_TOOL, Stop  # noqa: E402
import day_ledger  # noqa: E402
import ledger_core  # noqa: E402
from day_ledger import BadLedger, Busy, Ledger  # noqa: E402,F401 — finish 가 qm 에서 찾는 이름
import ledger_catalog  # noqa: E402,F401 — 검사가 qm 에서 찾는 이름
import ledger_cli  # noqa: E402
import qm_source  # noqa: E402
from qm_source import QmError, ScreenSource  # noqa: E402,F401
import xplatform  # noqa: E402

LEDGERS_FILE = HERE / "qm_ledgers.toml"
LEDGER_FILE, LEDGER_ENV = "qm.sqlite", "QM_LEDGER"   # 원장 파일 · 그 자리를 바꾸는 환경값(검사가 임시 자리를 세운다)
CATALOG = HERE.parent / "references" / "LEDGERS.md"         # 원장 목록 — SQL 을 짜기 전에 모델이 읽는다
EXITS = {EXIT_OK, EXIT_TOOL, EXIT_ARGS}
READ_ACTION = xplatform.READ_ACTION
REFUSED_SERVICES = ("pkrqm050", "pkrqm055")                 # ERP 로 검사 결과를 보내는 서비스 — 이름이 읽기 꼴이어도 안 보낸다
MAX_CHUNK = 92                                              # 한 요청의 날 수 끝 — 운영 서버라 석 달을 넘겨 보내지 않는다
MAX_DAYS = MAX_CHUNK                                        # 받기 한 판이 확인 없이 받는 날 수의 끝 — 요청 하나가 덮는 만큼
MAX_READS = 31                                              # 받기 한 판이 --long 없이 보내는 읽기 수의 끝 — 하루씩 받는 원장의 한 달
TRACE_VIEW = "lot_trace"                                    # 공정 추적 뷰 — 주간계획 로트 하나의 공정별 검사 줄
TRACE_COLUMNS = ("lot", "step", "step_order", "_day", "rqst_no", "inspt_seq", "material", "verdict", "pallet", "ledger", "row_id")
TRACE_DEFAULT = {"rqst": "RQST_NO", "seq": "INSPT_SEQ", "material": "MTRL_CD", "verdict": "VLTN_CD", "pallet": ""}


def ledger_path():
    """품질관리 원장 파일의 자리 — ``day_ledger.ledger_path`` 에 이 손의 파일 이름 · 환경값을 준다."""
    return day_ledger.ledger_path(LEDGER_FILE, LEDGER_ENV)


# ── 원장 정의 ────────────────────────────────────────────────────────────
def _definitions(part: str) -> dict:
    """``qm_ledgers.toml`` 의 한 갈래(``ledger`` · ``trace``) — 못 읽으면 ``BadLedger``."""
    try:
        with LEDGERS_FILE.open("rb") as f:
            return tomllib.load(f).get(part, {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise BadLedger(f"원장 정의 {LEDGERS_FILE.name} 를 못 읽었다: {exc}") from exc


def specs() -> dict:
    """``qm_ledgers.toml`` 의 원장 정의 — 이름 → 정의. 꼴이 틀리면 ``BadLedger``."""
    got = _definitions("ledger")
    for name, spec in got.items():
        day_ledger.named(name)
        if len(spec.get("actions", ())) > 1 and not spec.get("key"):
            raise BadLedger(f"원장 {name} 은 동작이 여럿인데 key 가 없다 — 줄을 맞출 열을 적는다")
        if not spec.get("dates", {}).get("column") and spec.get("chunk", 1) != 1:
            raise BadLedger(f"원장 {name} 은 날 열이 없어 chunk = 1 이어야 한다")
        if not 1 <= spec.get("chunk", 1) <= MAX_CHUNK:
            raise BadLedger(f"원장 {name} 의 chunk 는 1 ~ {MAX_CHUNK} 날이다")
    return got


def traces() -> dict:
    """``qm_ledgers.toml`` 의 공정 추적 갈래 — 원장 → {step, order, rqst, seq, material, verdict, pallet}."""
    got = _definitions("trace")
    for name, t in got.items():
        if not isinstance(t.get("order"), int) or not t.get("step"):
            raise BadLedger(f"공정 추적 갈래 {name} 에 step · order(정수)가 없다")
    return {name: {**TRACE_DEFAULT, **t} for name, t in sorted(got.items(), key=lambda kv: kv[1]["order"])}


def trace_select(ledger: str, t: dict) -> str:
    """원장 하나를 추적 뷰의 열(``TRACE_COLUMNS``)로 읽는 SELECT — 원장에 없는 열(빈 글자)은 NULL 이고, ``row_id`` 는 그 원장 줄의 rowid 다.
    검사값은 ``row_id`` 로 그 원장에 다시 붙는다 — 의뢰번호는 원장마다 한 줄이 아니라(차수 · 검사항목) 그것으로 붙으면 줄이 곱으로 분다."""
    col = lambda name: day_ledger.quoted(name) if name else "NULL"   # noqa: E731
    picks = [f"{day_ledger.quoted('WKLY_PLAN_LOT_NO')}", f"'{t['step']}'", str(t["order"]), "_day",
             col(t["rqst"]), col(t["seq"]), col(t["material"]), col(t["verdict"]), col(t["pallet"]), f"'{ledger}'", "rowid"]
    return (f"SELECT {', '.join(f'{p} AS {c}' for p, c in zip(picks, TRACE_COLUMNS))} FROM {day_ledger.quoted(ledger)}"
            f" WHERE {day_ledger.quoted('WKLY_PLAN_LOT_NO')} IS NOT NULL")


def spec_of(name: str) -> dict:
    got = specs()
    if name not in got:
        raise Stop(EXIT_ARGS, "args", f"원장 {name} 이 없다 — ledgers 가 원장 이름과 메뉴를 낸다")
    return got[name]


# ── 받기 ─────────────────────────────────────────────────────────────────
def fill(db: Ledger, name: str, spec: dict, source, first: str, last: str) -> dict:
    """한 묶음을 받아 날마다 바꿔 끼운다 — 그 묶음의 날 · 줄 수 · 날 밖 줄 수."""
    got = source.fetch(spec, first, last)
    db.put_span(name, first, last, got["columns"], got["types"], got["rows"])
    return {"from": first, "to": last, "rows": len(got["rows"]), "stray": len(got["stray"])}


def do_fetch(args, source=None) -> dict:
    """원장 하나를 기간만큼 채운다 — 묶음마다 받아 바로 쌓아, 도중에 멈춰도 받은 묶음은 남는다."""
    spec = spec_of(args.ledger)
    first, last = _day_arg(args.start, "--from"), _day_arg(args.end or args.start, "--to")
    if first > last:
        raise Stop(EXIT_ARGS, "args", f"--from {first} 가 --to {last} 뒤다")
    today = args.today or datetime.date.today().strftime(day_ledger.DAY_FORMAT)
    source = source or ScreenSource()
    path = ledger_path()
    def planned(db) -> tuple[list, list]:
        days = day_ledger.to_fetch(first, last, today, {r["day"] for r in day_ledger.days(db.db, args.ledger)}, spec.get("again", 0))
        return days, day_ledger.runs(days, spec.get("chunk", 1))

    with Ledger(path, args.ledger) as db:
        days, plan = planned(db)
        if len(plan) > MAX_READS or len(days) > MAX_DAYS:
            nxt = ledger_core.big_fetch(f"품질관리 원장 {spec['menu']} — 읽기 {len(plan)} 번 · {len(days)} 날로 한 판의 끝(읽기 {MAX_READS} 번 ·"
                                        f" {MAX_DAYS} 날)을 넘는다", args.long)
            if nxt is not None:
                return {"ledger": args.ledger, "reads": len(plan), "days": len(days), "held": True, "next": nxt}
        done = [fill(db, args.ledger, spec, source, a, b) for a, b in plan]
        if args.ledger in traces():
            db.view(TRACE_VIEW, {k: trace_select(k, t) for k, t in traces().items()})
    out = {"ledger": args.ledger, "menu": spec["menu"], "file": str(path), "asked": [first, last],
           "fetched": len(done), "rows": sum(r["rows"] for r in done), "runs": done}
    if not plan:
        out["next"] = "그 기간은 다 받아 두었다 — query 로 고른다"
    else:
        out["next"] = f"query \"SELECT … FROM {args.ledger} WHERE _day BETWEEN '{first}' AND '{last}'\" 로 고른다 · 열은 status {args.ledger}"
    if any(r["stray"] for r in done):
        out["next"] += " · stray 는 날 열이 기간 밖이거나 비어 원장에 안 넣은 줄이다"
    return out


def _day_arg(text: str, flag: str) -> str:
    try:
        return day_ledger.parse_day(text).strftime(day_ledger.DAY_FORMAT)
    except ValueError as exc:
        raise Stop(EXIT_ARGS, "args", f"{flag} 는 YYYYMMDD 나 YYYY-MM-DD 다: {text!r}") from exc


# ── 고르기 · 보기 ────────────────────────────────────────────────────────
def book() -> ledger_cli.Book:
    """품질관리 원장의 고르기 · 보기 몸 — 원장 파일 · 원장 정의와 공정 추적 뷰(``lot_trace``)."""
    view = (TRACE_VIEW, lambda db: db.view(TRACE_VIEW, {k: trace_select(k, t) for k, t in traces().items()}), _stale_view, list(traces()))
    return ledger_cli.Book(ledger_path(), specs(), "qm.py", view)


def do_query(args) -> dict:
    """원장에 SELECT 하나 — 몸은 ``ledger_cli.Book.query``(missing · filling 까지)."""
    today = args.today or datetime.date.today().strftime(day_ledger.DAY_FORMAT)
    return book().query(args.sql, args.out, args.start, args.most, today)


def _stale_view(path: pathlib.Path) -> bool:
    """원장 파일의 추적 뷰가 지금 뷰의 열(``TRACE_COLUMNS``)과 다른가 — 뷰가 없으면 다르지 않다(고를 것이 없다)."""
    with day_ledger.read_only(path) as ro:
        have = [r[1] for r in ro.execute(f"PRAGMA table_info({TRACE_VIEW})")]
    return bool(have) and have != list(TRACE_COLUMNS)


def _rows_out(out: dict, rows: list, start: int, most: int) -> dict:
    return ledger_cli.rows_out(out, rows, start, most)


def do_status(args) -> dict:
    """받아 둔 원장 — 몸은 ``ledger_cli.Book.status``. 서버에 안 간다."""
    return book().status(args.ledger)


def do_ledgers(args) -> dict:
    """원장 정의 — 이름 · 메뉴 · 화면 서비스 · 다시 받는 날 수. 서버에 안 간다."""
    return {"ledgers": {k: {"menu": s["menu"], "service": s["service"], "actions": s["actions"], "again": s.get("again", 0)}
                        for k, s in specs().items()},
            "next": "fetch <원장> --from YYYYMMDD --to YYYYMMDD 로 받는다"}


def do_catalog(args) -> dict:
    """원장 목록 한 장 — 몸은 ``ledger_cli.Book.catalog``. 서버에 안 간다."""
    return book().catalog(args.out, CATALOG, "품질관리 원장 목록", HERE, traces())


# ── 처음 보는 화면 ───────────────────────────────────────────────────────
def do_screen(args) -> dict:
    """화면 파일의 서버 호출 — 서비스 · 동작 · 조건 · 읽기냐 쓰기냐. 원장 정의를 새로 쓸 때 본다."""
    calls = xplatform.calls_of(qm_source.ScreenSource().screen(args.screen))
    return {"screen": args.screen, "count": len(calls), "calls": calls,
            "next": "call \"<화면>-service&<동작>=1\" --param 이름=값 … 로 읽어 보고, 쓸 만하면 qm_ledgers.toml 에 원장 한 벌을 더한다"}


def do_call(args) -> dict:
    """읽기 요청 하나 — 답의 표마다 열 · 줄 수와 앞 줄 몇 개. 쓰기 동작과 ERP 전송 서비스는 거절한다."""
    service, *tail = args.service.split("&")
    actions = [t.split("=")[0] for t in tail]
    if len(actions) != 1 or not READ_ACTION.match(actions[0]) or any(service.startswith(s) for s in REFUSED_SERVICES):
        raise Stop(EXIT_ARGS, "args", f"{args.service} 는 읽기 동작(init · find · search…) 하나가 아니거나 ERP 로 보내는 서비스다 — 이 손은 읽기 하나만 보낸다")
    params = ledger_cli.pairs(args.param, "--param")
    got = qm_source.ScreenSource().call(args.service, params)
    out = {"service": args.service, "tables": {k: {"columns": t["columns"], "rows": len(t["rows"])} for k, t in got["datasets"].items()}}
    if args.out:
        out["file"] = write_json(args.out, got)
    first = next(iter(got["datasets"].values()), {"rows": []})["rows"]
    return _rows_out(out, first, 0, args.most)


def write_json(target: str, got: dict) -> str:
    path = pathlib.Path(target)
    if path.suffix.lower() != ".json":
        raise Stop(EXIT_ARGS, "args", "call 의 --out 은 .json 이다")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return str(path)


# ── 명령 ─────────────────────────────────────────────────────────────────
def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="qm.py", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description="품질관리 검사실적 — 원장에 받아 SQL 로 고른다. 로그인이 없다",
                                 epilog=ep_command.exit_legend(EXITS))
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("ledgers", help="원장 정의 — 원장 이름 · 메뉴 · 화면 서비스")
    p = sub.add_parser("fetch", help="원장 하나를 기간만큼 채운다 — 안 받은 날과 다시 받을 지난 날만 받는다")
    p.add_argument("ledger")
    p.add_argument("--from", dest="start", required=True, metavar="YYYYMMDD")
    p.add_argument("--to", dest="end", metavar="YYYYMMDD", help="없으면 --from 하루")
    p.add_argument("--long", action="store_true", help=f"읽기가 {MAX_READS} 번 · 날이 {MAX_DAYS} 날을 넘는 받기도 보낸다 — 사람이 그 범위를 받자고 했을 때")
    p.add_argument("--today", metavar="YYYYMMDD", help=argparse.SUPPRESS)   # 검사가 「오늘」을 세운다
    ledger_cli.add_reading(sub, "qm.py")
    p = sub.add_parser("screen", help="화면 파일의 서버 호출 — 새 원장 정의를 쓰기 전에 본다")
    p.add_argument("screen", help="화면 번호(q110205120)")
    p = sub.add_parser("call", help="읽기 요청 하나 — 처음 보는 화면을 잰다")
    p.add_argument("service", help="<화면>-service&<동작>=1")
    p.add_argument("--param", action="append", default=[], metavar="이름=값")
    p.add_argument("--out", metavar="파일.json", help="답 전부를 파일로")
    p.add_argument("--most", type=int, default=5, help="첫 표에서 답에 싣는 줄 수")
    return ap


HANDS = {"catalog": do_catalog, "ledgers": do_ledgers, "fetch": do_fetch, "query": do_query, "status": do_status, "screen": do_screen, "call": do_call}


def main(argv=None) -> int:
    """명령 하나 — JSON 답 하나와 종료 값."""
    ep_command.utf8_out()
    args = parser().parse_args(argv)
    return ep_command.finish(lambda app: HANDS[args.command](args), "qm", HERE,
                             app_error="QmError", args_errors=("BadLedger", "Busy"))


if __name__ == "__main__":
    sys.exit(main())
