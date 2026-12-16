"""내화물 품질관리(QM · qm.poscochemtech.com) 조회 손 — **읽기 전용**.

품질관리 앱은 XPlatform 화면이 `xplatform.do?ServiceName=...` 에 POST 하나를 보내고 XML 표를 받는다.
요청 꼴은 2026-12-04 사용자가 화면에서 한 번 조회한 것을 녹화(pktmon)해 그대로 따랐다.

- 세션: EP 세션 파일의 쿠키로 SSO 넘김 칸을 받아 → `/IspJsp/index.jsp` 실행 페이지의 SSO 토큰 →
  앱 정의(`IspMEQM.xadl`)가 `MEQM` 쿠키를 세움 → `m000000000-service&sso=1` 사용자 확인.
  내화물 MES 손(스킬 refractory-mes-data 의 mes.py)의 세션 바탕을 빌려 쓴다.
- 실행기는 쿠키 값(`__smVisitorID` · `MEQM` · `HttpOnly`)을 본문 Parameters 에도 싣는다 — 그대로 따른다.
- **보내는 호출은 `&sso=1` · `&init=1` · `&find*=1` 만 허용한다**(코드에서 막는다). 저장 · 삭제 호출은 보내지 않는다.
- 세션 토큰 · 쿠키는 결과 파일에 남기지 않는다.
"""
from __future__ import annotations

import http.cookiejar
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# MES 손 = 저장소 안 사본(vendor/refractory_mes_20261211 — 2026-12-14 사용자 결정 (가): 스킬 설치와 상관없이 돌고 판을 고정).
# 사본이 싣는 EP 세션 손(ep_session · ep_command · data_root)은 ep-login 스킬 자리에서 싣는다 — 회사 스킬과 함께 쓰는 손이다.
MES_SKILL = Path(__file__).resolve().parent / "vendor" / "refractory_mes_20261211"
import os as _os  # 꾸러미(오프라인 설치)는 FUTUREM_SKILLS 로 스킬 자리를 준다(2026-12-16)
EP_LOGIN = Path(_os.environ.get("FUTUREM_SKILLS") or Path.home() / ".claude" / "skills") / "ep-login" / "scripts"
for _p in (MES_SKILL, EP_LOGIN):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
try:
    import mes  # noqa: E402  — 세션 바탕 · XML 꼴 · 응답 풀기
except ImportError as _exc:  # ep-login 스킬이 없거나 판이 바뀌어 이름이 없다 — 데이터를 틀리게 받지 않고 멈춘다
    raise ImportError(f"MES 손을 못 실었다({_exc}) — ep-login 스킬({EP_LOGIN})이 있는지 · 판이 바뀌었는지 확인") from None
_NEED = ("AppSession", "load_jar", "sso_fields", "session_path", "SessionExpired", "SSO_HANDOVER")
_missing = [n for n in _NEED if not hasattr(mes.ep_session, n)]
if _missing:
    raise ImportError(f"ep-login 스킬 판이 바뀌어 앱 손이 기대는 이름이 없다: {_missing} — 사본(vendor) 판과 맞는지 확인")

QM = "http://qm.poscochemtech.com"
LAUNCH_PAGE = QM + "/IspJsp/index.jsp"
APP_FILE = QM + "/IspApp/IspMEQM.xadl"
SERVICE = QM + "/xplatform.do?ServiceName="
MODULE = "MEQM"
SSO_DOMAIN = "swpsso.posco.net"
UA = mes.LAUNCHER_UA
READ_ONLY = re.compile(r"&(sso|init|find\w*)=1$")
SessionExpired = mes.SessionExpired


class QmError(RuntimeError):
    """품질관리 서버가 오류를 냈다(세션 문제 아님)."""


class Qm(mes.Mes):
    """품질관리 세션 하나 — `read(service, params, screen)` 만 있다."""
    FOLDER, COOKIE, ADDRESS = ".refractory-qm", MODULE, LAUNCH_PAGE

    def enter(self, form: dict) -> dict:
        req = urllib.request.Request(LAUNCH_PAGE, urllib.parse.urlencode(form).encode(),
                                     {"Content-Type": "application/x-www-form-urlencoded"})
        page = mes.decoded(self.agent_opener(mes.BROWSER_UA, self.jar).open(req, timeout=60).read())
        tok = re.search(r'var v_ssoToken\s*=\s*"([^"]*)"', page)
        if not tok or not tok.group(1):
            raise SessionExpired("품질관리 실행 페이지에 SSO 토큰이 없다 — 사내 세션이 끊겼다")
        self.agent_opener(UA, self.jar).open(APP_FILE, timeout=60).read()
        got = self._send("m000000000-service&sso=1",
                         {"v_strSsoToken": urllib.parse.quote(tok.group(1), safe=""), "v_strDomainName": SSO_DOMAIN,
                          "v_strModule": MODULE, "v_strUserId": ""}, "IspMEQM.xadl")
        rows = got["datasets"].get("GDS_USERINFO", {}).get("rows") or []
        if not rows:
            raise SessionExpired(f"품질관리 사용자 확인 거절: {got['message'] or got['code']}")
        return rows[0]

    def _send(self, service: str, params: dict, ref: str) -> dict:
        if not READ_ONLY.search(service):
            raise ValueError(f"읽기 호출만 보낸다: {service}")
        ck = {c.name: c.value for c in self.jar}
        body = {k: ck[k] for k in ("__smVisitorID", MODULE) if k in ck}
        if MODULE in body:
            body["HttpOnly"] = ""
        body.update(params)
        req = urllib.request.Request(SERVICE + service, mes.request_xml(body, None).encode("utf-8"),
                                     {"Content-Type": "text/xml; charset=UTF-8", "Referer": QM + "/IspApp/" + ref,
                                      "User-Agent": UA})
        raw = self.agent_opener(UA, self.jar).open(req, timeout=900).read()
        return {"raw": raw, **mes.parse_answer(raw)}

    def alive(self) -> bool:
        """받아 둔 사용자 · MEQM 쿠키가 있나(서버에 묻지 않는다 — 죽었으면 조회 응답이 알린다)."""
        return bool(self.user) and any(c.name == MODULE for c in self.jar)

    def read(self, service: str, params: dict, screen: str) -> dict:
        """조회 하나. 반환 {raw(응답 바이트), code, message, params, datasets}. 세션이 죽었으면 한 번 다시 서고 재시도."""
        if not self.alive():
            self.login()
        got = self._send(service, params, f"MEQM/{screen}.xfdl")
        msg = str(got["message"] or "")
        if got["code"] not in ("0", 0) and ("SSO" in msg or "세션" in msg or "LOGIN" in msg.upper()):
            self.login()
            got = self._send(service, params, f"MEQM/{screen}.xfdl")
        if got["code"] not in ("0", 0):
            raise QmError(f"{service}: {got['code']} {got['message']}")
        return got

    def screen_file(self, screen: str) -> str:
        """화면 정의(.xfdl) — 로그인 없이 평문으로 받는다. 열 대응표를 짓는 데 쓴다."""
        return mes.decoded(self.agent_opener(UA, http.cookiejar.CookieJar())
                           .open(f"{QM}/IspApp/MEQM/{screen}.xfdl", timeout=60).read())
