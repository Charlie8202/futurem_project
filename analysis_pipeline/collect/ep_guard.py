"""수집용 EP 세션 — 사람의 평소 Edge EP 로그인만 빌린다(2026-12-11 사용자 결정).

- 회사 SSO 는 로그인 하나만 살린다. ep-login 의 로그인 창이 새로 로그인하면 사람의 EP 로그인(메일 · EP 포털 앱 띄우기)이 끊긴다.
  수집은 그 길을 쓰지 않는다 — 평소 Edge 가 디스크에 남긴 EP 쿠키를 빌려(`ep/ordinary_only.js`, ep-login 스킬의 평소 Edge 갈래)
  저장소 밖 `~/.futurem/ep_session_ordinary.json` 에 쓰고, 품질관리 · MES 손이 그 파일로 선다. 창 · 탭을 열지 않는다.
- 평소 Edge 쿠키로 안 서면 멈추고 알린다(`EpNotStanding` — 수집 종료 3). 사람이 평소 Edge 에서 EP 에 로그인한 뒤 다시 돌린다.
- 앱 쿠키(MEQM · MEPN)가 아직 살아 있으면 EP 쿠키를 다시 안 받는다(앱 손의 `alive`).
- 예외(2026-12-15 사용자 결정): 예약 실행(`daily.ps1` 이 `FUTUREM_EP_AUTOLOGIN=1` 을 둔다)에서 평소 Edge 쿠키로 안 서면
  ep-login 의 사람 없는 문(`ep_login.js <세션 파일> --unattended` — 통합 인증만 · 사람이 쳐야 하면 창 없이 4)으로 직접 세운다.
  그 로그인은 SSO 하나만 살려 사람의 평소 Edge EP 로그인을 끊는다 — 사용자가 감수하기로 했다. 손 실행 · 대화에서는 그대로 멈춘다.
"""
from __future__ import annotations

import datetime as dt
import os
import pathlib
import shutil
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
HELPER = HERE / "ep" / "ordinary_only.js"
SESSION_FILE = pathlib.Path.home() / ".futurem" / "ep_session_ordinary.json"
AUTO_FILE = pathlib.Path.home() / ".futurem" / "ep_session_auto.json"
LOGIN_JS = pathlib.Path(os.environ.get("FUTUREM_SKILLS") or pathlib.Path.home() / ".claude" / "skills") / "ep-login" / "scripts" / "ep_login.js"
AUTO_ENV = "FUTUREM_EP_AUTOLOGIN"
AUTO_LOG = pathlib.Path.home() / ".futurem" / "ep_autologin.log"


class EpNotStanding(RuntimeError):
    """평소 Edge 의 EP 로그인으로 못 섰다 — 사람이 평소 Edge 에서 EP 에 로그인해야 한다."""


def refresh() -> pathlib.Path:
    """평소 Edge 의 EP 쿠키로 수집용 세션 파일을 새로 짓는다. 못 서면 EpNotStanding.
    이 실행에서 이미 자동 로그인으로 섰으면 그 세션을 그대로 준다(평소 Edge 옛 쿠키로 되돌아가지 않는다 · 12-17)."""
    if _AUTO_DONE:
        return _AUTO_DONE[0]
    node = os.environ.get("FUTUREM_NODE") or shutil.which("node")
    if not node:
        raise EpNotStanding("node 가 없다 — 평소 Edge 쿠키를 읽을 수 없다")
    done = subprocess.run([node, str(HELPER), str(SESSION_FILE)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180)
    if done.returncode != 0:
        why = (done.stderr.strip().splitlines() or ["까닭 없음"])[-1]
        if os.environ.get(AUTO_ENV) == "1":
            return auto_session(why)
        raise EpNotStanding(f"{why} — 평소 Edge 에서 EP 에 로그인한 뒤 다시 돌린다(로그인 창으로 넘어가지 않는다)")
    return SESSION_FILE


LOGIN_EDGE_MARK = ("--remote-debugging-port=", "ep-login")   # 로그인용 Edge 의 명령줄 표식(둘 다 들어야 한다) — 평소 Edge 는 안 든다


def close_login_edge() -> int:
    """ep-login 로그인용 Edge(포트 9222 · ep-login 프로필)만 닫는다 — 평소 Edge 는 건드리지 않는다. 반환 = 닫은 루트 프로세스 수.
    12-21: 자동 로그인 뒤 그 Edge 가 4일 떠 있으며 가상 메모리 36GB 를 쥐어 run 이 MemoryError 로 죽었다. 세션은 파일로 남으니 닫아도 된다."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'msedge.exe' -and $_.CommandLine -and "
          "$_.CommandLine -match '--remote-debugging-port=' -and $_.CommandLine -match 'ep-login' -and "
          "$_.CommandLine -notmatch '--type=' } | ForEach-Object { $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60).stdout
        pids = [x.strip() for x in out.split() if x.strip().isdigit()]
        for pid in pids:
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True, timeout=60)
        return len(pids)
    except Exception:  # noqa: BLE001 — 못 닫아도 갱신은 이어 간다(메모리 확인이 따로 막는다)
        return 0


def auto_session(why: str) -> pathlib.Path:
    """예약 실행에서 평소 Edge 쿠키가 죽은 것이 드러났을 때(앱 · 메일이 거절) — 사람 없는 자동 로그인으로 세운 세션 파일.
    같은 실행 안에서 한 번 선 자동 세션은 다시 쓴다(로그인을 거듭하지 않는다)."""
    if _AUTO_DONE:
        return _AUTO_DONE[0]
    node = os.environ.get("FUTUREM_NODE") or shutil.which("node")
    if not node:
        raise EpNotStanding("node 가 없다 — 자동 로그인을 띄울 수 없다")
    _AUTO_DONE.append(auto_login(node, why))
    return _AUTO_DONE[0]


_AUTO_DONE: list = []


def auto_login(node: str, ordinary_why: str) -> pathlib.Path:
    """예약 실행만 — ep-login 의 사람 없는 문으로 세션을 세운다(통합 인증만). 못 서면 EpNotStanding(종료 3)."""
    # 12-22: 「domino」 를 함께 줘야 손이 메일 서버(Domino)까지 서나를 잰다 — 빼면 Edge 에 못 붙을 때 메일 서버가 이미 거절한
    # 남은 세션 파일을 「아직 산다」로 내줘, 메일이 세션 끊김으로 멈췄다(12-22 실패 메일 못 보냄)
    done = subprocess.run([node, str(LOGIN_JS), str(AUTO_FILE), "domino", "--unattended"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    AUTO_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(AUTO_LOG, "a", encoding="utf-8") as fo:
        fo.write(f"\n===== {dt.datetime.now():%Y-%m-%d %H:%M:%S} 평소 Edge 안 섬({ordinary_why}) → --unattended 종료 {done.returncode}\n"
                 f"{done.stderr.strip()}\n{done.stdout.strip()}\n")
    if done.returncode != 0:
        why = (done.stderr.strip().splitlines() or ["까닭 없음"])[-1]
        raise EpNotStanding(f"평소 Edge 안 섬({ordinary_why}) · 자동 로그인(--unattended)도 안 섬(종료 {done.returncode}: {why}) — "
                            "사람이 EP 에 로그인한 뒤 다시 돌린다")
    path = pathlib.Path((done.stdout.strip().splitlines() or [str(AUTO_FILE)])[-1])
    n = close_login_edge()   # 12-21 — 세션 파일을 받았으니 로그인용 Edge 는 닫는다
    with open(AUTO_LOG, "a", encoding="utf-8") as fo:
        fo.write(f"로그인용 Edge 닫음 {n}\n")
    return path if path.exists() else AUTO_FILE


def stand(app) -> None:
    """앱 손(qm_client.Qm · MesReader 안의 mes.Mes)을 세운다 — 앱 쿠키가 살아 있으면 그대로, 아니면 평소 Edge 쿠키로 새로."""
    bind(app)
    if not app.alive():
        app.login()


def bind(app):
    """앱 손이 스스로 다시 설 때(세션이 죽은 조회 뒤 등)도 평소 Edge 쿠키만 쓰게 묶는다 — login 앞에 refresh 를 끼운다.
    평소 Edge 쿠키로 안 서면 EpNotStanding 이 수집을 멈춘다(로그인 창으로 넘어가지 않는다)."""
    plain = app.login

    def login():
        app.ep_file = refresh()
        try:
            return plain()
        except EpNotStanding:
            raise
        except Exception as exc:  # noqa: BLE001
            why = f"평소 Edge 의 EP 쿠키는 있으나 앱이 안 선다({type(exc).__name__}: {str(exc)[:160]})"
            # 12-17 시험: EP 로그아웃 뒤에도 평소 Edge 디스크에 옛 쿠키가 남아 refresh() 는 서고 앱만 거절한다 —
            # 그때도 예약 실행이면 사람 없는 자동 로그인으로 넘어간다(전엔 refresh 가 실패할 때만 넘어가 이 경우를 놓쳤다).
            if os.environ.get(AUTO_ENV) != "1":
                raise EpNotStanding(why + " — 평소 Edge 에서 EP 에 다시 로그인한 뒤 돌린다") from None
            app.ep_file = auto_session(why)
            try:
                return plain()
            except Exception as exc2:  # noqa: BLE001
                raise EpNotStanding(f"자동 로그인 뒤에도 앱이 안 선다({type(exc2).__name__}: {str(exc2)[:160]})") from None
    app.login = login
    return app
