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
- 2026-12-01 (사용자 결정)
  · 화면 시험(Streamlit AppTest)이 남긴 기록은 `dashboard_access_test.log` 로 옮겼다(618행 — IP 가 MagicMock · 사번 000000).
    통계에서는 빼고 파일로만 남긴다. 시험 도구는 환경변수 DASH_ACCESS_LOG=off 로 기록을 끈다. 그래도 시험 기록 꼴이면
    본 기록이 아니라 시험 파일로 적는다(안전장치).
  · 이벤트 「로그인」 = EP 로그인 성공(중계 서버가 적는다). 「접속」 = 브라우저 세션 시작, 「메뉴」 = 메뉴 이동.
  · 주간(월요일 시작) · 월별 접속 통계 — period_stats.
"""
from __future__ import annotations

import csv
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_PATH = LOG_DIR / "dashboard_access_v2.log"
OLD_LOG_PATH = LOG_DIR / "dashboard_access.log"
TEST_LOG_PATH = LOG_DIR / "dashboard_access_test.log"   # 화면 시험 기록(통계 제외) — 2026-12-01
TEST_EMP = "000000"                                     # 시험 도구가 쓰는 가짜 관리자 사번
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


def is_test_row(ip: str, emp: str) -> bool:
    """화면 시험(AppTest)이 남긴 기록인가 — IP 가 MagicMock 객체 글자이거나 사번이 시험용 000000."""
    return "MagicMock" in str(ip or "") or str(emp or "") == TEST_EMP


def _append(row: dict) -> None:
    if os.environ.get("DASH_ACCESS_LOG", "").lower() == "off":   # 화면 시험 도구가 끈다
        return
    path = TEST_LOG_PATH if is_test_row(row.get("IP"), row.get("사번")) else LOG_PATH
    try:
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            new = not path.exists()
            # utf-8-sig: 첫 줄 BOM — 엑셀로 열어도 한글이 깨지지 않는다
            with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as fh:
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


def log_login(user: dict, ip: str) -> None:
    """EP 로그인 성공 — 중계 서버(sso_relay)가 부른다. streamlit 밖이라 세션 · 메뉴는 비운다."""
    _append({"시각": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "IP": ip or "", "세션": "",
             "이벤트": "로그인", "메뉴": "", "사번": user.get("사번", ""), "이름": user.get("이름", ""),
             "부서": user.get("부서", ""), "접속구분": user.get("접속구분", ""), "브라우저": ""})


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
    if not df.empty:   # 혹시 남은 시험 기록은 통계에 넣지 않는다(파일은 그대로)
        df = df[~df.apply(lambda r: is_test_row(r["IP"], r["사번"]), axis=1)]
    return df.sort_values("시각", kind="stable").reset_index(drop=True) if not df.empty else df


def test_log_rows() -> int:
    """시험 기록 파일의 행 수(화면 안내용)."""
    return len(_read_one(TEST_LOG_PATH))


# 대기 화면 · 로그인 화면 · 차단 화면은 화면을 본 것이 아니다 — 방문 통계에서 뺀다
GATE_MENUS = {"로그인화면", "승인대기", "차단"}


def period_stats(df: pd.DataFrame, unit: str = "주", include_local: bool = True) -> dict:
    """주간(월요일 시작) · 월별 접속 통계 → {요약, 사람, 부서, 메뉴} DataFrame.

    접속자 = 고유 사번(로그인한 사람) · 방문 = 세션 수 · 로그인 = 「로그인」 이벤트 수 · 메뉴 조회 = 접속 + 메뉴 행 수.
    처음 접속자 = 그 기간에 처음 나타난 사번. 이 PC(localhost · 로그인 없음)는 사번이 없어 「이 PC 방문」 으로 따로 센다.
    """
    if df.empty:
        return {}
    d = df.copy()
    d["_t"] = pd.to_datetime(d["시각"], errors="coerce")
    d = d.dropna(subset=["_t"])
    if unit == "월":
        d["기간"] = d["_t"].dt.strftime("%Y-%m")
    else:   # ISO 주 — 월요일 시작. 표기 = 그 주 월요일 날짜
        d["기간"] = (d["_t"].dt.normalize() - pd.to_timedelta(d["_t"].dt.weekday, unit="D")).dt.strftime("%Y-%m-%d") + " 주"
    named = d["사번"] != ""
    view = d[~d["메뉴"].isin(GATE_MENUS)]
    if not include_local:   # 이 PC(로그인 없음) 방문을 뺀다
        view = view[(view["사번"] != "") | (view["IP"] != "localhost")]
    # 사번별 처음 나타난 기간
    first_period = d[named].sort_values("_t").drop_duplicates("사번").set_index("사번")["기간"]
    periods = sorted(d["기간"].unique())
    rows = []
    for p in periods:
        x = d[d["기간"] == p]
        v = view[view["기간"] == p]
        rows.append({
            "기간": p,
            "접속자(사번)": int(x.loc[x["사번"] != "", "사번"].nunique()),
            "처음 접속자": int((first_period == p).sum()),
            "로그인": int((x["이벤트"] == "로그인").sum()),
            "방문(세션)": int(v.loc[v["세션"] != "", "세션"].nunique()),
            "이 PC 방문": int(v.loc[(v["사번"] == "") & (v["IP"] == "localhost") & (v["세션"] != ""), "세션"].nunique()),
            "메뉴 조회": int(v["이벤트"].isin(["접속", "메뉴"]).sum()),
        })
    summary = pd.DataFrame(rows)
    nv = view[view["사번"] != ""]
    by_person = (nv.groupby(["기간", "사번", "이름", "부서"])
                 .agg(**{"방문(세션)": ("세션", lambda s: s[s != ""].nunique()), "메뉴 조회": ("이벤트", lambda s: s.isin(["접속", "메뉴"]).sum())})
                 .reset_index())
    logins = d[d["이벤트"] == "로그인"].groupby(["기간", "사번"]).size().rename("로그인").reset_index()
    by_person = by_person.merge(logins, on=["기간", "사번"], how="left").fillna({"로그인": 0})
    by_person["로그인"] = by_person["로그인"].astype(int)
    by_person = by_person.sort_values(["기간", "방문(세션)"], ascending=[False, False])
    by_dept = (nv.groupby(["기간", "부서"])
               .agg(**{"접속자": ("사번", "nunique"), "방문(세션)": ("세션", lambda s: s[s != ""].nunique())})
               .reset_index().sort_values(["기간", "방문(세션)"], ascending=[False, False]))
    by_menu = (view[view["메뉴"] != ""].groupby(["기간", "메뉴"]).size().rename("조회").reset_index()
               .pivot(index="메뉴", columns="기간", values="조회").fillna(0).astype(int))
    by_menu = by_menu[sorted(by_menu.columns, reverse=True)].reset_index() if not by_menu.empty else by_menu
    return {"요약": summary, "사람": by_person, "부서": by_dept, "메뉴": by_menu}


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
