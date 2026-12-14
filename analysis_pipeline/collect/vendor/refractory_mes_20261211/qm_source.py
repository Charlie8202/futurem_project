"""품질관리에서 원장 하나의 하루치를 받아 오는 자리 — 지금은 화면 서비스(``xplatform.do``)다. 망에 닿는 조각은 이것뿐이다.

부르는 꼴::

    src = ScreenSource()                               # 로그인 없이 선다
    table = src.fetch(spec, "20261201", "20261209")    # {"columns", "types", "rows", "stray"} — rows 의 줄마다 _day 가 든다
    src.call("q110205120-service&init=1", {})          # 화면 서비스 하나 — parse_answer 꼴(콤보 코드 · 처음 보는 화면)
    src.screen("q110205120")                           # 화면 파일의 글 — 호출은 xplatform.calls_of 가 읽는다

원장 정의 하나(``spec`` — ``qm_ledgers.toml`` 의 한 벌)가 서비스 · 동작 · 날짜 조건 · 고정 조건 · 받을 표 · 그 표의 날 열을 든다(칸의 뜻은 그 파일의 머리). 받는 쪽은
기간 하나를 보내고 받은 줄을 날 열로 날마다 가른다 — 기간이 그 날들의 합과 같은 줄을 낸다는 것은 원장 정의마다 잰 사실이다.

DB 직접 연결로 바꿀 때는 같은 ``fetch`` 를 내는 다른 받는 쪽을 짓는다 — 원장 · 명령은 ``fetch`` 의 답 꼴만 본다.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request

import xplatform
from day_ledger import day_of  # day_ledger 가 형제 스킬 ep-login 의 자리를 sys.path 에 넣는다
import ep_session  # noqa: E402

QM = "http://qm.poscochemtech.com"
SERVICE_URL = QM + "/xplatform.do?ServiceName="
APP_PATH = "/IspApp/"                               # 앱 정의 · 화면 파일의 자리 — 로그인 없이 받는다
LAUNCHER_UA = "XPLATFORM/9.2 Runtmie (compatible; Mozilla/4.0; MSIE7.0; System=Win64)"   # 실행기의 것 그대로(철자도)
XML_TYPE = "text/xml; charset=UTF-8"
TIMEOUT = 180                                       # 제품 검사실적은 9 일에 10 초 남짓 — 석 달이면 분 단위로 간다
GAP_SECONDS = 2.0                                   # 요청 사이의 가장 짧은 간격 — 운영 서버를 여럿이 함께 쓴다(``PACE``)
MODULE = "MEQM"                                     # 앱 이름 — 메뉴 · 권한 조회가 받는다
COMMON = "m000000000-service"                       # 공통 서비스 — 사용자 · 권한 · 메뉴
DAY_FORMATS = {"yyyymmdd": "%Y%m%d", "yyyy-mm-dd": "%Y-%m-%d"}   # 화면이 날짜 칸에 넣는 꼴 — 원장 정의의 dates.format


PACE = ep_session.Pace(GAP_SECONDS, "refractory-qm")   # 이 PC 의 모든 명령이 품질관리 한 줄 — 서비스 요청 · 화면 파일이 함께 지난다(MES 와는 다른 줄)


class QmError(Exception):
    """품질관리가 거절했거나 못 닿았다 — 까닭이 메시지다."""


class ScreenSource:
    """화면 서비스로 받는 쪽 — 세션이 없다(서버가 쿠키를 안 본다)."""

    def post(self, service: str, params: dict, tables: dict | None = None) -> dict:
        """요청 하나 → ``xplatform.parse_answer`` 꼴 — 앞 요청의 답 뒤 ``GAP_SECONDS`` 가 지나야 보낸다(``PACE``). 못 닿았거나 HTTP 오류면 ``QmError``."""
        body = xplatform.request_xml(params, tables).encode("utf-8")
        req = urllib.request.Request(SERVICE_URL + service, body, {"User-Agent": LAUNCHER_UA, "Content-Type": XML_TYPE})
        try:
            with PACE, urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return xplatform.parse_answer(r.read())
        except urllib.error.HTTPError as exc:
            raise QmError(f"품질관리가 HTTP {exc.code} 로 답했다({service})") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise QmError(f"품질관리에 못 닿았다({service}): {exc} — 사내망 PC 인가부터 본다") from exc

    def screen(self, screen: str) -> str:
        """화면 파일(``.xfdl``)의 글 — 화면 번호(``q110205120``)를 앱 폴더에서 받는다. 없으면 ``QmError``."""
        url = f"{QM}{APP_PATH}{MODULE}/{screen}.xfdl"
        req = urllib.request.Request(url, headers={"User-Agent": LAUNCHER_UA})
        try:
            with PACE, urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return xplatform.decoded(r.read())
        except urllib.error.HTTPError as exc:
            raise QmError(f"화면 파일이 없다({screen} · HTTP {exc.code}) — 화면 번호는 메뉴의 MN_ID 다") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise QmError(f"품질관리에 못 닿았다({url}): {exc} — 사내망 PC 인가부터 본다") from exc

    def call(self, service: str, params: dict) -> dict:
        """화면 서비스 하나 — 거절이면 ``QmError``."""
        got = self.post(service, params)
        if not xplatform.ok(got):
            raise QmError(f"품질관리가 거절했다({service}): {got['message'] or got['code']}")
        return got

    def fetch(self, spec: dict, first: str, last: str) -> dict:
        """원장 하나의 ``first`` ~ ``last``(``YYYYMMDD``) — 받을 표의 ``{"columns", "types", "rows", "stray"}`` 이고 rows 의 줄마다 ``_day`` 가
        든다. 동작이 여럿이면 동작마다 받아 ``key`` 로 합친다(``merged``). ``melt`` 가 있으면 항목 열을 줄로 펼친다(``melted``). ``keep`` 에 안 맞는 줄은 버린다. 날은 ``dates.column`` 의 값이고,
        그 칸이 없는 원장은 요청한 날 하나다(``first == last`` 여야 한다). 날 열의 값이 기간 밖이거나 날로 안 읽히는 줄은 ``stray`` 에 따로
        낸다(원장에 안 넣는다 — 다음 판에 같은 날이 지워지지 않는다)."""
        column = spec["dates"].get("column")
        if not column and first != last:
            raise QmError(f"날 열이 없는 원장은 하루씩 받는다({spec['service']} · {first}~{last})")
        table = None
        for action in spec["actions"]:
            got = self._table(spec, action, first, last)
            table = got if table is None else merged(table, got, spec["key"], action)
        if spec.get("melt"):
            table = melted(table, spec["melt"])
        keep = spec.get("keep", {})
        rows, stray = [], []
        for row in table["rows"]:
            if any(row.get(c) != v for c, v in keep.items()):
                continue
            day = day_of(row.get(column, "")) if column else first
            if day and first <= day <= last:
                rows.append({**row, "_day": day})
            else:
                stray.append(row)
        return {"columns": table["columns"], "types": table["types"], "rows": rows, "stray": stray}

    def _table(self, spec: dict, action: str, first: str, last: str) -> dict:
        """동작 하나로 받은 표 ``{"columns", "types", "rows"}`` — 답에 그 표가 없으면 ``QmError``."""
        fmt = DAY_FORMATS[spec["dates"].get("format", "yyyymmdd")]
        params = {**spec.get("fixed", {}),
                  spec["dates"]["from"]: _day_as(first, fmt), spec["dates"]["to"]: _day_as(last, fmt)}
        service = f"{spec['service']}&{action}=1"
        got = self.call(service, params)
        table = got["datasets"].get(spec["dataset"])
        if table is None:
            raise QmError(f"답에 표 {spec['dataset']} 가 없다({service}) — 온 표: {', '.join(got['datasets']) or '없음'}")
        return {"columns": table["columns"], "types": table["types"], "rows": table["rows"],
                "names": got["datasets"].get(spec.get("melt", {}).get("names", ""), {}).get("rows", [])}


ITEM_COLUMN = re.compile(r"^([A-Z0-9]{8})_(\w+)$")   # 넓은 꼴 화면의 항목 열 「<항목 코드 8 자>_<값 종류>」 — G6P4N080_CERT_VAL
ITEM_CD, ITEM_NM = "ITEM_CD", "ITEM_NM"              # 펼친 표에 더하는 열 — 항목 코드 · 항목 이름


def melted(table: dict, melt: dict) -> dict:
    """항목마다 값 종류 열을 늘어놓은 넓은 표 → 「줄 × 항목」 한 줄씩의 긴 표. 열은 항목 열이 아닌 열 · ``ITEM_CD`` · ``ITEM_NM`` · ``melt.fields``
    차례다(서버가 낸 항목이 늘어도 열은 같다). 값이 하나도 없는 항목은 줄을 안 낸다. 이름은 같은 답의 ``melt.names`` 표(항목 코드 →
    이름)에서 붙이고, 없으면 빈 칸이다. ``melt.fields`` 밖의 값 종류가 값을 들고 오면 ``QmError`` — 버리면 그 값이 조용히 사라진다."""
    fields = melt["fields"]
    plain = [c for c in table["columns"] if not ITEM_COLUMN.match(c)]
    kinds = dict(zip(table["columns"], table["types"]))
    names = {r.get(melt.get("code", "INSPT_ITEM_CD")): r.get(melt.get("name", "INSPT_ITEM_NM")) for r in table.get("names", [])}
    rows = []
    for row in table["rows"]:
        items: dict[str, dict] = {}
        for col, value in row.items():
            m = ITEM_COLUMN.match(col)
            if not m or not (value or "").strip():
                continue
            if m.group(2) not in fields:
                raise QmError(f"항목 열 {col} 가 값({value!r})을 들었는데 원장 정의의 melt.fields 에 {m.group(2)} 가 없다 — 정의에 더한다")
            items.setdefault(m.group(1), {})[m.group(2)] = value
        base = {c: row.get(c) for c in plain}
        rows += [{**base, ITEM_CD: code, ITEM_NM: names.get(code), **vals} for code, vals in sorted(items.items())]
    numeric = {m.group(2) for c, t in kinds.items() if (m := ITEM_COLUMN.match(c)) and t.lower() in ("int", "float", "bigdecimal", "decimal")}
    field_types = ["float" if f in numeric else "string" for f in fields]   # 한 항목이라도 수 꼴이면 그 값 종류 열은 수다
    return {"columns": [*plain, ITEM_CD, ITEM_NM, *fields], "types": [kinds[c] for c in plain] + ["string", "string", *field_types], "rows": rows}


def merged(table: dict, more: dict, key: list, action: str) -> dict:
    """같은 줄을 다른 열로 채운 두 표를 하나로 — 열은 ``table`` 의 차례 뒤에 ``more`` 에만 있는 열을 잇고, 줄은 ``key`` 로 맞춰 빈 칸만
    채운다. 한 표 안에 key 가 같은 줄이 있거나, 두 표의 줄 묶음이 다르거나, 같은 칸의 값이 어긋나면 ``QmError`` — 동작끼리 같은 줄을 낸다는 잰 사실이 무너졌다."""
    cols = table["columns"] + [c for c in more["columns"] if c not in table["columns"]]
    types = table["types"] + [t for c, t in zip(more["columns"], more["types"]) if c not in table["columns"]]
    by_key = {tuple(r.get(k) for k in key): dict(r) for r in table["rows"]}
    theirs = {tuple(r.get(k) for k in key): r for r in more["rows"]}
    if len(by_key) != len(table["rows"]) or len(theirs) != len(more["rows"]):
        raise QmError(f"동작 {action} 을 합치는데 key {key} 가 같은 줄이 둘 넘게 있다 — 합치면 줄이 사라진다. 원장 정의의 key 를 다시 잰다")
    if by_key.keys() != theirs.keys():
        raise QmError(f"동작 {action} 의 줄이 앞 동작의 줄과 다르다({len(theirs)} 줄 · {len(by_key)} 줄) — 원장 정의의 actions 를 다시 잰다")
    for k, row in theirs.items():
        mine = by_key[k]
        for c, v in row.items():
            if not (v or "").strip():
                continue
            if (mine.get(c) or "").strip() and mine[c] != v:
                raise QmError(f"동작 {action} 이 {k} 의 {c} 를 앞 동작과 다르게 낸다({mine[c]!r} · {v!r}) — 원장 정의의 actions 를 다시 잰다")
            mine[c] = v
    return {"columns": cols, "types": types, "rows": list(by_key.values())}


def _day_as(day: str, fmt: str) -> str:
    """``YYYYMMDD`` → 화면이 넣는 꼴."""
    return f"{day[:4]}-{day[4:6]}-{day[6:]}" if fmt == "%Y-%m-%d" else day
