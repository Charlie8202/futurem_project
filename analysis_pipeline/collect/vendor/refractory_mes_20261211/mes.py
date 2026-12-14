"""내화물 MES 의 손 — 화면이 서버에 보내는 요청(``xplatform.mvc``)을 그대로 보내 읽고 쓴다. 브라우저도 실행기도 안 띄운다.

부르는 꼴 · 명령마다의 인자 · 종료 값은 ``--help`` 가 낸다. 이 머리말은 고치는 사람이 읽는 계약만 든다.

- 세션 — ``Mes`` 는 ep-login 의 앱 쿠키 통(``ep_session.AppSession``)을 물려받는다. EP 쿠키는 ep-login 의 세션 파일에서 받고(명령은
  ``ep_command.guarded_session`` — 인자를 먼저 가리고, 낡은 파일이면 받는 손을 한 번 띄운다), EP 에 따로 로그인하지 않는다. 그 쿠키로 SSO 토큰을 받아 MES 사용자
  확인(``cm000000000-service&sso=1``)을 지나면 선 MES 쿠키를 홈(``STATE_DIR``)에 남겨 다음 부름이 그대로 쓴다. 읽기가 거절되면 세션이
  죽었을 때만(``alive``) 한 번 다시 서고 같은 요청을 한 번 더 보낸다. 쓰기는 다시 보내지 않는다 — 두 번 들어갈 수 있다
- 읽기 · 쓰기 — 화면 파일의 호출(``calls_of``)로 가른다(쓰기의 가름은 ``_is_write`` 가 든다). 쓰기는 보낼 본문을 먼저 보이고 그 판의 열쇠(``ep_command.fingerprint``)를 받아야 보낸다. 보낸 열쇠는
  ``sent_path`` 에 남아 같은 열쇠의 다시 부름은 안 보내고 already · unsure 를 답한다(``sent_before``)
- 이력 — 쓰기가 서면 화면이 하듯 이력 저장(``HISTORY_SERVICE``)을 한 번 보낸다(``history``)
- 원장 · 메뉴 나무 — ``tree`` · ``ledgers`` · ``fetch`` · ``now`` · ``query`` · ``status`` · ``catalog`` 의 몸은 ``mes_book`` 이 든다(원장
  정의 ``mes_ledgers.toml`` 의 읽기만 ``Mes.read`` 로 보낸다)
- 내는 것 — 표준 출력에 JSON 하나 · ``OUT_BYTES`` 를 안 넘는다. 표 전부는 ``--out`` 폴더에 표마다 ``.json`` 으로

자동화 코드는 이 파일을 실어 ``Mes`` 를 바로 쓴다 — 쓰기의 열쇠 단계는 명령에만 있다.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
EP_LOGIN_SCRIPTS = HERE.parents[1] / "ep-login" / "scripts"   # 형제 스킬 — 스킬 홈에 나란히 깔린다
for _where in (HERE, EP_LOGIN_SCRIPTS):   # -I 로 돌면 제 폴더도 sys.path 에 없다 — 곁 조각(xplatform)과 형제를 싣는 자리
    if str(_where) not in sys.path:
        sys.path.insert(0, str(_where))
import ep_command  # noqa: E402
import ep_session  # noqa: E402
from data_root import data_home  # noqa: E402
from ep_command import EXIT_ARGS, EXIT_OK, EXIT_SESSION, EXIT_STALE, EXIT_TOOL, Stop  # noqa: E402
from ep_session import AppError, SessionExpired, SessionMissing  # noqa: E402,F401 — finish 와 자동화 코드가 mes 에서 찾는 이름
import ledger_cli  # noqa: E402
import mes_book  # noqa: E402
from day_ledger import BadLedger, Busy  # noqa: E402,F401 — finish 가 mes 에서 찾는 이름
from mes_tree import BadMarks  # noqa: E402,F401
import xplatform  # noqa: E402
from xplatform import BadTable, calls_of, decoded, find_call, ok, parse_answer, request_tables  # noqa: E402,F401 — 검사 · 자동화 코드가 mes 에서 찾는 이름

MES = "http://pn.poscochemical.com"
SSO_DOMAIN = urllib.parse.urlsplit(ep_session.SSO_PAGES).hostname   # 토큰을 낸 SSO 의 호스트 — MES 사용자 확인이 받는다
MODULE = "MEPN"                                    # 앱 이름이자 세션 쿠키 이름
APP_PATH = "/xplatform/IspApp/"                     # 앱 정의 · 화면 파일의 자리 — 로그인 없이 받는다
APP_FILE = "IspMEPN.xadl"                           # 실행기가 맨 먼저 받는 앱 정의 — 여기서 MES 쿠키가 선다
SERVICE_URL = MES + "/xplatform.mvc?ServiceName="
LOGIN_SERVICE = "cm000000000-service&sso=1"
MENU_SERVICE = "cm000000000-service&userMenu=1"
HISTORY_SERVICE = "m61history-service&saveConn=1"
SESSION_COOKIES = ("MEPN", "JSESSIONID")                 # 실행기가 본문 앞에 비워 싣는 세션 칸
LAUNCHER_UA = "XPLATFORM/9.2 Runtmie (compatible; Mozilla/4.0; MSIE7.0; System=Win64)"   # 실행기의 것 그대로(철자도)
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Trident/7.0; rv:11.0) like Gecko"
TIMEOUT = 60
GAP_SECONDS = 2.0      # 요청 사이의 가장 짧은 간격 — 운영 MES 를 여럿이 함께 쓴다. 이 PC 의 모든 명령이 MES 한 줄(PACE)을 지난다 — 품질관리 · BI-Matrix 는 제 줄이라 함께 간다
XML_TYPE = "text/xml; charset=UTF-8"   # 서비스 요청 본문의 꼴 — 실행기가 보내는 그대로
STATE_DIR = ".refractory-mes"                       # 홈 아래 — MES 쿠키 · 사용자 · 메뉴를 남긴다
MENU_FILE = "menu.json"
EXITS = {EXIT_OK, EXIT_TOOL, EXIT_ARGS, EXIT_SESSION, EXIT_STALE}


def request_xml(params: dict, tables: dict | None = None) -> str:
    """MES 요청 본문 — 실행기처럼 세션 칸(``SESSION_COOKIES``)을 비워 앞에 싣는다. 꼴은 ``xplatform.request_xml`` 이 든다."""
    return xplatform.request_xml(params, tables, SESSION_COOKIES)


PACE = ep_session.Pace(GAP_SECONDS, "refractory-mes")   # 서비스 요청 · 화면 파일이 함께 지난다


# ── 세션 ────────────────────────────────────────────────────────────────
class Mes(ep_session.AppSession):
    """MES 세션 하나 — ``read`` · ``write`` 가 요청을 보내고 ``parse_answer`` 꼴로 낸다. 쿠키 통과 다시 서기는 물려받은 ``AppSession`` 이
    들고, 이 손은 MES 에 들어가기(``enter``)와 사는지 묻기(``alive``)를 짓는다. 자동화 코드는 이것 하나를 오래 들고 쓴다."""
    FOLDER, COOKIE, ADDRESS, BROWSER, NO_USER = STATE_DIR, MODULE, MES, BROWSER_UA, {}

    def enter(self, form: dict) -> dict:
        """SSO 넘김 칸 → 실행 페이지의 토큰(``_token``) → 앱 정의가 세우는 MES 쿠키(``_app_cookie``) → MES 사용자 확인(``_user``). 선 사용자
        한 줄을 낸다."""
        token = self._token(form)
        self._app_cookie()
        return self._user(token)

    @classmethod
    def _token(cls, form: dict) -> str:
        """SSO 넘김 칸을 실행 페이지에 내고 그 페이지가 박은 SSO 토큰을 낸다 — 빈 통으로 보내고 받은 쿠키는 버린다(세션 파일의 EP 쿠키는 회사
        도메인 것이라 이 주소에 안 실리고, 실행 페이지의 쿠키는 MES 쿠키가 아니다). 토큰이 없으면 ``SessionExpired``."""
        page = decoded(cls.request(BROWSER_UA, http.cookiejar.CookieJar(), MES, urllib.parse.urlencode(form).encode(), timeout=TIMEOUT,
                                   where="MES 실행 페이지"))
        token = re.search(r'G_SWP_SSO:g=([^,"]*)', page)
        if not token or not token.group(1):
            raise SessionExpired("MES 실행 페이지에 SSO 토큰이 없다 — 사내 세션이 끊겼다")
        return token.group(1)

    def _app_cookie(self) -> None:
        """실행기가 맨 먼저 받는 앱 정의를 받는다 — 거기서 MES 쿠키가 이 통에 선다."""
        self.request(LAUNCHER_UA, self.jar, MES + APP_PATH + APP_FILE, timeout=TIMEOUT, where="MES 앱 정의")

    def _user(self, token: str) -> dict:
        """MES 사용자 확인 — 선 사용자 한 줄을 낸다. 거절되면 ``SessionExpired``."""
        # 토큰은 실행 페이지가 박아 둔 URL 인코딩 꼴 그대로 넣는다 — 풀면 「SSO Token is not valid」
        got = self._post(LOGIN_SERVICE, {"v_strSsoToken": token, "v_strDomainName": SSO_DOMAIN, "v_strModule": MODULE})
        rows = got["datasets"].get("GDS_USERINFO", {}).get("rows") or []
        if not ok(got) or not rows:
            raise SessionExpired(f"MES 사용자 확인이 거절됐다({got['message'] or got['code']}) — EP 쿠키가 끊겼다")
        return rows[0]

    def _post(self, service: str, params: dict, tables: dict | None = None) -> dict:
        """요청 하나를 보내고 푼 답을 낸다 — 거절이어도 답으로 낸다. 앞 요청의 답 뒤 ``GAP_SECONDS`` 가 지나야 보낸다(``PACE``). 서버가 HTTP 오류로
        답했거나 못 닿았으면 ``AppError``(``request``)."""
        with PACE:
            raw = self.request(LAUNCHER_UA, self.jar, SERVICE_URL + service, request_xml(params, tables).encode("utf-8"),
                               timeout=TIMEOUT, where=f"MES({service})", kind=XML_TYPE)
        return parse_answer(raw)

    def _menu(self) -> dict:
        """메뉴 표 읽기 한 번 — 조건(이 사용자 · 이 앱)은 부르는 그때의 사용자로 짓는다."""
        return self._post(MENU_SERVICE, {"v_strUserId": self.user.get("USER_ID", ""), "v_strModule": MODULE})

    def alive(self) -> bool:
        """세션이 사나 — 메뉴 표 읽기 한 번으로 서버에 묻는다."""
        return ok(self._menu())

    def menu(self) -> dict:
        """메뉴 표 읽기 — 조건에 사용자 번호가 들어 들어간 뒤에 짓고, 거절되면 세션이 죽었을 때만 다시 선다(``again``)."""
        return self.again(self._menu, ok)

    def read(self, service: str, params: dict | None = None) -> dict:
        """읽기 — 거절되면 세션이 죽었을 때만 다시 서서 한 번 더 보낸다(``again``)."""
        return self.again(lambda: self._post(service, params or {}), ok)

    def write(self, service: str, params: dict | None = None, tables: dict | None = None) -> dict:
        """쓰기 — 한 번만 보낸다(다시 보내면 두 번 들어갈 수 있다). 보내기 전에 세션부터 세운다(``ensure``). 보내는 일은 ``post_write``."""
        self.ensure()
        return self.post_write(service, params, tables)

    def post_write(self, service: str, params: dict | None = None, tables: dict | None = None) -> dict:
        """선 세션으로 쓰기 하나를 보낸다 — 세션은 부르는 쪽이 앞서 세웠다(``ensure``). 보낸 뒤 답이 안 오면 들어갔는지 모르니 그 까닭을 붙여
        올린다. 이 앞에서 난 예외는 안 보낸 것이고, 이 안에서 난 ``AppError`` 는 들어갔을 수 있는 것이다."""
        try:
            return self._post(service, params or {}, tables)
        except AppError as exc:
            raise AppError(f"{exc} — 들어갔을 수 있다. 다시 보내기 전에 조회로 들어갔는지부터 본다") from exc

    def ensure(self) -> None:
        """세션이 사나를 묻고, 죽었으면 다시 선다 — 쓰기가 세션 거절로 빠지면 들어갔는지 모르는 채 남는다."""
        if self.standing and self.alive():
            return
        self.login()
        if not self.alive():
            raise SessionExpired("MES 세션이 안 선다 — 다시 서고도 메뉴 표 읽기가 거절됐다")

    def history(self, screen: str, title: str, menu: str, call_id: str, kind: str = "SAVE") -> dict:
        """화면이 조회 · 저장마다 보내는 이력 한 줄 — 「모듈 / 메뉴 / 화면 이름(화면 파일) / 호출 이름」."""
        row = {"EMP_CD": self.user.get("USER_ID", ""), "CONN_TP": kind,
               "RMRK": f"{MODULE} / {menu} / {title}({screen}) / {call_id}", "SERVER_IP": self.user.get("SERVER_IP", "")}
        return self._post(HISTORY_SERVICE, {}, {"GDS_MENU_HISTORY": {"columns": ["EMP_CD", "CONN_TP", "RMRK", "USER_IP", "SERVER_IP"], "rows": [row]}})
# ── 화면 파일 ────────────────────────────────────────────────────────────
def screen_path(screen: str, folders: dict | None = None) -> str:
    """화면 번호(``m310100120``) · 「WK::m310100120.xfdl」 · 「WK/m310100120」 → 앱 자리 아래 경로. 폴더를 모르면 메뉴 표에서 찾는다."""
    s = screen.replace("::", "/").removesuffix(".xfdl")
    if "/" in s:
        return s + ".xfdl"
    folder = (folders or {}).get(s)
    if not folder:
        raise Stop(EXIT_ARGS, "args", f"{s} 의 폴더를 모른다 — menu 로 메뉴 표를 받거나 WK/{s} 꼴로 준다", stepped=True)
    return f"{folder}/{s}.xfdl"


def fetch_screen(path: str) -> str:
    """화면 파일 한 장 — 로그인 없이 받되 서비스 요청과 같은 줄(``PACE``)을 지난다."""
    try:
        with PACE:
            return decoded(Mes.agent_opener(LAUNCHER_UA, http.cookiejar.CookieJar()).open(MES + APP_PATH + path, timeout=TIMEOUT).read())
    except urllib.error.HTTPError as exc:
        raise Stop(EXIT_ARGS, "args", f"화면 파일이 없다({path} · {exc.code}) — menu 의 file 칸을 본다", stepped=True) from exc
    except (urllib.error.URLError, OSError) as exc:
        err = AppError(f"MES 에 못 닿았다: {exc}")
        err.slow = ep_session.timed_out(exc)
        raise err from exc


# ── 메뉴 ────────────────────────────────────────────────────────────────
MENU_DAYS = 7          # 받아 둔 메뉴 표를 다시 안 받고 쓰는 날 — 메뉴는 드물게 바뀐다
MENU_FORMAT = 1


def menu_rows(mes: Mes, refresh: bool = False) -> list:
    """메뉴 표 — 이름 · 경로 · 화면 번호 · 화면 파일 · 메뉴 코드. 홈에 받아 둔 것부터 쓴다."""
    kept = None if refresh else ep_command.kept(mes.folder() / MENU_FILE, MENU_FORMAT, MENU_DAYS)
    if kept:
        return kept[0]["rows"]
    got = mes.menu()
    if not ok(got):
        raise AppError(f"메뉴 표를 못 받았다({got['message'] or got['code']})")
    rows = []
    for r in got["datasets"].get("GDS_MENU", {}).get("rows", []):
        addr = r.get("EXEC_ADDR", "")
        rows.append({"name": r.get("MENU_NM", ""), "path": r.get("MENU_NM_PATH", ""), "screen": r.get("MN_ID", ""),
                     "file": addr.replace("::", "/") if addr else "", "menu": r.get("MENU_COD", "")})
    ep_command.keep(mes.folder() / MENU_FILE, {"format": MENU_FORMAT, "stamp": time.time(), "rows": rows})
    return rows


def folders_of(rows: list) -> dict:
    """화면 번호 → 폴더 — 메뉴 표의 화면 파일에서."""
    return {r["screen"]: r["file"].split("/", 1)[0] for r in rows if r["screen"] and "/" in r["file"]}


# ── 명령 ────────────────────────────────────────────────────────────────
MOST_ROWS = 50         # 답에 싣는 표마다의 줄 수 — 넘거나 답이 OUT_BYTES 를 넘으면 줄이고, 전부는 --out 의 .json 으로
PREVIEW = "preview"    # 쓰기를 미리 보인 답의 state
SENT = "sent"
SENDING = "sending"    # 보내기 직전에 남기는 열쇠의 끝 — 답을 받으면 SENT 로 바꾼다. 이대로 남은 열쇠는 들어갔는지 모르는 쓰기다
ALREADY, UNSURE = "already", "unsure"   # 남긴 열쇠의 다시 부름 — 보낸 쓰기 · 보냈는데 답을 못 받은 쓰기. 둘 다 다시 안 보낸다
STATE_WORDS = {   # 남긴 열쇠의 다시 부름에 하는 말 — 낱말 하나가 뜻 하나다
    ALREADY: "이 열쇠의 쓰기는 이미 보냈다 — 다시 보내지 않았다(같은 쓰기가 두 번 들어가지 않게). 사람에게 이미 들어갔다고 전한다. 같은 쓰기를"
             " 일부러 한 번 더 넣을 일이면 사람에게 묻고 미리 보기(--key 없이)부터 다시 한다 — 새 열쇠가 나온다",
    UNSURE: "이 열쇠의 쓰기는 보냈는데 답을 못 받아 들어갔는지 모른다 — 다시 보내지 않았다. 다음: 조회로 들어갔는지 보고 사람에게 알린다."
            " 안 들어갔고 사람이 다시 보내라 하면 미리 보기(--key 없이)부터 다시 한다 — 새 열쇠가 나온다",
}
DATA_DIR = "refractory-mes"   # 데이터 뿌리 아래 이 스킬의 폴더 — 뿌리가 없으면 홈의 STATE_DIR
SENT_FILE = "sent.json"       # 보낸 쓰기의 열쇠 — {format, marks: [{key, base, round, state, at, service}]}
SENT_FORMAT = 1
SENT_KEEP = 200               # 남기는 열쇠 수 — 나중 것부터. 사람이 보고 보내는 쓰기라 다시 부름은 몇 분 안에 온다
MORE_OUT, MORE_FILES = "표 전부는 같은 부름에 --out <폴더> 를 더해 표마다 .json 으로 받는다", "표 전부는 files 의 .json 에 있다"   # 표가 잘린 읽기 답의 more


def _json_file(path: str):
    """JSON 파일 하나 — 못 읽으면 Stop(인자)."""
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Stop(EXIT_ARGS, "args", f"{path} 를 JSON 으로 못 읽었다: {exc}") from exc


def _fit(out: dict, sets: dict, more: str = "") -> dict:
    """답에 표를 싣되 표마다 ``MOST_ROWS`` 줄까지, 답이 ``OUT_BYTES`` 를 넘으면 줄을 덜어 다시 잰다. 덜린 표는 ``shown`` 이 실은 줄 수고,
    덜린 표가 있으면 답의 ``more`` 칸에 나머지를 받는 길(인자 ``more``)을 싣는다."""
    most = MOST_ROWS
    while True:
        out["datasets"] = {n: {"columns": d["columns"], "count": len(d["rows"]), "rows": d["rows"][:most],
                               **({"shown": min(most, len(d["rows"]))} if len(d["rows"]) > most else {})} for n, d in sets.items()}
        out.pop("more", None)
        if more and any("shown" in d for d in out["datasets"].values()):
            out["more"] = more
        if ep_command.size(out) <= ep_command.OUT_BYTES or most <= 1:
            return out
        most = max(1, most * 7 // 8 - 1)


def _write_tables(folder: str, sets: dict) -> list:
    """표마다 ``.json`` 한 장(``ep_command.table_file`` — 회사 PC 의 DRM 이 .csv 를 감싼다)을 남기고 경로를 낸다 — 열은 표의 열, 없으면 줄에
    나온 이름의 차례다."""
    pathlib.Path(folder).mkdir(parents=True, exist_ok=True)
    paths = []
    for name, d in sets.items():
        columns = d["columns"] or sorted({k for r in d["rows"] for k in r})
        paths.append(ep_command.table_file(pathlib.Path(folder) / f"{name}.json", columns, [[r.get(c, "") for c in columns] for r in d["rows"]]))
    return paths


def do_login(args, mes: Mes) -> dict:
    """MES 세션을 새로 세운다 — 사용자 이름 · 번호 · 부서만 낸다."""
    user = mes.login()
    return {"state": "ok", "user": {k: user.get(k, "") for k in ("USER_ID", "USER_NM", "DEPTNM", "DEPTCD")}}


def do_menu(args, mes: Mes) -> dict:
    """메뉴 표에서 이름 · 경로 · 화면 번호에 낱말이 든 줄 — 낱말이 없으면 화면이 있는 줄 전부."""
    rows = [r for r in menu_rows(mes, args.refresh) if r["file"]]
    if args.find:
        word = ep_session.squash(args.find)
        rows = [r for r in rows if word in ep_session.squash(r["name"] + r["path"]) or word in r["screen"]]
    return ep_command.fit_rows({"count": len(rows)}, "rows", rows, args.start, args.most, lambda n: f"--start {n} 로 이어 본다", ep_command.OUT_BYTES)


def do_screen(args, mes: Mes) -> dict:
    """화면 파일의 서버 호출 — 기본은 조회 · 저장 쪽, ``--all`` 이면 콤보 채우기까지 전부."""
    folders = {} if "/" in args.screen or "::" in args.screen else folders_of(menu_rows(mes))
    path = screen_path(args.screen, folders)
    calls = calls_of(fetch_screen(path))
    if not args.all:
        calls = [c for c in calls if c["kind"] == "write" or not re.match(r"Isp(Init|SearchRel)", c["id"])]
    return {"file": path, "count": len(calls), "calls": calls,
            "next": "call <service>-service&<action>=1 --param 이름=값 … 로 보낸다 — 조건의 {식} 자리는 화면에서 사람이 넣는 값이다"}


def _classify(mes: Mes, service: str) -> tuple:
    """요청의 갈래 — (read · write, 화면 호출, 메뉴 줄). 화면 파일에서 그 호출을 못 찾으면 쓰기로 다룬다."""
    screen = service.split("-service", 1)[0]
    menu = next((r for r in menu_rows(mes) if r["screen"] == screen), None)
    if menu is None or not menu["file"]:
        return "write", None, menu
    call = find_call(fetch_screen(menu["file"]), service)
    return (call["kind"] if call else "write"), call, menu


def _request(args) -> tuple:
    """인자 → (서비스, 조건, 보내는 표)."""
    service, params, tables = args.service, {}, {}
    params.update(ledger_cli.pairs(args.param, "--param"))
    for name, path in ledger_cli.pairs(args.dataset, "--dataset").items():
        tables[name] = _json_file(path)
    request_xml(params, tables)      # 표의 꼴(줄 상태)을 세션 · 열쇠 전에 가린다 — 보내는 중에 틀리면 그 열쇠가 「보내는 중」으로 남는다
    return (service if service.endswith("=1") else service + "=1"), params, tables


def _read(args, mes: Mes, service: str, params: dict) -> dict:
    """읽기 하나를 보내고 표를 답에 싣는다 — ``--out`` 이면 표 전부를 .json 으로도."""
    got = mes.read(service, params)
    if not ok(got):
        raise AppError(f"MES 가 거절했다({got['message'] or got['code']})")
    out = {"state": "ok", "service": service}
    if args.out:
        out["files"] = _write_tables(args.out, got["datasets"])
    return _fit(out, got["datasets"], MORE_FILES if args.out else MORE_OUT)


def sent_path() -> pathlib.Path:
    """보낸 쓰기의 열쇠를 남기는 파일 — 데이터 뿌리가 있으면 그 아래 ``DATA_DIR``, 없으면 홈의 ``STATE_DIR``."""
    return data_home(DATA_DIR, pathlib.Path.home() / STATE_DIR) / SENT_FILE


class SentKeys:
    """보낸 쓰기의 열쇠 파일(``sent_path``) 한 벌 — 읽어 들고, 열쇠 하나의 끝을 남기거나 걷는다. 못 읽으면 빈 벌이다."""

    def __init__(self):
        try:
            raw = json.loads(sent_path().read_text(encoding="utf-8"))
            self.marks = list(raw["marks"]) if raw.get("format") == SENT_FORMAT else []
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.marks = []

    def find(self, key: str) -> dict | None:
        """그 열쇠의 줄 — 없으면 None."""
        return next((m for m in self.marks if m.get("key") == key), None)

    def ticket(self, base: str) -> dict:
        """이 판의 열쇠 — {key, base, round}. 요청의 해시(``base``)를 처음 보이면 그대로, 앞서 보낸(보내다 끊긴) 판이 남았으면 그 가운데 가장 큰
        차례 다음 차례를 더한 새 열쇠다. 쓴 열쇠는 다시 안 서 같은 쓰기를 일부러 한 번 더 넣으려면 미리 보기부터 다시 한다. 차례를 수가 아닌
        가장 큰 값에서 셈 — 오래된 줄이 걷혀도 남은 열쇠를 다시 내지 않는다."""
        rounds = [int(m.get("round") or 0) for m in self.marks if m.get("base") == base]
        n = max(rounds) + 1 if rounds else 0
        return {"key": ep_command.fingerprint({"base": base, "round": n}) if n else base, "base": base, "round": n}

    def mark(self, ticket: dict, state: str, service: str) -> str:
        """그 열쇠의 끝(``state``)을 남긴다 — 같은 열쇠의 줄은 갈아 끼우고 나중 ``SENT_KEEP`` 줄만 둔다. 못 남긴 까닭을 낸다(남겼으면 빈 글자)."""
        self.marks = ([m for m in self.marks if m.get("key") != ticket["key"]]
                      + [{**ticket, "state": state, "at": time.time(), "service": service}])[-SENT_KEEP:]
        return ep_command.keep(sent_path(), {"format": SENT_FORMAT, "marks": self.marks})

    def unmark(self, key: str) -> None:
        """그 열쇠의 줄을 걷는다 — 못 걷으면 「보내는 중」이 남아 다시 부름이 unsure 로 멈춘다(두 번 안 보낸다)."""
        self.marks = [m for m in self.marks if m.get("key") != key]
        ep_command.keep(sent_path(), {"format": SENT_FORMAT, "marks": self.marks})


def sent_before(args, *held) -> dict | None:
    """세션 전에 묻는다(``guarded_session`` 의 ``local``) — ``call --key`` 의 열쇠가 남긴 열쇠면 다시 안 보내고 already(보냈다) · unsure(보냈는데
    답을 못 받았다)를 답한다. 아니면 None 이라 명령이 돈다."""
    if args.command != "call" or not args.key:
        return None
    mark = SentKeys().find(args.key)
    if mark is None:
        return None
    return ep_command.word_answer(STATE_WORDS, ALREADY if mark.get("state") == SENT else UNSURE, key=args.key, service=mark.get("service"),
                                  sent_at=time.strftime("%Y-%m-%d %H:%M", time.localtime(mark.get("at") or 0)))


def _preview(key: str, given: str | None, service: str, params: dict, tables: dict, call, menu) -> dict:
    """쓰기를 안 보내고 보일 판 — 열쇠가 없으면 미리 보기, 다른 열쇠면 낡았다는 답."""
    if given:
        return {"state": ep_command.STALE, "key": key, "message": "미리 본 판과 다르다 — 아무것도 안 보냈다. 이 판을 다시 사람에게 보인다"}
    return {"state": PREVIEW, "key": key, "service": service, "params": params,
            "tables": {n: {"count": len(t.get("rows", [])), "rows": t.get("rows", [])[:MOST_ROWS]} for n, t in tables.items()},
            "screen_call": call, "menu": menu and {"name": menu["name"], "path": menu["path"]},
            "next": f"운영 MES 에 바로 들어간다. 사람이 이 판을 보고 「보내」 하면 같은 인자에 --key {key} 를 더해 다시 부른다"}


def do_call(args, mes: Mes, request: tuple) -> dict:
    """요청 하나(``request`` — 세션 앞 거름 ``_request`` 가 지은 (서비스, 조건, 표)) — 읽기는 바로 보내고, 쓰기는 미리 보인 판의 열쇠(--key)를
    받아야 보낸다(``_send``)."""
    service, params, tables = request
    kind, call, menu = _classify(mes, service)
    if kind == "read" and not tables:
        return _read(args, mes, service, params)
    base = ep_command.fingerprint({"service": service, "params": params, "tables": tables, "user": mes.user.get("USER_ID", "")})
    keys = SentKeys()
    ticket = keys.ticket(base)
    key = ticket["key"]
    if args.key != key:
        return _preview(key, args.key, service, params, tables, call, menu)
    return _send(mes, request, call, menu, keys, ticket)


def _send(mes: Mes, request: tuple, call, menu, keys: "SentKeys", ticket: dict) -> dict:
    """사람이 본 판의 쓰기를 한 번 보내고, 섰으면 이력 한 줄을 남긴다. 보내기 전에 열쇠를 「보내는 중」으로 남기고 답을 받으면 「보냈다」로
    바꾼다 — 같은 열쇠의 다시 부름은 보내지 않는다(``sent_before``). MES 가 거절했으면 안 들어간 것이라 열쇠를 걷는다. 열쇠를 못 남기면
    안 보낸다 — 남지 않은 쓰기는 다시 부름이 또 보낸다."""
    service, params, tables = request
    mes.ensure()                     # 안 보낸 채 나는 끊김 · 못 닿음은 열쇠를 남기기 전에 — 남긴 뒤의 예외는 들어갔을 수 있는 것뿐이다
    why = keys.mark(ticket, SENDING, service)
    if why:
        raise Stop(EXIT_TOOL, "tool", f"보낸 쓰기의 열쇠를 {sent_path()} 에 못 남겨 안 보냈다({why}) — 남기지 못한 쓰기는 다시 부름이 또 보낸다."
                                      " 다음: 그 자리에 쓸 수 있게 된 뒤 같은 명령을 다시 부른다", stepped=True)
    got = mes.post_write(service, params, tables)
    if not ok(got):
        keys.unmark(ticket["key"])
        raise AppError(f"MES 가 거절했다({got['message'] or got['code']}) — 다시 보내기 전에 조회로 들어갔는지부터 본다")
    out = {"state": SENT, "service": service, "message": got["message"]}
    why = keys.mark(ticket, SENT, service)
    if why:   # 쓰기는 들어갔다 — 「보내는 중」이 남아 다시 부름은 unsure 로 멈춘다
        out["key_error"] = why
    if menu:
        # 쓰기는 이미 들어갔다 — 이력이 못 서도 「보냈다」를 잃으면 부르는 쪽이 다시 보내 두 번 들어간다
        try:
            mes.history(menu["file"].replace("/", "::"), menu["name"], menu["menu"], (call or {}).get("id") or "IspSave")
        except AppError as exc:
            out["history_error"] = str(exc)
    return _fit(out, got["datasets"])


def parser() -> argparse.ArgumentParser:
    """명령마다의 인자 — --help 가 이것에서 선다."""
    ap = argparse.ArgumentParser(prog="mes.py", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description="내화물 MES 를 화면이 보내는 요청 그대로 읽고 쓴다",
                                 epilog=ep_command.exit_legend(EXITS, {EXIT_STALE: "쓰기의 --key 가 지금 판과 다르다"}))
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="MES 세션을 새로 세운다(다른 명령은 필요할 때 스스로 선다)")
    p = sub.add_parser("menu", help="메뉴 이름 → 화면 번호 · 화면 파일")
    p.add_argument("find", nargs="?", help="메뉴 이름 · 경로 · 화면 번호의 낱말")
    p.add_argument("--refresh", action="store_true", help=f"받아 둔 메뉴 표({MENU_DAYS} 날)를 버리고 새로 받는다")
    p = sub.add_parser("screen", help="화면 파일의 서버 호출 — 서비스 · 동작 · 조건 · 보내는 표 · 읽기냐 쓰기냐")
    p.add_argument("screen", help="화면 번호(m310100120) · WK/m310100120 · 메뉴의 file 칸")
    p.add_argument("--all", action="store_true", help="콤보 채우기(Init · SearchRel) 호출까지")
    p = sub.add_parser("call", help="요청 하나 — 읽기는 바로, 쓰기는 미리 보기 → --key")
    p.add_argument("service", help="<화면번호>-service&<동작>=1 (screen 의 service · actions)")
    p.add_argument("--param", action="append", metavar="이름=값", help="조건 — 여러 번")
    p.add_argument("--dataset", action="append", metavar="이름=파일", help="보내는 표 — {columns, rows} JSON. 줄의 _type 이 insert · update · delete, 고친 줄의 _org 가 고치기 전 값")
    p.add_argument("--key", help="쓰기 — 미리 본 판의 열쇠. 이미 보낸 열쇠면 다시 안 보내고 already(답을 못 받은 쓰기는 unsure)")
    p.add_argument("--out", metavar="폴더", help="읽기의 표 전부를 표마다 .json 으로")
    sub.choices["menu"].add_argument("--start", type=int, default=0, help="몇째 줄부터")
    sub.choices["menu"].add_argument("--most", type=int, default=60, help="몇 줄까지")
    p = sub.add_parser("tree", help="메뉴 나무(references/MES_MENU.md) — 화면마다 서버 호출의 읽기 · 쓰기와 가름 · 손가락. 화면 파일은 곁간에서")
    p.add_argument("--refresh", action="store_true", help="곁간의 화면 파일과 받아 둔 메뉴 표를 버리고 다시 받는다(화면 140 장 · 1 분 남짓)")
    p.add_argument("--out", metavar="파일.md", help="스킬의 메뉴 나무 대신 이 파일에")
    sub.add_parser("ledgers", help="MES 원장 정의 — 원장 이름 · 화면 · 갈래(snapshot · dated) · 동작")
    p = sub.add_parser("fetch", help="원장 하나를 채운다 — snapshot 은 오늘의 모습 한 벌, dated 는 --from ~ --to 의 안 받은 날")
    p.add_argument("ledger")
    p.add_argument("--from", dest="start", metavar="YYYYMMDD")
    p.add_argument("--to", dest="end", metavar="YYYYMMDD", help="없으면 --from 하루")
    p.add_argument("--long", action="store_true", help=f"읽기가 {mes_book.MAX_READS} 번 · 날이 {mes_book.MAX_DAYS} 날을 넘는 받기도 보낸다 — 사람이 그 범위를 받자고 했을 때")
    p.add_argument("--today", metavar="YYYYMMDD", help=argparse.SUPPRESS)   # 검사가 「오늘」을 세운다
    p = sub.add_parser("now", help="지금 읽기 — snapshot 원장 하나의 지금 모습을 원장에 안 남기고 낸다")
    p.add_argument("ledger")
    p.add_argument("--where", action="append", metavar="열=값", help="받은 줄을 이 PC 에서 거른다 — 여러 번")
    p.add_argument("--keep", action="store_true", help="오늘의 모습으로 원장에도 남긴다(fetch 와 같다)")
    p.add_argument("--long", action="store_true", help=f"읽기가 {mes_book.MAX_READS} 번을 넘는 받기도 보낸다 — 사람이 그 범위를 받자고 했을 때")
    p.add_argument("--out", metavar="파일.json|파일.md", help="줄 전부를 파일로")
    p.add_argument("--start", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--most", type=int, default=ledger_cli.MOST_ROWS, help="답에 싣는 줄 수")
    p.add_argument("--today", metavar="YYYYMMDD", help=argparse.SUPPRESS)
    ledger_cli.add_reading(sub, "mes.py")
    return ap


HANDS = {"login": do_login, "menu": do_menu, "screen": do_screen, "call": do_call, "fetch": mes_book.do_fetch, "now": mes_book.do_now,
         "tree": lambda args, mes: mes_book.do_tree(args, menu_rows(mes, args.refresh), fetch_screen)}
OFFLINE = {"ledgers": mes_book.do_ledgers, "query": mes_book.do_query, "status": mes_book.do_status, "catalog": mes_book.do_catalog}   # 세션 없이 서는 명령
GUARDS = {"call": _request}   # 세션을 받기 전에 가리는 인자 — 세션이 없어도 인자 오류(틀린 표 포함)가 먼저 나온다
# 쓰기도 남은 세션 파일부터 돈다 — 쓰기의 끊김은 보내기 전(``ensure``)에만 올라 다시 돌아도 두 번 안 보낸다. 읽기냐 쓰기냐는 세션을 쥔 뒤에야 안다


def main(argv=None) -> int:
    """명령 하나 — JSON 답 하나와 종료 값."""
    ep_command.utf8_out()
    args = parser().parse_args(argv)
    if args.command in OFFLINE:
        return ep_command.finish(lambda app: OFFLINE[args.command](args), "mes", HERE, args_errors=("BadLedger", "Busy", "BadMarks"))
    return ep_command.finish(lambda app: ep_command.guarded_session(args, GUARDS, lambda a, f, *held: HANDS[a.command](a, app.Mes(f), *held),
                                                                    (app.SessionExpired, app.SessionMissing), (), local=app.sent_before),
                             "mes", HERE, stale=ep_command.STALE, args_errors=("BadTable", "BadLedger", "Busy", "BadMarks"))


if __name__ == "__main__":
    sys.exit(main())
