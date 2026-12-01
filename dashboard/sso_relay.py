"""SSO 중계 서버 (8503) — 회사 SSO 가 POST 로 보내는 ssoToken 을 받아 검증하고 대시보드로 돌려보낸다.

Streamlit 은 POST 를 받지 못해 이 작은 서버를 곁에 둔다. 사람이 이 주소를 직접 열 일은 없다.
- POST/GET /auth/sso/relay : ssoToken 검증 → 세션 쿠키(HttpOnly · SameSite=Lax · 8시간) → 대시보드로 302
- GET  /auth/logout        : 세션 지우고 대시보드로
- GET  /                   : 대시보드로 가는 안내
쿠키는 호스트에 붙는다(포트 무관) — 8503 에서 심은 쿠키를 8502 의 대시보드가 같은 호스트로 읽는다.
ssoToken 은 로그 · 화면 · 파일에 남기지 않는다. 기본 접근 로그도 끈다(쿼리에 토큰이 실릴 수 있다).

실행: python dashboard/sso_relay.py  (run_dashboard.ps1 이 대시보드와 함께 띄운다)
"""
from __future__ import annotations

import html
import http.server
import socketserver
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access_log  # noqa: E402
import auth  # noqa: E402

TOKEN_KEYS = ("ssoToken", "ssotoken", "SSOTOKEN")


def _page(title: str, body: str, refresh: str | None = None) -> bytes:
    meta = f"<meta http-equiv='refresh' content='0;url={html.escape(refresh)}'>" if refresh else ""
    return (f"<!doctype html><html lang='ko'><meta charset='utf-8'>{meta}<title>{html.escape(title)}</title>"
            "<body style=\"font-family:'맑은 고딕',sans-serif;max-width:640px;margin:60px auto;line-height:1.7\">"
            f"<h3>{html.escape(title)}</h3>{body}</body></html>").encode("utf-8")


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "dash-sso-relay"

    def log_message(self, fmt, *args):
        pass

    def _client_ip(self) -> str:
        ip = self.client_address[0]
        if ip.startswith("::ffff:"):
            ip = ip[7:]
        return "localhost" if ip in ("127.0.0.1", "::1") else ip

    def _send(self, code: int, body: bytes, headers: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _sid_cookie(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == auth.COOKIE_NAME:
                return v
        return None

    def _relay(self, params: dict, next_host: str | None):
        token = next((params.get(k) for k in TOKEN_KEYS if params.get(k)), "")
        target = auth.dashboard_url(next_host)
        if not token:
            self._send(200, _page("EP 로그인이 필요합니다",
                                  "<p>EP 에 로그인되어 있지 않아 확인하지 못했습니다.</p>"
                                  f"<p>① <a href='{auth.EP_HOME}' target='_blank'>EP 에 로그인</a>한 뒤 "
                                  f"② <a href='{html.escape(target)}'>대시보드</a>에서 「EP 로그인」을 다시 누르세요.</p>"))
            return
        info = auth.validate_token(token)
        token = ""
        params.clear()
        if not info:
            # 회사 SSO 는 브라우저가 가진 EP 쿠키(SWP-H-SESSION-ID)를 그대로 토큰으로 넘긴다. 그 브라우저의 EP 로그인이
            # 만료됐거나 다른 곳의 로그인으로 끊겼으면 토큰은 오지만 검증이 안 된다(2026-11-25 크롬에서 실측)
            self._send(200, _page("EP 로그인이 만료되었습니다",
                                  f"<p>이 브라우저에서 <a href='{auth.EP_HOME}' target='_blank'>EP</a> 에 다시 로그인한 뒤 "
                                  "「다시 시도」를 눌러 주세요.</p>"
                                  "<p style='color:#666;font-size:90%'>EP 는 한 곳에서만 로그인이 유지됩니다. 다른 브라우저나 PC 에서 "
                                  "로그인하면 이 브라우저의 로그인이 끊깁니다. 로그인 직후에는 잠시 늦을 수도 있습니다.</p>"
                                  f"<p><a href='{html.escape(auth.login_url(next_host))}'>다시 시도</a> · "
                                  f"<a href='{html.escape(target)}'>대시보드로</a></p>"))
            return
        sid = auth.register_login(info, self._client_ip())
        access_log.log_login(info, self._client_ip())   # 접속 기록 「로그인」(2026-12-01) — 실패해도 로그인은 막지 않는다
        cookie = (f"{auth.COOKIE_NAME}={sid}; Path=/; HttpOnly; SameSite=Lax; "
                  f"Max-Age={auth.SESSION_HOURS * 3600}")
        self._send(302, _page("대시보드로 이동합니다", f"<p><a href='{html.escape(target)}'>대시보드</a></p>", target),
                   {"Location": target, "Set-Cookie": cookie})

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/auth/sso/relay":
            nxt = q.pop("next", None)
            self._relay(q, nxt)
            return
        if u.path == "/auth/logout":
            auth.logout(self._sid_cookie())
            target = auth.dashboard_url(q.get("next"))
            self._send(302, _page("로그아웃했습니다", f"<p><a href='{html.escape(target)}'>대시보드</a></p>", target),
                       {"Location": target, "Set-Cookie": f"{auth.COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"})
            return
        target = auth.dashboard_url(self.headers.get("Host"))
        self._send(200, _page("대시보드 로그인 중계 서버", f"<p>이 주소는 직접 열지 않습니다. <a href='{html.escape(target)}'>대시보드로 가기</a></p>"))

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        if n > 16384:
            self._send(413, _page("요청이 너무 큽니다", ""))
            return
        raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        params = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        raw = ""
        if u.path == "/auth/sso/relay":
            nxt = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}.get("next")
            self._relay(params, nxt)
            return
        self._send(404, _page("없는 경로", ""))


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    print(f"SSO relay on 0.0.0.0:{auth.RELAY_PORT}", flush=True)
    Server(("0.0.0.0", auth.RELAY_PORT), Handler).serve_forever()
