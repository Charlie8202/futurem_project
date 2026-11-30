"""대시보드 접속 기록 — 접속 IP · 시각 · 연 메뉴를 CSV 에 덧붙인다 (2026-11-23).

streamlit 은 접속 로그를 남기지 않는다. 세션이 처음 열릴 때 「접속」 한 줄,
메뉴를 바꿀 때마다 「메뉴」 한 줄을 `logs/dashboard_access.log` 에 적는다(내용은 CSV).
확장자가 .csv 면 사내 Fasoo DRM 이 몇 분 안에 암호화해 앱이 다시 읽지 못한다
(2026-11-23 실측) — .log 는 걸리지 않아 .log 로 둔다.
파일은 .gitignore 대상이다(동료 IP 가 들어 있어 커밋하지 않는다).

- IP 는 `st.context.ip_address` — 이 PC 에서 localhost 로 열면 streamlit 이 None 을
  주므로 `localhost` 로 적는다.
- 기록 실패(파일 잠김 등)는 화면을 막지 않는다 — 조용히 건너뛴다.
- 2026-11-25 로그인 도입: 사번 · 이름 · 부서 · 접속구분 열을 더한다. 열이 바뀌어 새 파일
  `dashboard_access_v2.log` 에 적고, 읽을 때는 옛 파일(사번 없음)과 합친다.
"""
from __future__ import annotations

import csv
import threading
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_PATH = LOG_DIR / "dashboard_access_v2.log"
OLD_LOG_PATH = LOG_DIR / "dashboard_access.log"
FIELDS = ["시각", "IP", "세션", "이벤트", "메뉴", "사번", "이름", "부서", "접속구분", "브라우저"]
_LOCK = threading.Lock()


def client_ip() -> str:
    try:
        ip = st.context.ip_address
    except Exception:
        ip = None
    if not ip:
        return "localhost"
    ip = str(ip)
    # IPv6 서버 소켓이 받은 IPv4 접속은 ::ffff:a.b.c.d 로 온다 — 사내 IPv4 로 적는다
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    return "localhost" if ip in ("::1", "127.0.0.1") else ip


def _user_agent() -> str:
    try:
        return str(st.context.headers.get("User-Agent", ""))[:200]
    except Exception:
        return ""


def _append(row: dict) -> None:
    try:
        with _LOCK:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            new = not LOG_PATH.exists()
            # utf-8-sig: 첫 줄 BOM — 엑셀로 열어도 한글이 깨지지 않는다
            with LOG_PATH.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=FIELDS)
                if new:
                    w.writeheader()
                w.writerow(row)
    except Exception:
        pass


def log_visit(menu: str, user: dict | None = None) -> None:
    """매 rerun 에서 부른다. 세션 첫 실행 = 「접속」, 메뉴가 바뀌면 = 「메뉴」. user = 로그인한 사람(없으면 빈칸)."""
    ss = st.session_state
    first = "_acc_sid" not in ss
    if first:
        ss["_acc_sid"] = uuid.uuid4().hex[:8]
    who = (user or {}).get("사번", "")
    if not first and ss.get("_acc_menu") == menu and ss.get("_acc_who") == who:
        return
    ss["_acc_menu"], ss["_acc_who"] = menu, who
    _append({
        "시각": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "IP": client_ip(),
        "세션": ss["_acc_sid"],
        "이벤트": "접속" if first else "메뉴",
        "메뉴": menu,
        "사번": who,
        "이름": (user or {}).get("이름", ""),
        "부서": (user or {}).get("부서", ""),
        "접속구분": (user or {}).get("접속구분", ""),
        "브라우저": _user_agent() if first else "",
    })


def _read_one(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=FIELDS)
    try:
        if path.read_bytes()[:16].find(b"DRMONE") >= 0:
            st.warning(f"접속 기록 파일 {path.name} 이 DRM 으로 암호화돼 읽을 수 없습니다.")
            return pd.DataFrame(columns=FIELDS)
        df = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
    except Exception:
        return pd.DataFrame(columns=FIELDS)
    for c in FIELDS:
        if c not in df:
            df[c] = ""
    df["IP"] = df["IP"].str.replace(r"^::ffff:", "", regex=True)
    return df[FIELDS]


def load_log() -> pd.DataFrame:
    """옛 기록(로그인 전, 사번 없음) + 새 기록을 시각순으로 합친다."""
    df = pd.concat([_read_one(OLD_LOG_PATH), _read_one(LOG_PATH)], ignore_index=True)
    return df.sort_values("시각", kind="stable").reset_index(drop=True) if not df.empty else df


def summarize(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(IP별 요약, 메뉴별 조회수)."""
    if df.empty:
        return (pd.DataFrame(columns=["IP", "방문(세션)", "메뉴 조회", "첫 방문", "마지막 방문"]),
                pd.DataFrame(columns=["메뉴", "조회수"]))
    by_ip = (df.groupby("IP")
             .agg(**{"방문(세션)": ("세션", "nunique"), "메뉴 조회": ("메뉴", "size"),
                     "첫 방문": ("시각", "min"), "마지막 방문": ("시각", "max")})
             .reset_index().sort_values("방문(세션)", ascending=False))
    by_menu = (df.groupby("메뉴").size().rename("조회수").reset_index()
               .sort_values("조회수", ascending=False))
    return by_ip, by_menu
