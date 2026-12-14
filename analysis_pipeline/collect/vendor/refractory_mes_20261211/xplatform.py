"""XPlatform 의 꼴 — 투비소프트 XPlatform 9.2 앱(내화물 MES · 품질관리)이 서버와 주고받는 본문과, 화면 파일(.xfdl)이 서버를 부르는 자리.
망에 닿지 않는다.

부르는 꼴::

    body = request_xml({"v_dFrom": "20261201"}, {"ds_B": {"columns": [...], "rows": [...]}}, session=("MEPN", "JSESSIONID"))
    got = parse_answer(raw)          # {"code", "message", "params", "datasets": {이름: {"columns", "types", "rows"}}}
    ok(got)                          # 서버가 받아들였나
    calls = calls_of(screen_text)    # 화면 파일의 서버 호출 — 서비스 · 동작 · 조건 · 보내는 표 · 받는 표 · 읽기냐 쓰기냐

두 앱은 같은 실행기를 쓴다 — 본문 꼴 · 줄 상태 · 응답 꼴이 같고, 화면 파일이 서버를 부르는 함수만 다르다(MES 는 공통 함수
``gfn_Transaction``, 품질관리는 실행기의 ``transaction``). 앱마다 다른 것(주소 · 세션 칸)은 부르는 손이 든다.
"""

from __future__ import annotations

import html
import re
from xml.sax.saxutils import escape, quoteattr

ROW_TYPES = ("insert", "update", "delete")          # 보내는 표의 줄 상태 — 실행기가 짓는 낱말 그대로


class BadTable(ValueError):
    """보내는 표의 꼴이 틀렸다 — 부르는 손이 제 인자 오류로 옮긴다."""


# ── 요청 · 응답의 꼴 ─────────────────────────────────────────────────────
def columns_of(table: dict) -> list:
    """보내는 표의 열 ``[{id, type, size}]`` — ``columns`` 를 주면 그 차례(이름만 준 열은 STRING · 256), 아니면 줄에 나온 차례(``_type`` ·
    ``_org`` 는 뺀다)."""
    given = table.get("columns") or []
    if not given:
        for row in table.get("rows", []):
            given += [k for k in row if not k.startswith("_") and k not in given]
    return [{"type": "STRING", "size": 256, **(c if isinstance(c, dict) else {"id": c})} for c in given]


def dataset_xml(name: str, table: dict) -> str:
    """보내는 표 하나 → ``<Dataset>`` — 줄의 ``_type`` 이 줄 상태, 고친 줄의 ``_org`` 가 고치기 전 값(``<OrgRow>``)이다."""
    columns = columns_of(table)
    head = "".join(f'<Column id={quoteattr(c["id"])} type={quoteattr(c["type"])} size={quoteattr(str(c["size"]))}/>' for c in columns)
    cols = [c["id"] for c in columns]
    rows = []
    for row in table.get("rows", []):
        kind = row.get("_type", "")
        if kind and kind not in ROW_TYPES:
            raise BadTable(f"{name} 의 줄 상태 {kind!r} — {' · '.join(ROW_TYPES)} 가운데 하나다")
        cells = "".join(f"<Col id={quoteattr(c)}>{escape(str(row[c]))}</Col>" for c in cols if c in row and row[c] is not None)
        org = row.get("_org")
        if org:
            cells += "<OrgRow>" + "".join(f"<Col id={quoteattr(c)}>{escape(str(org[c]))}</Col>" for c in cols if c in org) + "</OrgRow>"
        rows.append(f"<Row{' type=' + quoteattr(kind) if kind else ''}>{cells}</Row>")
    return f"<Dataset id={quoteattr(name)}><ColumnInfo>{head}</ColumnInfo><Rows>{''.join(rows)}</Rows></Dataset>"


def request_xml(params: dict, tables: dict | None = None, session: tuple = ()) -> str:
    """요청 본문 — 실행기처럼 세션 칸(``session`` 의 이름마다 빈 값)을 앞에 두고 조건을 잇고, 보내는 표를 그 뒤에. 세션 칸은 앱이 정한다 —
    실행기가 쿠키 이름을 본문 앞에 싣는 앱(MES)만 준다."""
    p = dict.fromkeys(session, "")
    p.update(params)
    body = "".join(f'<Parameter id={quoteattr(k)} type="STRING">{escape(str(v))}</Parameter>' for k, v in p.items())
    sets = "".join(dataset_xml(n, t) for n, t in (tables or {}).items())
    return f'<?xml version="1.0" encoding="utf-8"?>\n<Root><Parameters>{body}</Parameters>{sets}</Root>\n'


def decoded(raw: bytes) -> str:
    """응답 글 — UTF-8 로 풀고, 깨진 글자가 나오면 cp949 로 한 번 더."""
    text = raw.decode("utf-8", "replace")
    return raw.decode("cp949", "replace") if "�" in text else text


def ok(got: dict) -> bool:
    """서버가 받아들였나 — XPlatform 의 ``ErrorCode`` 는 0 이상이 받아들임 · 음수가 거절이다. 칸이 없거나 수가 아니면 거절로 본다."""
    try:
        return int(got["code"]) >= 0
    except (TypeError, ValueError):
        return False


def _cells(xml: str) -> dict:
    """``<Col id=…>값</Col>`` 들 → {열: 값} — 값의 엔티티는 푼다."""
    return {k: html.unescape(v) for k, v in re.findall(r'<Col id="([^"]+)">([^<]*)</Col>', xml)}


def parameters(text: str) -> dict:
    """본문의 ``<Parameter>`` 들 → {이름: 값} — 요청이든 응답이든."""
    return {k: html.unescape(v) for k, v in re.findall(r'<Parameter id="([^"]+)"[^>]*>([^<]*)</Parameter>', text)}


def request_tables(text: str) -> dict:
    """본문의 표 → ``call --dataset`` 이 받는 꼴 ``{이름: {"columns": [{id, type, size}], "rows"}}`` — 줄 상태는 ``_type``, 고치기 전 값은
    ``_org``. 요청이든 응답이든 이 하나로 푼다."""
    out = {}
    for name, inner in re.findall(r'<Dataset id="([^"]+)"[^>]*>(.*?)</Dataset>', text, re.S):
        cols = [dict(re.findall(r'(\w+)="([^"]*)"', c)) for c in re.findall(r"<Column\s+([^>]*)/?>", inner)]
        rows = []
        for attrs, r in re.findall(r"<Row(?=[\s>])([^>]*)>(.*?)</Row>", inner, re.S):
            org = re.search(r"<OrgRow>(.*?)</OrgRow>", r, re.S)
            row = _cells(re.sub(r"<OrgRow>.*?</OrgRow>", "", r, flags=re.S))
            kind = re.search(r'type="(\w+)"', attrs)
            if kind:
                row["_type"] = kind.group(1)
            if org:
                row["_org"] = _cells(org.group(1))
            rows.append(row)
        out[name] = {"columns": [{"id": c.get("id"), "type": c.get("type", "STRING"), "size": c.get("size", "256")} for c in cols], "rows": rows}
    return out


def parse_answer(raw: bytes) -> dict:
    """응답 XML → ``{"code", "message", "params", "datasets": {이름: {"columns": [열 이름], "types": [열 꼴], "rows"}}}`` — 줄은 값만 든다.
    서버는 빈 칸을 줄에서 빼고 보낸다 — 열 목록은 ``columns`` 가 든다."""
    text = decoded(raw)
    params = parameters(text)
    sets = {name: {"columns": [c["id"] for c in t["columns"]], "types": [c["type"] for c in t["columns"]],
                   "rows": [{k: v for k, v in r.items() if not k.startswith("_")} for r in t["rows"]]}
            for name, t in request_tables(text).items()}
    return {"code": params.pop("ErrorCode", None), "message": params.pop("ErrorMsg", None), "params": params, "datasets": sets}


# ── 화면 파일 ────────────────────────────────────────────────────────────
CALL_START = re.compile(r"(?<![\w.])(?:gfn_Transaction|transaction)\s*\(")   # MES 는 공통 함수, 품질관리는 실행기 함수를 바로 부른다 — 「this.transaction」 · 「fn_transaction」 같은 다른 이름은 안 센다
FUNCTION = re.compile(r"function\s+(\w+)\s*\(")
SERVICE_IN = re.compile(r"ServiceName=([\w-]+?)-service(?:&(\w+)=1)?")
ASSIGNED_ACTION = re.compile(r"&(\w+)=1")
ASKS = re.compile(r"gfn_Confirm\w*\s*\(|\bconfirm\s*\(")
READ_ID = re.compile(r"(?:Isp\w*|[A-Za-z0-9]+_)(Init|Search|Find|Lov|Rel|Now|Qty|Chk)\w*$", re.I)   # 조회 꼴의 호출 이름 — MES 는 「Isp…」, 품질관리는 「<화면>_」 바로 뒤에 조회 낱말(「fn_UpdateQty」는 쓰기다)
READ_ACTION = re.compile(r"^(init|find|search)\w*$", re.I)   # 조회 동작 낱말 — 저장 · 삭제 · 전송은 이 꼴이 아니다. 이 꼴이 아닌 읽기는 화면 파일의 가름(calls_of)으로만 선다
WRITE_ACTION = re.compile(r"save|ins|upd|del|cncl|cancel|cncle|proc|send|cnfm|reg|appl|clos|make|add|repeat", re.I)   # 쓰기 낱말


def _args_of(text: str, start: int) -> tuple[list, int]:
    """호출(``CALL_START``) 뒤의 인자 — 괄호 · 따옴표를 따라 가장 바깥 쉼표로 가르고, 줄 주석은 건너뛴다. (인자 글 목록, 닫는 괄호 자리)."""
    depth, quote, cur, out, i = 0, "", [], [], start
    while i < len(text):
        ch = text[i]
        if quote:
            cur.append(ch)
            if ch == "\\":
                cur.append(text[i + 1]); i += 1
            elif ch == quote:
                quote = ""
        elif ch == "/" and text.startswith("//", i):   # 인자 곁의 줄 주석 — 안의 따옴표가 글자를 열어 뒤를 다 삼킨다
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        elif ch in "\"'":
            quote = ch; cur.append(ch)
        elif ch in "([{":
            depth += 1; cur.append(ch)
        elif ch in ")]}":
            if depth == 0:
                out.append("".join(cur).strip()); return out, i
            depth -= 1; cur.append(ch)
        elif ch == "," and depth == 0:
            out.append("".join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    return out, i


def _strings(expr: str) -> str:
    """인자 식의 글자 조각만 이어 붙인다 — 변수는 「{이름}」 으로 남긴다."""
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|([A-Za-z_][\w.]*(?:\([^()]*\))?)', expr)
    return "".join(a or b or ("{" + c + "}" if c and c != "gfn_Trim" else "") for a, b, c in parts)


def _pairs(expr: str, sep: str = "=") -> list:
    """「a=b:U c=d」 꼴 → [(a, b, 꼬리)] — 표 이름 짝."""
    out = []
    for item in _strings(expr).split():
        if sep in item:
            left, right = item.split(sep, 1)
            name, _, tail = right.partition(":")
            out.append((left, name, tail))
    return out


def _conditions(expr: str) -> list:
    """조건 식 → [{"name", "value"}] — 값은 글자면 그대로, 변수면 「{식}」."""
    flat = re.sub(r"\s+", " ", expr)
    out = []
    for m in re.finditer(r'"\s*([A-Za-z_]\w*)\s*=\s*"\s*\+\s*([^+]+?)(?=\s*\+\s*"|\s*$)|"\s*([A-Za-z_]\w*)=([^" ]*)"?', flat):
        if m.group(1):
            out.append({"name": m.group(1), "value": "{" + m.group(2).strip() + "}"})
        elif m.group(3):
            out.append({"name": m.group(3), "value": m.group(4)})
    return out


def _is_write(call_id: str, actions: list, sent: list, sent_arg: str, asks: bool) -> bool:
    """쓰기냐 — 읽기로 보이는 것만 읽기다. 표를 싣거나(변수로 지은 것도) · 확인을 묻거나 · 호출 이름이 조회 꼴이 아니거나 · 동작
    이름에 쓰기 낱말이 들면 쓰기다. 쓰기를 읽기로 가르면 미리 보기 없이 운영 MES 에 들어가니, 모르면 쓰기 쪽으로 기운다."""
    if sent or asks or sent_arg.strip() not in ("", '""', "''"):
        return True
    return not READ_ID.match(call_id) or any(WRITE_ACTION.search(a) for a in actions)


def calls_of(text: str) -> list:
    """화면 파일의 서버 호출 전부 — 함수 · 호출 이름 · 서비스 · 동작 · 보내는 표 · 받는 표 · 조건 · 읽기냐 쓰기냐(``_is_write``).
    주석 줄은 뺀다. 서비스 주소를 변수로 지은 호출은 그 함수 안의 「&동작=1」 들을 다 댄다."""
    calls = []
    for m in CALL_START.finditer(text):
        line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        if line.strip().startswith("//"):
            continue
        args, _ = _args_of(text, m.end())
        if len(args) < 5:
            continue
        heads = list(FUNCTION.finditer(text, 0, m.start()))
        fn = heads[-1] if heads else None
        body = text[fn.start():m.start()] if fn else ""
        url = _strings(args[1])
        found = SERVICE_IN.search(url) or SERVICE_IN.search(body)
        service = found.group(1) if found else ""
        actions = [found.group(2)] if found and found.group(2) else sorted(set(ASSIGNED_ACTION.findall(body)))
        sent = _pairs(args[2])
        call_id = _strings(args[0])
        calls.append({
            "function": fn.group(1) if fn else "", "id": call_id, "service": service, "actions": actions,
            "sends": [{"server": a, "screen": b, "rows": t or "all"} for a, b, t in sent],
            "gets": [{"screen": a, "server": b} for a, b, _ in _pairs(args[3])],
            "params": _conditions(args[4]),
            "kind": "write" if _is_write(call_id, actions, sent, args[2], bool(ASKS.search(body))) else "read",
        })
    return calls


def find_call(text: str, service: str) -> dict | None:
    """「서비스&동작」 에 맞는 화면 호출 — 없으면 None."""
    svc, _, act = service.partition("&")
    svc, act = svc.removesuffix("-service"), act.removesuffix("=1")
    for c in calls_of(text):
        if c["service"] == svc and (not act or act in c["actions"]):
            return c
    return None
