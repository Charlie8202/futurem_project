"""대시보드 로그인 · 권한 (2026-11-25 사용자 결정).

회사 SSO(EP 로그인)로 사람을 확인한다. 흐름
  ① 대시보드(8502)에 로그인 쿠키가 없으면 「EP 로그인」 버튼을 보인다
  ② 버튼 → 회사 SSO(redirectSMSP.jsp) → SSO 가 ssoToken 을 중계 서버(8503, sso_relay.py)로 POST
  ③ 중계 서버가 서버 쪽에서 isValidSSO.jsp 로 검증 → 사번·이름·부서를 받고 토큰은 버린다
  ④ 세션 id 를 HttpOnly 쿠키로 심고 대시보드로 돌려보낸다 → 대시보드가 쿠키로 사람을 안다

권한 (사용자 결정)
  - 관리자: config 의 admins (시작 220446). 관리자 메뉴에서 더할 수 있다
  - 열람: **EP 로그인하면 바로 열람**(2026-12-01 사용자 결정 — 관리자 승인 없음). 처음 로그인한 사람은 「승인」 으로
    등록되고 승인자 칸에 AUTO_APPROVER 를 남긴다. 예전에 「대기」 로 남은 사람도 다음 로그인 때 승인으로 바꾼다.
    「차단」 은 남긴다 — 관리자가 차단한 사번은 EP 로그인해도 못 본다(퇴사자 · 오접속 대비)
  - 이 PC(localhost) 접속: 로그인 없이 열람 권한(자동 승인). 관리자 메뉴는 이 PC 에서도 EP 로그인해야 열린다
  - 로그인 유지: 8시간

저장 — 저장소 밖이 아니라 프로젝트 `logs/` 아래(.gitignore). 동료 개인정보라 커밋하지 않는다.
  .json 은 사내 DRM 이 감싸지 않는다(.csv 는 감싼다 — 2026-11-23 실측).
  - logs/auth_users.json    {사번: {이름, 부서, 메일, 상태(승인|대기|차단), 관리자, 처음, 마지막, 승인자, 승인시각}}
  - logs/auth_sessions.json {세션id: {사번, 발급, 만료, IP}}
ssoToken 은 어디에도 남기지 않는다(회사 SSO 규약).
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
USERS_PATH = LOG_DIR / "auth_users.json"
SESSIONS_PATH = LOG_DIR / "auth_sessions.json"

COOKIE_NAME = "futurem_dash_sid"
SESSION_HOURS = 8
INITIAL_ADMINS = ["220446"]

# 검증 주소는 서버 설정에서만 짓는다 — 요청이 보낸 주소로 바깥 호출을 만들지 않는다(SSRF 금지)
SSO_DOMAIN = os.environ.get("SSO_DOMAIN", "swpsso.posco.net")
SSO_LOGIN_URL = os.environ.get("SSO_LOGIN_URL", f"http://{SSO_DOMAIN}/idms/U61/jsp/redirectSMSP.jsp")
SSO_VALIDATE_URL = os.environ.get("SSO_VALIDATE_URL", f"http://{SSO_DOMAIN}/idms/U61/jsp/isValidSSO.jsp")
SSO_COOKIE = os.environ.get("SSO_COOKIE", "SWP-H-SESSION-ID")      # sms.nonssl
SSO_TIMEOUT = float(os.environ.get("SSO_TIMEOUT", "5"))
EP_HOME = "http://swp.posco.net"

# 이 PC 의 사내 IP — 대시보드가 사람들에게 안내된 주소. 중계 서버도 같은 호스트에 선다
PUBLIC_HOST = os.environ.get("DASH_PUBLIC_HOST", "192.168.214.57")
DASH_PORT = int(os.environ.get("DASH_PORT", "8502"))
RELAY_PORT = int(os.environ.get("DASH_RELAY_PORT", "8503"))

STATUS_OK, STATUS_WAIT, STATUS_BLOCK = "승인", "대기", "차단"
AUTO_APPROVER = "자동(EP 로그인)"   # 승인자 칸 — 관리자 승인 없이 EP 로그인으로 열람(2026-12-01)
LOCAL_IPS = {"localhost", "127.0.0.1", "::1"}

_LOCK = threading.Lock()


# ── 파일 ───────────────────────────────────────────────────────────────
def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write(path: Path, data: dict) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_users() -> dict:
    with _LOCK:
        users = _read(USERS_PATH)
        changed = False
        for emp in INITIAL_ADMINS:                       # 시작 관리자는 늘 승인 · 관리자
            u = users.setdefault(emp, {"이름": "", "부서": "", "메일": "", "처음": "", "마지막": ""})
            if u.get("상태") != STATUS_OK or not u.get("관리자"):
                u["상태"], u["관리자"] = STATUS_OK, True
                changed = True
        if changed:
            _write(USERS_PATH, users)
        return users


def save_users(users: dict) -> None:
    with _LOCK:
        _write(USERS_PATH, users)


# ── SSO 검증 (중계 서버가 부른다) ─────────────────────────────────────
def _decode(v: str) -> str:
    v = urllib.parse.unquote(v or "").strip()
    if v.lower().startswith("cn="):                      # 부서명이 「cn=기술연구소 …」 꼴로 온다
        v = v[3:]
    return " ".join(v.split())


def validate_token(token: str) -> dict | None:
    """ssoToken → 사람 정보. 실패면 None. 토큰은 이 함수 밖으로 나가지 않는다."""
    if not token:
        return None
    if not token.endswith("="):
        token += "="
    req = urllib.request.Request(SSO_VALIDATE_URL, headers={"Cookie": f"{SSO_COOKIE}={token};"})
    try:
        with urllib.request.urlopen(req, timeout=SSO_TIMEOUT) as r:
            status, body = r.status, r.read().decode("utf-8", "replace").strip()
    except Exception:
        return None
    finally:
        token = ""
    parts = [p.strip() for p in body.replace(";", ",").split(",")]
    if status != 200 or len(parts) < 2 or "unauthenticated" in parts[0].lower() or "error" in parts[0].lower():
        return None
    emp = parts[1]
    if not emp or emp.lower() == "null":
        return None
    get = lambda i: _decode(parts[i]) if i < len(parts) and parts[i].lower() != "null" else ""
    return {"사번": emp, "로그인ID": get(0), "회사": get(7), "부서": get(4), "부서코드": get(5),
            "이름": get(8), "메일": get(9), "접속구분": get(10), "단말": get(15)}


def register_login(info: dict, ip: str) -> str:
    """검증된 사람을 사용자 표에 올리고 세션을 발급한다 → 세션 id."""
    emp = info["사번"]
    with _LOCK:
        users = _read(USERS_PATH)
        u = users.get(emp)
        if u is None:
            u = {"상태": STATUS_OK, "관리자": emp in INITIAL_ADMINS, "처음": _now(),
                 "승인자": AUTO_APPROVER, "승인시각": _now()}
            users[emp] = u
        elif u.get("상태") in (STATUS_WAIT, "", None):   # 예전 「대기」 → 승인. 「차단」 은 그대로 둔다
            u["상태"], u["승인자"], u["승인시각"] = STATUS_OK, AUTO_APPROVER, _now()
        for k in ("이름", "부서", "부서코드", "회사", "메일", "로그인ID"):
            if info.get(k):
                u[k] = info[k]
        u["마지막"] = _now()
        _write(USERS_PATH, users)

        sessions = _read(SESSIONS_PATH)
        now = datetime.now()
        sessions = {k: v for k, v in sessions.items()                  # 만료 세션 정리
                    if v.get("만료", "") > now.strftime("%Y-%m-%d %H:%M:%S")}
        sid = secrets.token_urlsafe(32)
        sessions[sid] = {"사번": emp, "발급": _now(), "IP": ip,
                         "만료": (now + timedelta(hours=SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")}
        _write(SESSIONS_PATH, sessions)
    return sid


# ── 대시보드가 부른다 ─────────────────────────────────────────────────
def session_user(sid: str | None) -> dict | None:
    """쿠키의 세션 id → {사번, 이름, 부서, 상태, 관리자, ...}. 없거나 만료면 None."""
    if not sid:
        return None
    s = _read(SESSIONS_PATH).get(sid)
    if not s or s.get("만료", "") <= _now():
        return None
    users = load_users()
    u = users.get(s["사번"])
    if not u:
        return None
    return {"사번": s["사번"], **u, "세션만료": s["만료"]}


def logout(sid: str | None) -> None:
    if not sid:
        return
    with _LOCK:
        sessions = _read(SESSIONS_PATH)
        if sessions.pop(sid, None) is not None:
            _write(SESSIONS_PATH, sessions)


def is_local(ip: str | None) -> bool:
    return (ip or "localhost") in LOCAL_IPS


def login_url(return_host: str | None = None) -> str:
    """「EP 로그인」 버튼이 여는 주소. 중계 서버로 돌아오게 한다.
    돌아갈 대시보드 호스트(사람이 연 주소)는 중계 서버 경로의 next 로 싣는다 — 허용 목록만 받는다."""
    relay = f"http://{PUBLIC_HOST}:{RELAY_PORT}/auth/sso/relay"
    if return_host:
        relay += "?" + urllib.parse.urlencode({"next": return_host})
    return f"{SSO_LOGIN_URL}?redir_url={urllib.parse.quote(relay, safe='')}"


def dashboard_url(host: str | None = None) -> str:
    return f"http://{allowed_host(host)}:{DASH_PORT}/"


def allowed_host(host: str | None) -> str:
    """돌아갈 호스트 — 이 PC 의 이름만 받는다(열린 리다이렉트 방지)."""
    h = (host or "").split(":")[0].strip().lower()
    ok = {PUBLIC_HOST.lower(), "localhost", "127.0.0.1"}
    return h if h in ok else PUBLIC_HOST


# ── 관리자 ────────────────────────────────────────────────────────────
def set_status(emp: str, status: str, by: str) -> None:
    with _LOCK:
        users = _read(USERS_PATH)
        if emp in users and emp not in INITIAL_ADMINS:
            users[emp]["상태"] = status
            users[emp]["승인자"], users[emp]["승인시각"] = by, _now()
            _write(USERS_PATH, users)


def set_admin(emp: str, value: bool, by: str) -> None:
    with _LOCK:
        users = _read(USERS_PATH)
        if emp in users and emp not in INITIAL_ADMINS:
            users[emp]["관리자"] = bool(value)
            if value:
                users[emp]["상태"] = STATUS_OK
            users[emp]["승인자"], users[emp]["승인시각"] = by, _now()
            _write(USERS_PATH, users)


def add_user(emp: str, by: str) -> None:
    """로그인 전에 사번을 미리 승인해 둔다(이름·부서는 첫 로그인 때 채워진다)."""
    emp = emp.strip()
    if not emp.isdigit():
        return
    with _LOCK:
        users = _read(USERS_PATH)
        u = users.setdefault(emp, {"이름": "", "부서": "", "메일": "", "관리자": False, "처음": "", "마지막": ""})
        u["상태"], u["승인자"], u["승인시각"] = STATUS_OK, by, _now()
        _write(USERS_PATH, users)
