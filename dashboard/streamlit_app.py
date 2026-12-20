"""MgO-C AI 품질분석 시스템 — POC 대시보드.

통합 Dataset(analysis_dataset.json) + 예측 모델 결과(model_results.json) +
실행 매니페스트(manifest.json) 만 읽어 화면을 렌더한다. 원본 재접근·외부 전송 없음.

구현된 메뉴: 대시보드 · Lot 조회 · 제품검사 조회 · 데이터 관리 · 통계 분석 · 품질 예측 · 불량 원인 분석 · 모델 성능 · 시스템 관리
준비 중  : 최적 조건 추천

실행:  streamlit run dashboard/streamlit_app.py   (또는 run_dashboard.ps1, 포트 8502)
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from data_access import (
    load_dataset,
    load_early_warning,
    load_manifest,
    load_model_artifacts,
    load_model_results,
    load_knead_wait,
    load_batch_points,
    DAILY_WEATHER_COLS,
    BATCH_INVALID_NOTE,
    load_process_ranges,
    load_sample_points,
    load_shot_points,
    load_shot_points_db,
    load_knead_wait_db,
    knead_wait_meta,
    shot_db_path,
    load_quality_specs,
    load_product_inspection,
    load_spc_alarm,
    FILL_REL_CAP,
    INSPECTION_ITEMS,
    read_source_hashes,
    run_paths,
)
import access_log
import auth

st.set_page_config(page_title="내화물 제조 AI 품질분석", layout="wide", page_icon="🧱")


# ---------------------------------------------------------------- 로그인 관문 (2026-11-25)
# 데이터를 읽기 전에 사람을 확인한다. 회사 SSO(EP 로그인) → 중계 서버(8503) → 세션 쿠키.
# 이 PC(localhost) 접속은 로그인 없이 열람(자동 승인). 관리자 메뉴는 EP 로그인 + 관리자 사번만.
def _gate():
    ip = access_log.client_ip()
    try:
        sid = st.context.cookies.get(auth.COOKIE_NAME)
    except Exception:
        sid = None
    user = auth.session_user(sid)
    host = (st.context.headers.get("Host") or "") if hasattr(st, "context") else ""
    if user and user.get("상태") == auth.STATUS_OK:
        return {**user, "로컬": auth.is_local(ip)}
    if not user and auth.is_local(ip):
        return {"사번": "", "이름": "이 PC", "부서": "", "상태": auth.STATUS_OK, "관리자": False, "로컬": True}

    st.markdown("## 내화물 제조 AI 품질분석")
    # 승인 대기 단계는 없다(2026-12-01) — EP 로그인하면 바로 열람. 예전에 「대기」 로 남은 사람은 다음 로그인 때 승인된다.
    if user and user.get("상태") == auth.STATUS_WAIT:
        st.info("다시 로그인하면 바로 들어오실 수 있습니다(승인 절차가 없어졌습니다).")
        access_log.log_visit("승인대기", user)
        st.link_button("EP 로그인", auth.login_url(auth.allowed_host(host)), type="primary")
    elif user and user.get("상태") == auth.STATUS_BLOCK:
        st.error("열람 권한이 없습니다. 관리자에게 문의해 주세요.")
        access_log.log_visit("차단", user)
    else:
        st.write("사내 EP 로그인으로 들어옵니다.")
        st.link_button("EP 로그인", auth.login_url(auth.allowed_host(host)), type="primary")
        st.caption(f"EP 에 로그인되어 있지 않으면 EP 홈에서 멈춥니다. 그때는 [EP]({auth.EP_HOME}) 에 먼저 로그인한 뒤 "
                   "이 화면에서 버튼을 다시 눌러 주세요.")
        access_log.log_visit("로그인화면", None)
    st.stop()


CURRENT_USER = _gate()

# 재실행 표시 아이콘(우측 상단)을 streamlit 기본 'running man' 에서 내화물 벽돌로
# 바꾼다. page_icon 의 🧱 과 같은 모티프다.
#
# 프레스(상부금형+블록+하부금형) 형태를 먼저 그려 봤으나 이 아이콘은 20px 이라
# 가로로 쌓은 요소들이 뭉개져 식별되지 않았다. 20px 실측 비교에서 벽돌 하나 +
# 십자 분할선이 가장 또렷했다 — 요소를 키우고 수를 줄인 쪽이 작은 크기에서 읽힌다.
#
# 공식 설정 수단이 없어 CSS 로 내부 SVG 를 숨기고 배경 이미지를 덮는다.
# data-testid 는 streamlit 내부 구현이므로 버전을 올리면 선택자가 바뀔 수 있다
# (그때는 아이콘만 기본으로 돌아가고 기능에는 영향이 없다).
# 색은 streamlit 이 쓰는 fadedText60 에 맞춰 회색 계열로 둔다.
_BRICK_ICON = (
    "data:image/svg+xml;utf8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E"
    "%3Crect x='2.5' y='6' width='19' height='12' rx='1.5' fill='%23b0b4c0'"
    " stroke='%23808495' stroke-width='1.6'/%3E"
    "%3Cline x1='12' y1='6' x2='12' y2='18' stroke='%23808495' stroke-width='1.6'/%3E"
    "%3Cline x1='2.5' y1='12' x2='21.5' y2='12' stroke='%23808495' stroke-width='1.6'/%3E"
    "%3C/svg%3E"
)
st.markdown(
    f"""<style>
    [data-testid="stStatusWidgetRunningManIcon"] {{ display: none !important; }}
    /* 그래프 안 Shift + 클릭(기준선 더하기) 때 브라우저가 글자를 선택해 파란 상자가 덮이지 않게(2026-12-01) */
    .vega-embed {{ user-select: none; -webkit-user-select: none; }}
    [data-testid="stStatusWidgetRunningIcon"] {{
        background-image: url("{_BRICK_ICON}");
        background-size: contain;
        background-position: center;
        background-repeat: no-repeat;
    }}
    </style>""",
    unsafe_allow_html=True,
)

QUALITY_VARS = [
    "혼련물온도_평균", "총혼련시간_평균초", "Mixer모터전류_평균",
    # 혼련물 입도 — 충진깊이 설명력 상위(0.300mm↓ +0.45 / 0.075mm↓ -0.37)
    "혼련입도_0.300mm이하_평균", "혼련입도_0.075mm이하_평균",
    "고압측정_평균", "진공도_평균", "성형시간_평균",
    # 충진깊이와 그 형상 보정값 — 혼련 상태를 성형 단계에서 바로 비추는 지표
    "충진깊이_평균", "충진비율",
    "공장온도_종합", "공장습도_종합",
    "소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균",
]
STATE_LABELS = ["COMPLETE", "PARTIAL", "MINIMAL"]

# 원료(CFMG) 변수 안내 — 로트 추적이 아니라 시간창 추정 연결이다.
# 같은 날짜 생산 로트는 같은 값을 가지므로 로트 간 품질 차이를 설명하지 못한다.
# 2026-10-27: 창을 [t-90,t-30) → [t-45,t-0) 으로 교정했다. 원료 Lot No 실연결
# 13,321건으로 실측한 시간차가 중앙 16.0일·P95 44.7일인데, 구 창의 적중률은
# 10.3% 였다(실제 원료의 89.7% 가 30일 안에 투입된다).
MAT_PROXY_NOTE = (
    "⚠ **원료 물성(부피비중·기공율·흡수율)은 추정 연결입니다.** "
    "혼련 시각 t 기준 [t−45일, t) 창의 입고 성적을 입도별 BOM 비율로 "
    "가중평균한 값으로, 같은 날짜에 생산된 로트는 같은 값을 갖습니다. "
    "실제 투입 원료 로트를 추적한 것이 아닙니다. "
    "(자재코드 5-3·3-1·1-·M 은 **입도** 구분이며 품질 등급이 아닙니다.)"
)

# 공장 필터 기본값. 성형 모니터링이 B7 전용이라 충진깊이·성형치수가 B7 에만 있고,
# 4그룹 연결성도 가장 좋다. 없으면 (전체)로 떨어진다.
DEFAULT_PLANT = "B7"
# 첫 화면 제품 기본값 — 기준 제품(CLAUDE.md). 1개 선택이라 첫 화면부터 규격 판정이 나온다 (2026-11-24 사용자 요청)
DEFAULT_PRODUCT = "M-25FR"

# 품질 Trend 분리 기준 후보 (존재하는 컬럼만 쓴다)
# 품질 Trend 표시 방식. 월 평균 외에는 평균 없이 점만 찍는다(2026-11-04 사용자 지시).
POINT_GRAINS = ["월 평균", "점 · 로트", "점 · 혼련 배치", "점 · 벽돌 1매", "점 · 제품검사 1시료", "점 · 성형 1타"]
# 추세선 — 기간 창 이동 중앙값. 창 안 점이 TREND_MIN_PTS 미만이면 선을 끊는다(빈 구간을 잇지 않는다).
# 중앙값이라 이상치 하나에 끌려가지 않는다. 2026-11-09 사용자 지시(기본 60일 · 최소 5점 · 창 선택).
TREND_WINDOWS = [30, 60, 90]
TREND_DEFAULT_WINDOW = 60
# 품질 Trend 기본 지표(2026-12-01 사용자 확정)
TREND_DEFAULT_G1 = ["압축강도_평균", "상대충진", "Mixer모터전류_평균"]
TREND_DEFAULT_G2 = ["압축강도_평균", "부피비중_평균", "기공률_평균"]  # 2026-12-01 사용자 변경(이전: 고압측정 · 기공률 · 압축강도)
# 사이드바 기간 기본 시작일(2026-12-01 사용자 결정) — B4(12-11)에서 데이터는 2023-01 부터 들어오지만 첫 화면 기간은 그대로 둔다(12-11 사용자 결정)
DEFAULT_DATE_FROM = __import__("datetime").date(2026, 1, 1)
TREND_MIN_PTS = 5
TREND_EVAL_MAX = 1500   # 추세선 중앙값을 구하는 점 수 상한(계열마다) — 화면 폭(약 1,200 픽셀)보다 조금 많게


def _rolling_median(pt, series_cols, window_days, min_pts=TREND_MIN_PTS):
    """점 데이터 → 계열별 이동 중앙값 선. 창은 각 점 기준 '앞쪽 window/2 ~ 뒤쪽 window/2'(중심 창).

    창 안 점이 min_pts 미만이면 값 없음(NaN) — 선이 거기서 끊긴다. 끊긴 곳마다 '_구간' 번호를
    올려 서로 다른 선으로 그린다(altair 는 NaN 을 건너뛰어 이어 버리므로 구간을 나눠야 끊긴다).
    """
    out = []
    half = pd.Timedelta(days=window_days / 2)
    for keys, g in pt.groupby(series_cols, dropna=False):
        g = g.dropna(subset=["_날짜", "값"]).sort_values("_날짜")
        if len(g) < min_pts:
            continue
        gfull_t, gfull_v = g["_날짜"].values, pd.to_numeric(g["값"], errors="coerce").values
        # 점이 많으면(성형 1타 수십만 점) 모든 점에서 중앙값을 구하지 않고 화면 폭만큼(TREND_EVAL_MAX) 고르게 뽑은
        # 점에서만 구한다 — 선은 화면 해상도로 그려지므로 모양이 같다. 28만 점 21초 → 0.1초(2026-12-01 실측).
        if len(g) > TREND_EVAL_MAX:
            g = g.iloc[np.unique(np.linspace(0, len(g) - 1, TREND_EVAL_MAX).round().astype(int))]
            full_t = gfull_t
        else:
            full_t = None
        t = g["_날짜"].values
        tt = full_t if full_t is not None else t
        vv = gfull_v if full_t is not None else g["값"].values
        lo = tt.searchsorted(t - half.to_timedelta64(), side="left")
        hi = tt.searchsorted(t + half.to_timedelta64(), side="right")
        med = [float(np.median(vv[a:b])) if b - a >= min_pts else float("nan")
               for a, b in zip(lo, hi)]
        r = g[series_cols + ["_날짜"]].copy()
        r["추세"] = med
        r["_평가점"] = len(g)   # 이 계열에서 중앙값을 구한 점 수(뽑았으면 뽑은 수) — 선이 걸친 비율 계산용
        # 끊는 조건 두 가지: ① 창 안 점 부족(NaN) ② 바로 앞 점과의 간격이 창 절반 초과 —
        # ②가 없으면 양쪽 덩어리가 각자 5점 이상일 때 빈 달을 가로질러 선이 이어진다.
        gap = r["_날짜"].diff() > half
        r["_구간"] = (r["추세"].isna() | gap).cumsum()
        r = r.dropna(subset=["추세"])
        # 같은 시각 중복 점은 한 번만 (혼련 배치는 같은 분에 여러 건이 있을 수 있다)
        r = r.drop_duplicates(series_cols + ["_날짜"])
        out.append(r)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def _step_lines(batch, lots, step_cols, t0, t1, hide_bad, sel_mixers):
    """혼련 배치 값 → 혼련기별 계단선 점(시작·끝 2점씩). 배치 값은 같은 혼련기의 다음 배치 배출까지 유지.

    batch: load_batch_points() 결과. lots: 필터에 걸린 로트. step_cols: 화면 열 이름 목록.
    다음 배치까지 STEP_GAP_H 넘게 비면 그 배치는 STEP_GAP_H 까지만 긋고 끊는다.
    계측실패(_무효_)·온도 표시 상한은 '이상치 숨기기' 를 따른다.
    """
    b = batch[batch["로트번호"].isin(lots)].drop_duplicates(["원본파일", "엑셀행"]).copy()
    if sel_mixers:
        single = [m for m in sel_mixers if m.startswith("#")]
        if single:
            b = b[b["혼련기"].isin(single)]
    b = b.dropna(subset=["_날짜"])
    b = b[(b["_날짜"] >= t0 - pd.Timedelta(hours=STEP_GAP_H)) & (b["_날짜"] <= t1)]
    out, hidden = [], {}
    gap = pd.Timedelta(hours=STEP_GAP_H)
    for col in step_cols:
        if col not in b.columns:
            continue
        d = b[["혼련기", "_날짜", "로트번호", col] + [c for c in (f"_무효_{col}",) if c in b.columns]].dropna(subset=[col])
        if hide_bad:
            bad = d[f"_무효_{col}"].astype(bool) if f"_무효_{col}" in d.columns else pd.Series(False, index=d.index)
            if col in TEMP_CAP_COLS:
                bad = bad | (d[col] > TEMP_DISPLAY_CAP)
            if bad.any():
                hidden[col] = int(bad.sum())
            d = d[~bad]
        for mx, g in d.sort_values("_날짜").groupby("혼련기"):
            t = g["_날짜"].to_numpy()
            nxt = list(t[1:]) + [None]
            seg = 0
            for (ti, v, lot), tn in zip(g[["_날짜", col, "로트번호"]].itertuples(index=False, name=None), nxt):
                end = ti + gap if (tn is None or (pd.Timestamp(tn) - ti) > gap) else pd.Timestamp(tn)
                out.append((ti, v, mx, col, lot, seg)); out.append((end, v, mx, col, lot, seg))
                if tn is None or (pd.Timestamp(tn) - ti) > gap:
                    seg += 1
    st_df = pd.DataFrame(out, columns=["_날짜", "값", "혼련기", "지표", "로트번호", "_구간"])
    return st_df, hidden


# 품질 Trend 그래프 높이 — 1.2배(11-09) 후 다시 1.35배 (점 300→360→486, 선 280→336→454, 2026-11-09 사용자 지시)
TREND_POINT_H = 486
TREND_LINE_H = 454
# 점이 많을 때 칸 집계 (2026-12-01 사용자 승인). 브라우저 그리기 실측: 10만 점마다 약 3.5초 · 80만 점 30초 · 메모리 약 740MB.
# - POINT_BIN_FROM 이하: 모든 점 그대로(툴팁 = 날짜 · 로트번호 · 지표 · 값 · 분리 기준)
# - 넘으면: 그래프를 가로 BIN_NX × 세로 BIN_NY 칸으로 나눠 같은 칸의 점을 하나로(점 진하기 = 칸의 점 수). 80만 점도 약 3초
# - 「모든 점 그리기(느림)」 를 켜면 POINT_ALL_MAX 까지 모든 점. 그 위는 브라우저가 멈출 수 있어 칸 집계만 한다
# 추세선 · 규격선 · 규격 이탈 점(빨강) · 정규화 · 건수 안내는 집계 전 원본 점으로 계산한다 — 규격 이탈 점은 집계하지 않고 하나하나 그린다.
POINT_BIN_FROM = 100000
POINT_ALL_MAX = 500000
BIN_NX, BIN_NY = 1200, 300
# 마우스 반응이 느린 원인은 툴팁이 아니라 SVG 렌더러였다 — 점이 많으면 canvas 로 그린다(아래).
# canvas 30,169점: 마우스 이동 10회 0.16s(툴팁 켠 채) · SVG 32,503점: 1.0~1.2s (2026-11-09 실측).
# 툴팁은 끄지 않는다(사용자 지시 11-09).
# 온도 표시 상한 80℃ (2026-11-09 사용자 지시, 70 → 80) — '이상치 숨기기' 로 그래프에서만 숨긴다.
# 계측실패(INVALID_RULES)와 달리 평균·Dataset·모델에는 그대로 들어간다.
TEMP_DISPLAY_CAP = 80.0
TEMP_CAP_COLS = {
    "혼련물온도", "바인더온도(1)", "바인더온도(2)", "바인더온도(평균)",            # 혼련 배치 점
    "혼련물온도_평균", "바인더온도_평균", "바인더온도2_평균", "바인더온도12_평균",  # 로트 점
}
POINT_CANVAS_MIN = 5000  # 점이 이보다 많으면 canvas 로 그린다
# 점 · 성형 1타 — 혼련 지표는 성형 타와 1:1 로 짝짓지 않고(B 방식, 2026-11-09 사용자 지시) 혼련기별 계단선으로
# 같은 시간축에 겹친다: 배치 배출 값이 같은 혼련기의 다음 배치 배출까지 유지된다. 배치 사이가
# STEP_GAP_H 를 넘으면 선을 끊는다(비가동 구간을 잇지 않는다). 시간 근사라 '이 타의 혼련 값' 이 아니다.
STEP_GAP_H = 4.0
TREND_FENCE_K = 3.0  # 품질 Trend 극단값 = 지표별 Q1 − 3×IQR 미만 · Q3 + 3×IQR 초과(2026-12-01 사용자 결정 — 1.5배는 가장자리 값까지 빠져 3배로)


def _trend_fence(frame, label_col="지표", value_col="값"):
    """품질 Trend 그래프에서만 뺄 극단값 표시(불리언 Series). 지표마다, 지금 그리는 점 안에서 계산한다.
    원본 · Dataset · 판정 · 통계 · 모델 값은 바꾸지 않는다 — 그래프 눈금이 튀는 값 몇 개에 끌려가지 않게 하려는 것."""
    mask = pd.Series(False, index=frame.index)
    if frame.empty or value_col not in frame.columns:
        return mask
    v = pd.to_numeric(frame[value_col], errors="coerce")
    for _, idx in frame.groupby(label_col).groups.items():
        x = v.loc[idx].dropna()
        if len(x) < 8:
            continue
        q1, q3 = x.quantile([0.25, 0.75])
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo, hi = q1 - TREND_FENCE_K * iqr, q3 + TREND_FENCE_K * iqr
        mask.loc[x.index] = (x < lo) | (x > hi)
    return mask


def _fence_keep_spec(gone_mask, frame):
    """규격선을 켠 그래프에서는 규격 이탈 점을 극단값으로 빼지 않는다 — 이탈 점이 그래프에서 사라지면 규격선을 켠 뜻이 없다."""
    if "_이탈" in frame.columns:
        return gone_mask & ~frame["_이탈"].fillna(False).astype(bool)
    return gone_mask


def _show_fenced(out, gone, cols, title_col="지표"):
    """뺀 극단값 표 — 그래프 바로 아래에 접어서 둔다."""
    if gone is None or gone.empty:
        return
    by_lab = gone[title_col].value_counts().to_dict()
    with out.expander(f"⚠ 극단값 {len(gone):,}개는 그래프에서 뺐습니다(원본 값 그대로) — "
                      + " · ".join(f"{k} {v:,}" for k, v in by_lab.items())):
        st.caption(f"지표마다 그린 점의 사분위로 판정: Q1 − {TREND_FENCE_K:g}×IQR 미만 또는 Q3 + {TREND_FENCE_K:g}×IQR 초과. "
                   "원본 · Dataset · 판정 · 통계 · 모델에는 그대로 들어 있습니다. 설정 줄의 「이상치 숨기기」를 끄면 그래프에 함께 그립니다.")
        show = gone[[c for c in cols if c in gone.columns]].copy()
        st.dataframe(show, hide_index=True, use_container_width=True)


def _count_legend(counts, **kw):
    """범례 글자 옆에 개수 「이름 (n)」 — 데이터 값 · 색 순서는 그대로 두고 범례 글자만 바꾼다(2026-12-01 사용자 지시).
    counts = {범례 값: 개수}. Vega 표현식(labelExpr)으로 붙이므로 계열 색 눈금(domain)이 바뀌지 않는다."""
    def _q(s):
        return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"
    expr = "datum.label"
    for k, n in counts.items():
        expr = f"datum.label == {_q(k)} ? {_q(f'{k} ({int(n):,})')} : ({expr})"
    return alt.Legend(labelLimit=0, labelExpr=expr, **kw)


def _month_axis(dates):
    """품질 Trend 점 그래프 가로축 — 눈금 · 세로 눈금선을 매월 1일에 고정한다(2026-12-01 사용자 지시).
    기간 1년 이하 = 1개월 · 2년 이하 = 2개월 · 그 밖 = 3개월 간격(자동). 같은 달이 두 번 찍히지 않는다."""
    d = pd.to_datetime(dates, errors="coerce").dropna()
    span = (d.max() - d.min()).days if len(d) else 0
    step = 1 if span <= 366 else 2 if span <= 731 else 3
    return alt.Axis(format="%Y-%m", grid=True, tickCount={"interval": "month", "step": step}, labelOverlap=True)


REF_LINE_MAX = 5      # 클릭 기준선 최대 개수(2026-12-01 사용자 결정)
REF_LINE_CELLS = 400  # 클릭을 받는 보이지 않는 높이 칸 수 — 선은 클릭한 높이에서 가장 가까운 칸 값에 그어진다
REF_LINE_NOTE = (f"**기준선** — 그래프를 클릭하면 그 높이에 점선을 긋습니다. **Shift + 클릭**으로 최대 {REF_LINE_MAX}개까지 더합니다"
                 f"({REF_LINE_MAX}개가 되면 Shift + 클릭은 무시). 그냥 클릭하면 그 선 하나만 남기고, 빈 곳을 두 번 클릭하면 모두 지웁니다. "
                 "브라우저에서만 그려 저장되지 않습니다(「그래프 그리기」로 다시 그리면 사라짐). "
                 "정규화를 켜면 선 값도 0~1 눈금입니다.")


def _ref_line_layers(chart, pt, steps, key):
    """클릭 기준선 — 보이지 않는 높이 칸(REF_LINE_CELLS)을 깔고 클릭한 높이에 가로 점선 + 값을 그린다.
    서버로 보내지 않는다(Streamlit 재실행 없음). Shift 를 누른 채 클릭하면 더하기 · 빼기, 최대 REF_LINE_MAX 개."""
    vals = []
    for frame, col in ((pt, "값"), (steps, "값")):
        if frame is not None and not frame.empty and col in frame.columns:
            vals.append(pd.to_numeric(frame[col], errors="coerce"))
    if not vals:
        return chart
    v = pd.concat(vals).dropna()
    if v.empty or v.max() <= v.min():
        return chart
    dts = pd.concat([pt["_날짜"]] + ([steps["_날짜"]] if steps is not None and not steps.empty else [])).dropna()
    if dts.empty:
        return chart
    cells = pd.DataFrame({"값": np.linspace(float(v.min()), float(v.max()), REF_LINE_CELLS)})
    cells["_날짜"] = dts.min() + (dts.max() - dts.min()) / 2
    name = f"ref_{key}"
    # 5개 제한은 클릭 자체를 거른다 — toggle 조건으로 막으면 6번째 Shift+클릭이 「바꾸기」가 되어 선이 1개로 되돌아간다(12-01 브라우저 시험).
    sel = alt.selection_point(name=name, fields=["값"], nearest=True, empty=False, clear="dblclick", toggle="event.shiftKey",
                              on=f"click[!event.shiftKey || length(data('{name}_store')) < {REF_LINE_MAX}]")
    # 클릭 받는 칸은 **맨 아래 층**(2026-12-01 사용자 발견으로 바꿈) — 맨 위에 두면 보이지 않는 칸이 마우스를 먼저 잡아
    # 점 툴팁이 하나도 안 떴다(브라우저 1,500곳 훑어 0). 맨 아래여도 nearest 선택이라 클릭은 그대로 받고(시험 앱에서 기준선 3개 확인),
    # 점 위에서는 점 툴팁이 뜬다. 첫 판에서 「클릭이 2개만 그어짐」은 toggle 조건 문제였고(아래 on= 으로 고침) 층 순서 탓이 아니었다.
    # 색은 고정값(value) — 계열 색 눈금을 물려받지 않게 한다.
    # 툴팁은 encoding 에서 None 으로 끈다 — mark 의 tooltip=False 는 Streamlit 테마의 툴팁 설정에 덮여 숨긴 칸이 마우스에 잡혔다
    # (12-01 사용자 발견: 그래프 가운데 날짜에 「_날짜 · 값」 툴팁이 떠 그 날짜에 없는 점처럼 보임).
    hit = alt.Chart(cells).mark_point(opacity=0, size=1).encode(
        x="_날짜:T", y="값:Q", color=alt.value("#333333"), tooltip=alt.value(None)).add_params(sel)
    rule = alt.Chart(cells).mark_rule(strokeDash=[5, 3], strokeWidth=1.4).encode(
        y="값:Q", color=alt.value("#333333"), tooltip=alt.value(None)).transform_filter(sel)
    lab = alt.Chart(cells).mark_text(align="left", dx=4, dy=-6, fontSize=11).encode(
        y="값:Q", x=alt.value(0), text=alt.Text("값:Q", format=".4g"), color=alt.value("#333333"),
        tooltip=alt.value(None)).transform_filter(sel)
    return alt.layer(hit, chart, rule, lab)


def _product_lot_counts(basis):
    """제품 → 로트 수(공장 · 기간 기준). basis = (공장 튜플, (시작, 끝)) — 끝이 None 이면 데이터 마지막 날까지.
    기간 규칙은 사이드바 필터와 같다(생산시각이 빈 로트는 기간과 관계없이 든다)."""
    plants, (d0, d1) = basis
    fr = df
    if plants and "공장" in fr:
        fr = fr[fr["공장"].isin(plants)]
    if d0:
        lo = pd.Timestamp(d0)
        hi = pd.Timestamp(d1) + pd.Timedelta(days=1) if d1 else None
        m = fr["_생산시각"] >= lo
        if hi is not None:
            m &= fr["_생산시각"] < hi
        fr = fr[fr["_생산시각"].isna() | m]
    return fr["제품"].value_counts().to_dict() if "제품" in fr else {}


# 혼련 배치 표시에서 한 지표가 여러 원본 열에 대응할 때 무엇을 그릴지(설정 줄 칸 · 기본값 · 도움말)
BATCH_SUB_PICK = {
    "바인더온도_평균": ("바인더온도 표시", ["바인더온도(1)", "바인더온도(2)"],
                  "(1)·(2) = 혼련기 원본의 두 센서 값 그대로. "
                  "평균 = 같은 배치에 둘 다 있을 때만 (1+2)/2, 하나라도 없으면 비움."),
    "공장온도_종합": ("기온 표시", [DAILY_WEATHER_COLS[0]],
                "혼련 배치에는 공장온도가 없어 배치의 작업일(오전 8시~다음날 8시) "
                "기상청 포항(138) 기온으로 잇는다. 24시간이 다 있는 날만 값을 낸다."),
}
# Dataset 지표 → 혼련 배치·벽돌 1매 지표 (같은 뜻의 원본 열). 없는 지표는 그 단위에서 못 그린다.
GRAIN_MAP = {
    "점 · 혼련 배치": {
        "바인더온도_평균": ["바인더온도(1)", "바인더온도(2)", "바인더온도(평균)"], "혼련물온도_평균": ["혼련물온도"],
        "바인더온도2_평균": ["바인더온도(2)"], "바인더온도12_평균": ["바인더온도(평균)"],
        "열풍로온도_평균": ["열풍로온도"], "Mixer모터전류_평균": ["Mixer모터전류"],
        "총혼련시간_평균초": ["총혼련시간(초)"], "원료투입_소요시간_평균": ["원료투입 소요(초)"],
        "액상투입_소요시간_평균": ["액상투입 소요(초)"],
        # 혼련 배치에는 공장온도가 없다 → 배치의 작업일(08시 경계) 기상청 일기온으로 잇는다
        "공장온도_종합": list(DAILY_WEATHER_COLS),
    },
    "점 · 벽돌 1매": {
        "소지비중_평균": ["소지비중"], "부피비중_평균": ["부피비중"], "기공률_평균": ["기공률"],
        "압축강도_평균": ["압축강도"], "열간곡강도_평균": ["열간곡강도"],
        "제품_MgO_평균": ["제품 MgO"], "제품_TC_평균": ["제품 T.C"],
        "공장온도_종합": ["성형 온도"], "공장습도_종합": ["성형 습도"],
    },
}
# 제품검사 1시료(product_inspection) — 로트 연결 여부와 관계없이 모든 시료(2026-11-30 ③).
# F.C · Ig-loss 는 Dataset 열이 없어 이 단위 전용 지표(PI_ONLY)로 풀에 넣는다.
PI_ONLY = {"제품검사_F.C": "F.C", "제품검사_Ig-loss": "Ig-loss"}
GRAIN_MAP["점 · 제품검사 1시료"] = {
    "부피비중_평균": ["부피비중"], "기공률_평균": ["기공률"], "압축강도_평균": ["압축강도"],
    "열간곡강도_평균": ["열간곡강도"], "제품_MgO_평균": ["MgO"], "제품_TC_평균": ["T.C"],
    "제품_Al2O3_평균": ["Al2O3"], "제품_SiO2_평균": ["SiO2"], "제품_CaO_평균": ["CaO"],
    "제품_Fe2O3_평균": ["Fe2O3"], **{k: [v] for k, v in PI_ONLY.items()},
}
GRAIN_MAP["점 · 성형 1타"] = {
    "충진비율": ["충진비율(타)"], "상대충진": ["상대충진(타)"], "충진깊이_평균": ["충진깊이(타)"], "성형치수_평균": ["성형치수(타)"],
    "고압측정_평균": ["고압측정(타)"],
}
# 성형 1타 화면에서 계단선으로 겹칠 수 있는 혼련 지표 = 혼련 배치 매핑(기상청 일기온은 제외 — 이미 일 단위)
SHOT_STEP_MAP = {k: [x for x in v if x not in DAILY_WEATHER_COLS]
                 for k, v in GRAIN_MAP["점 · 혼련 배치"].items() if k != "공장온도_종합"}
# 기상청 값으로 채워질 수 있는 지표 (온습도_출처 = 기상청_성형시각 · 기상청_G3채취). 분리해 볼 때 경고한다.
WEATHER_PROXY_COLS = {"공장온도_종합", "공장습도_종합"}
SPLIT_CANDIDATES = ["혼련기", "배합", "제품", "공장", "바인더유형", "표준shape", "성형기(G2)"]
MAX_TREND_SERIES = 12  # 계열이 이보다 많으면 읽기 어렵다는 안내만 (제한하지는 않는다)
# 품질 Trend 계열 색 — 고정 순서 범주 팔레트(dataviz 기본, 검증: 인접 CVD ΔE≥9.1 · 정상시 ΔE≥19.6).
# 앞 3색(파랑·주황·청록)은 '모든 쌍' 검증을 통과해 점 그래프(겹쳐 찍힘)에서도 확실히 갈린다
# (CVD ΔE 9.2 · 정상시 24.0). 2026-11-09 사용자 요청: 2개 계열 색 구분이 흐렸다(파랑 vs 연파랑).
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
# 혼련기는 화면마다 같은 색 — 필터로 계열 수가 바뀌어도 #3 이 #3 색을 유지한다(색은 순위가 아니라 대상을 따른다)
MIXER_COLORS = {"#1": SERIES_COLORS[0], "#2": SERIES_COLORS[1], "#3": SERIES_COLORS[2], "#4": SERIES_COLORS[3]}


def _series_scale(values):
    """계열 값 → 고정 색. 혼련기(#1~#4)는 MIXER_COLORS, 그 외는 정렬 순서로 SERIES_COLORS.

    9개 이상이면 None(기본 색표)을 돌려준다 — 팔레트 색을 돌려 쓰지 않는다.
    """
    vals = sorted({str(v) for v in values})
    if vals and all(v in MIXER_COLORS for v in vals):
        return alt.Scale(domain=vals, range=[MIXER_COLORS[v] for v in vals])
    if len(vals) > len(SERIES_COLORS):
        return None
    return alt.Scale(domain=vals, range=SERIES_COLORS[:len(vals)])


GROUP_TOP_N = 10       # 그룹별 비교 막대차트에 표시할 상위 그룹 수 (표에는 전체 남김)

# 규격 3계층 (quality_specs.json). 최종 합격 판정 = G4 후공정 검사만.
# 소지비중(G3 성형검사)·혼련입도는 중간 검수 관문이며 최종 판정이 아니다.
CORE_FINAL_SPECS = ["부피비중_평균", "기공률_평균", "압축강도_평균"]              # 핵심 최종 (G4 물성, 전수)
AUX_FINAL_SPECS = ["열간곡강도_평균", "제품_MgO_평균", "제품_TC_평균",
                   "제품_Al2O3_평균", "제품_SiO2_평균"]                          # 보조 최종 (커버리지 낮음)
GATE_SPECS = ["소지비중_평균", "혼련입도_2.80mm이상_평균",
              "혼련입도_1.00mm이상_평균", "혼련입도_0.300mm이하_평균"]            # 중간 관문 (최종 판정 아님)
SPEC_TIER = ({c: "핵심 최종" for c in CORE_FINAL_SPECS}
             | {c: "보조 최종" for c in AUX_FINAL_SPECS}
             | {c: "중간 관문" for c in GATE_SPECS})
SPEC_TIER_ORDER = ["핵심 최종", "보조 최종", "중간 관문"]
# 계층 안 표시 순서 (소지비중 → 입도, 즉 GATE_SPECS 정의 순서 그대로)
SPEC_ORDER = {c: i for i, c in enumerate(CORE_FINAL_SPECS + AUX_FINAL_SPECS + GATE_SPECS)}
SPEC_TIER_COLOR = ["#4c78a8", "#edae49", "#8c8c8c"]

# Lot 상세 화면의 컬럼 그룹 (헤더 이름 그대로)
LOT_GROUPS = {
    "혼련 (G1)": [
        "혼련최초시작", "혼련최종배출", "혼련물온도_평균", "총혼련시간_평균초",
        "Mixer모터전류_평균", "혼련전용수량합계", "G1혼련설비수", "G1원본행수",
    ],
    "성형 (G2)": [
        "생산시작", "생산종료", "고압측정_평균", "진공도_평균", "성형치수_평균",
        "충진깊이_평균", "성형시간_평균", "NG구분기록수", "NG구분기록률",
        "전체0행수", "G2전체행수", "G2통계사용행수", "성형기(G2)", "G2설비코드",
    ],
    "성형 검사 (G3)": [
        "G3최초채취", "소지비중_평균", "소지비중_표준편차", "소지비중_최소",
        "소지비중_최대", "소지부피_평균", "G3검사행수", "G3합격건수",
        "G3불합격건수", "G3불합격비율",
    ],
    "후공정 검사 (G4)": [
        "G4최초채취", "부피비중_평균", "부피비중_최소", "부피비중_최대",
        "기공률_평균", "기공률_최소", "기공률_최대", "압축강도_평균",
        "압축강도_최소", "압축강도_최대", "열간곡강도_평균", "소지비중Max_평균",
        "건조시간_평균", "G4검사행수", "G4합격건수", "G4불합격건수",
        "G4불합격비율", "G4재검사건수",
    ],
    "제품 화학성분 (G4)": [
        "제품화학_유효행수", "제품_MgO_평균", "제품_TC_평균", "제품_Al2O3_평균",
        "제품_SiO2_평균", "제품_CaO_평균", "제품_Fe2O3_평균",
    ],
    "혼련물 입도 (PSD)": [
        "혼련입도연결", "혼련입도_검사유형", "혼련입도_대표배합", "혼련입도_설비라인",
        "혼련입도_3.35mm이상_평균", "혼련입도_2.80mm이상_평균", "혼련입도_1.00mm이상_평균",
        "혼련입도_0.300mm이하_평균", "혼련입도_0.075mm이하_평균", "혼련입도_불합격비율",
    ],
    "원료 (CFMG) · 건조로": [
        "원료연결", "원료_창내입도수", "원료_MgO_가중", "원료_SiO2_가중", "원료_Fe2O3_가중",
        "원료_부피비중_가중", "건조로연결", "건조로_투입기준", "건조로_창시간수",
        "건조로_피크_평균", "건조로_전체_평균",
    ],
    "공장 환경 / 기상": [
        "온습도_출처", "공장온도_종합", "공장습도_종합", "성형_기온_평균", "성형_기온_범위",
        "성형_습도_평균", "성형_습도_범위", "성형_강수_평균", "성형_이슬점_평균",
        "혼련_기온_평균", "혼련_습도_평균",
    ],
    "데이터 품질 점수": [
        "데이터품질점수", "품질_Traceability", "품질_Completeness",
        "품질_Consistency", "품질_Timeliness",
    ],
}


@st.cache_data(show_spinner="데이터 불러오는 중…")
def _load_cached(ver: tuple):
    return load_dataset()


def _load():
    """Dataset + 파생 열. 캐시 키에 data_access.py 와 current.txt 의 수정 시각을 넣는다 —
    파생 열(충진비율·상대충진 등)을 고치거나 run 이 바뀌면 서버를 다시 띄우지 않아도 새로 읽는다."""
    here = Path(__file__).resolve().parent
    ver = tuple(fp.stat().st_mtime if fp.exists() else 0.0
                for fp in (here / "data_access.py", here.parent / "outputs" / "current.txt"))
    return _load_cached(ver)


@st.cache_data
def _manifest():
    return load_manifest()


@st.cache_data
def _models():
    return load_model_results()


@st.cache_data(show_spinner="혼련 배치 불러오는 중…")
def _batch_points():
    return load_batch_points()


@st.cache_data(show_spinner="벽돌 1매 연계 불러오는 중…")
def _sample_points():
    return load_sample_points()


@st.cache_data(show_spinner="성형 1타 불러오는 중…")
def _shot_points():
    return load_shot_points()


@st.cache_data(show_spinner="혼련 대기시간 불러오는 중…")
def _knead_wait():
    return load_knead_wait()


# 성형 1타 조회용 DB(C1, 2026-12-10) — 고른 로트만 꺼낸다. 캐시 키 = DB 자리 · 수정 시각 · 로트 묶음(최근 몇 개만 둔다)
@st.cache_data(show_spinner="성형 1타 불러오는 중…", max_entries=6)
def _shot_points_db(db_key: tuple, lots: tuple):
    return load_shot_points_db(lots)


@st.cache_data(show_spinner="혼련 대기시간 불러오는 중…", max_entries=6)
def _knead_wait_db(db_key: tuple, lots: tuple, cap: float):
    return load_knead_wait_db(lots, cap)


def _shot_db_key():
    d = shot_db_path()     # 조회용 파일 폴더(C1 · 12-11 Parquet) — 캐시 열쇠 = 폴더 · meta 수정 시각
    return (str(d), (d / "shot_points_meta.json").stat().st_mtime) if d else None


def _shot_points_for(lots) -> pd.DataFrame:
    """고른 로트의 성형 1타. 조회용 DB 가 있으면 그 로트만 꺼내고, 없으면(예전 run) JSON 전체에서 거른다."""
    key = _shot_db_key()
    if key:
        return _shot_points_db(key, tuple(sorted(lots)))
    raw = _shot_points()
    return raw[raw["로트번호"].isin(lots)] if not raw.empty else raw


@st.cache_data(show_spinner="제품검사 시료 불러오는 중…")
def _product_inspection(ver: float = 0.0):
    return load_product_inspection()


def _pi():
    """제품검사 시료 산출물. run 이 바뀌면(current.txt) 새로 읽는다."""
    fp = Path(__file__).resolve().parent.parent / "outputs" / "current.txt"
    return _product_inspection(fp.stat().st_mtime if fp.exists() else 0.0)


@st.cache_data
def _specs():
    return load_quality_specs()


@st.cache_data
def _process_ranges(mtime: float = 0.0):
    return load_process_ranges()


@st.cache_data
def _early_warning():
    return load_early_warning()


@st.cache_resource(show_spinner="예측 모델 불러오는 중…")
def _artifacts():
    return load_model_artifacts()


df, meta = _load()
manifest = _manifest()
models = _models()
SPEC_DOC = _specs()
BASE_SPECS = SPEC_DOC.get("specs", {})
SPEC_BY_PRODUCT = SPEC_DOC.get("by_product") or {}
def _md_safe(text: str) -> str:
    """마크다운에서 '30~35' 의 ~ 가 취소선으로 바뀌지 않게 한다.

    파일(규격·관리범위·manifest)에서 온 설명 문구를 화면에 쓸 때 거친다. 사이드바보다 앞에 정의해야 한다."""
    return str(text).replace("~", "\\~")


PRODUCT_PENDING = SPEC_DOC.get("product_pending") or {}
# 기준 제품 = specs 가 확정된 제품 (by_product 에 빈 dict 로 선언된 첫 제품)
BASE_PRODUCT = next(iter(SPEC_BY_PRODUCT), "M-25FR")


def specs_for(product: str) -> dict:
    """제품에 적용할 규격. 규격이 확정되지 않은 제품은 {} (적합 판정하지 않음).

    판정 규칙은 analysis_pipeline.core.products.resolve_specs 와 동일해야 한다
    (조기경보·대시보드가 같은 기준을 쓰도록). 그 모듈을 쓸 수 없는 환경에서도
    돌도록 같은 규칙을 여기에 둔다.
    """
    if product in (None, "", "(전체)"):
        return BASE_SPECS
    if product not in SPEC_BY_PRODUCT:
        return {} if product in PRODUCT_PENDING else BASE_SPECS
    override = SPEC_BY_PRODUCT.get(product) or {}
    if not override:
        return {} if product in PRODUCT_PENDING else BASE_SPECS
    merged = dict(BASE_SPECS)
    merged.update(override)
    # by_product 에서 null 로 둔 항목 = 그 제품의 검사 항목이 아니거나 규격이 없다.
    # 공통 specs 값을 물려받으면 안 되므로 뺀다(예: MY-H53 열간곡강도·Al2O3·SiO2).
    return {k: v for k, v in merged.items() if v}


# 최악값 판정에 쓸 열. MES 가 물성 3개를 표본 2개·불량허용 0 으로 검사하므로
# 2개 중 하나라도 벗어나면 이탈이다 — 평균으로 판정하면 개별 이탈이 가려진다.
# min 규격은 최솟값이, max 규격은 최댓값이 최악이다.
# 화학성분은 표본추출수 1 이라 평균=실측값이다.
# 소지비중은 min/max 가 Dataset 에 있고 MES 도 표본 2개·불량허용 0 이지만,
# 최악값으로 바꾸면 이탈이 786 → 1,271 건으로 늘어 영향이 크다. 규격 버전 충돌
# (V3/V5/V6)도 미해결이라 사용자 승인 전까지 평균 판정을 유지한다(2026-10-20).
WORST_COLS = {
    "부피비중_평균": ("부피비중_최소", "부피비중_최대"),
    "기공률_평균": ("기공률_최소", "기공률_최대"),
    "압축강도_평균": ("압축강도_최소", "압축강도_최대"),
}


SPECS = BASE_SPECS


def spec_verdict(value, spec):
    """값 하나를 규격에 대조 → 적합 / 이탈 / 미상."""
    if value is None or pd.isna(value) or not spec:
        return "미상"
    lo, hi = spec.get("min"), spec.get("max")
    if lo is not None and value < lo:
        return "이탈"
    if hi is not None and value > hi:
        return "이탈"
    return "적합"


def spec_verdict_worst(frame, field, spec):
    """로트별 최악값 판정 → 적합/이탈/미상 Series + 근거 Series.

    min/max 열이 있는 지표는 그 값으로, 없으면 평균으로 판정한다.
    """
    cols = WORST_COLS.get(field)
    if not cols or not all(c in frame.columns for c in cols):
        v = pd.to_numeric(frame.get(field), errors="coerce")
        return v.map(lambda x: spec_verdict(x, spec)), pd.Series("평균", index=frame.index)
    lo_v = pd.to_numeric(frame[cols[0]], errors="coerce")
    hi_v = pd.to_numeric(frame[cols[1]], errors="coerce")
    lo, hi = spec.get("min"), spec.get("max")
    out = pd.Series("적합", index=frame.index)
    why = pd.Series("최악값", index=frame.index)
    unknown = lo_v.isna() & hi_v.isna()
    if lo is not None:
        bad = lo_v.notna() & (lo_v < lo)
        out[bad] = "이탈"
        why[bad] = lo_v[bad].map(lambda x: f"최소 {x:g} < {lo:g}")
    if hi is not None:
        bad = hi_v.notna() & (hi_v > hi) & (out != "이탈")
        out[bad] = "이탈"
        why[bad] = hi_v[bad].map(lambda x: f"최대 {x:g} > {hi:g}")
    out[unknown] = "미상"
    why[unknown] = "값없음"
    if not spec:
        out[:] = "미상"
    return out, why


def spec_label(spec):
    lo, hi = spec.get("min"), spec.get("max")
    if lo is not None and hi is not None:
        return f"{lo:g} ~ {hi:g}"
    if lo is not None:
        return f"≥ {lo:g}"
    if hi is not None:
        return f"≤ {hi:g}"
    return "—"


def _spec_position(pred, lo, hi, band):
    """예측 + CV 오차 참고 범위의 규격 대비 위치 (3단계, 확정 판정 아님)."""
    if lo is None and hi is None:
        return "규격 미확정"
    p_lo, p_hi = pred - band, pred + band
    if (lo is not None and p_hi < lo) or (hi is not None and p_lo > hi):
        return "규격 이탈 가능성"
    if (lo is None or p_lo >= lo) and (hi is None or p_hi <= hi):
        return "규격 범위 내 예측"
    return "판정 불확실"
NUMERIC = set(meta.get("numeric_cols", []))
DT = set(meta.get("datetime_cols", []))


def _fmt(v, nd=2):
    return "—" if v is None or pd.isna(v) else f"{v:,.{nd}f}"


def _fmt_cell(col, v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return "—"
    if col in DT:
        return pd.to_datetime(v).strftime("%Y-%m-%d %H:%M") if not pd.isna(pd.to_datetime(v, errors="coerce")) else "—"
    if col in NUMERIC:
        try:
            return f"{float(v):,.3g}"
        except (TypeError, ValueError):
            return str(v)
    return str(v)


# ---------------------------------------------------------------- 사이드바
with st.sidebar:
    st.markdown("### 내화물 제조\n#### AI 품질분석 시스템")
    st.caption("POC v1.0")
    # 일반 사용자는 「품질분석 · Lot 조회 · 제품검사 조회」 3개(2026-12-15 2개 → 12-17 제품검사 조회 더함). 관리자는 전체 + 「관리자」(2026-11-25).
    # 숨긴 화면의 코드는 그대로 둔다 — 메뉴에서만 뺀다. 이 PC(localhost) 로그인 없는 접속은 관리자 아님 → 3개.
    _menus = ["품질분석", "Lot 조회", "제품검사 조회"]   # 12-16 사용자 결정: 「대시보드」 → 「품질분석」 · 12-17 사용자 결정: 「제품검사 조회」 일반 공개
    if CURRENT_USER.get("관리자"):
        _menus += ["통계 분석", "불량 원인 분석", "규격 적합 분석", "조건 관리범위", "품질 예측",
                   "데이터 관리", "모델 성능", "시스템 관리", "관리자"]   # 「재생원료 수불」은 품질분석 맨 끝으로 옮김(12-16)
    menu = st.radio("메뉴", _menus, label_visibility="collapsed")
    _host = auth.allowed_host(st.context.headers.get("Host") or "")
    if CURRENT_USER.get("사번"):
        st.caption(f"👤 {CURRENT_USER.get('이름') or CURRENT_USER['사번']} · {CURRENT_USER.get('부서', '')}"
                   + (" · 관리자" if CURRENT_USER.get("관리자") else ""))
        st.markdown(f"[로그아웃](http://{_host}:{auth.RELAY_PORT}/auth/logout?next={_host})")
    else:
        st.caption("👤 이 PC 접속 (로그인 없이 열람)")
        st.markdown(f"[EP 로그인]({auth.login_url(_host)}) — 관리자 메뉴용")
    st.divider()
    st.markdown("**필터 (공통)**")

    products = sorted(df["제품"].dropna().unique().tolist()) if "제품" in df else []
    excluded = (sorted(df.loc[df["통계제외"] == "Y", "제품"].dropna().unique().tolist())
                if "통계제외" in df else [])
    main_products = [p for p in products if p not in excluded]
    # 제품은 공장·Shape·Recipe 처럼 다중 선택이다. 비우면 전체.
    # 규격(quality_specs)은 제품별로 다르므로, 2개 이상 고르면 규격 판정을 하지 않고
    # 측정값만 보여준다 — 서로 다른 규격을 한 판정선에 섞으면 적합률이 뜻을 잃는다.
    default_products = [DEFAULT_PRODUCT] if DEFAULT_PRODUCT in products else []
    # 제품 이름 옆 (n) = 지금 고른 공장 · 기간에 든 로트 수, 많은 순 정렬(2026-12-01 사용자 결정 · 0개도 남김).
    # 공장 · 기간 칸은 제품 칸 아래에 있어 지난 실행 값을 쓴다 — 바뀌면 아래에서 한 번 더 실행해 숫자를 맞춘다.
    cnt_basis = st.session_state.get("_product_cnt_basis") or (
        (DEFAULT_PLANT,) if "공장" in df and DEFAULT_PLANT in set(df["공장"].dropna()) else (),
        (str(DEFAULT_DATE_FROM), None))
    product_cnt = _product_lot_counts(cnt_basis)
    products = sorted(products, key=lambda p: (-product_cnt.get(p, 0), p))
    # 괄호 숫자(라벨)가 바뀐 실행에서는 고른 값을 다시 넣어 브라우저 쪽 선택을 새 라벨로 맞춘다(2026-12-01 사용자 발견).
    # 브라우저는 선택을 「라벨 글자」로 기억하는데, 라벨이 「M-25FR (262)」→「M-25FR (707)」로 바뀌어도 서버가 값을
    # 다시 보내지 않으면 브라우저는 옛 라벨을 쥐고 있다가 다음 조작(그래프 그리기 등) 때 그 옛 라벨을 보내고,
    # 서버는 새 라벨 목록에서 그 글자를 못 찾아 선택을 비운다 → 제품 칸이 비고 전체 데이터로 그려졌다.
    _cnt_sig = tuple(sorted(product_cnt.items()))
    if st.session_state.get("_product_cnt_sig") not in (None, _cnt_sig) and "sb_products" in st.session_state:
        st.session_state["sb_products"] = [p for p in st.session_state["sb_products"] if p in products]
    st.session_state["_product_cnt_sig"] = _cnt_sig
    sel_products = st.multiselect(
        "제품", products, default=default_products,
        format_func=lambda p: f"{p} ({product_cnt.get(p, 0):,})",
        # key 고정 — 없으면 괄호 숫자 · 순서가 바뀔 때마다 새 칸으로 여겨 기본값(M-25FR)으로 되돌아간다(12-01 시험에서 발견)
        key="sb_products",
        help=(f"기본 {DEFAULT_PRODUCT}. 제품별 자재코드 체계로 구분 (config.products). "
              "비우면 전체입니다. 여러 제품을 고르면 규격이 서로 달라 "
              "적합 판정을 하지 않고 측정값만 표시합니다. "
              + (f"통계제외 로트가 있는 제품: {', '.join(excluded)}(그 로트만 빠짐 — 아래 체크)" if excluded else "")
              + " 괄호 = 지금 고른 공장 · 기간의 로트 수(로트+shape 1개 = 1). 많은 순으로 정렬합니다."),
    )
    # 아래 화면들이 쓰는 단일 라벨 — 1개 선택이면 그 제품, 그 밖에는 (전체)
    sel_product = sel_products[0] if len(sel_products) == 1 else "(전체)"
    multi_product = len(sel_products) > 1
    hide_excluded = True
    if excluded:
        # 체크 글 · 도움말 = 실제 제외 까닭(2026-12-14 사용자 요청 — 「확인필요 제품」이라던 옛 글을 고침).
        # 제품 전체가 아니라 그 제품의 일부 로트만 빠진다(분석제외_사유 — 품질관리 재질별 배합이력의 바인더 원료 근거, LOG 79).
        _ex = df[df["통계제외"] == "Y"]
        _n_ex = _ex.groupby("제품").size()
        _why = (_ex["분석제외_사유"].fillna("(사유 없음)").value_counts() if "분석제외_사유" in _ex.columns
                else pd.Series(dtype=int))
        hide_excluded = st.checkbox(
            f"통계제외 로트 숨기기 ({len(_ex):,}로트 · " + ", ".join(f"{p} {n}" for p, n in _n_ex.items()) + ")",
            value=True,
            help=("제품 전체가 아니라 아래 까닭의 로트만 통계 · 그래프에서 뺍니다(행은 보존 · 끄면 다시 들어감). "
                  "근거 = 품질관리 재질별 배합이력의 그 배합 바인더 원료 · 로트마다 「분석제외_사유」 칸.\n\n"
                  + "\n".join(f"- {k} {v}로트" for k, v in _why.items())
                  + "\n\n시험 제조 = 시험용 바인더 원료(SANX_L2 · SANX_P_CA-SA · 1002698)를 쓴 배합(2024-03 ~ 2025-01 시험 생산). "
                  "그 밖 바인더 = 일반 바인더(KRM-328 · PN_L/P)가 아닌 바인더. 한 로트에 시험 배합과 일반 배합이 함께 적혀 있으면 "
                  "로트째 뺍니다. 괄호 = 제품별 빠지는 로트 수."),
        )

    # 공장(B5·B6·B7): 성형검사 원본에 3개 공장이 함께 들어 있다(B7 약 40%).
    # 성형 모니터링은 B7 전용이라 충진깊이·성형치수가 있는 로트는 모두 B7 이다.
    # 그래서 기본값을 B7 로 둔다 — 4그룹 연결성이 가장 좋고 분석 가능 지표가 가장 많다.
    # Shape·Recipe 처럼 여러 공장을 골라 비교할 수 있게 다중 선택으로 둔다.
    plants = sorted(p for p in df["공장"].dropna().unique().tolist() if p) if "공장" in df else []
    sel_plants = []
    if len(plants) > 1:
        default_plants = [DEFAULT_PLANT] if DEFAULT_PLANT in plants else []
        sel_plants = st.multiselect(
            "공장", plants, default=default_plants,
            help=f"기본 {DEFAULT_PLANT} — 4그룹 연결성이 가장 좋아 분석 가능한 지표가 많습니다. "
                 "여러 공장을 고르거나 전부 비우면(= 전체) 함께 봅니다. G3 성형기명으로 판별하며 "
                 "한 로트가 두 공장에 걸친 사례는 없습니다. "
                 "충진깊이·성형치수는 B7 에만 기록됩니다(모니터링이 B7 전용).")

    shape_pool = df if not sel_products else df[df["제품"].isin(sel_products)]
    if sel_plants:
        shape_pool = shape_pool[shape_pool["공장"].isin(sel_plants)]

    # 바인더유형: 일액형(액상 1종)·이액형(액상+파우더). 대기시간→충진깊이 관계가
    # 일액형에서만 나타나므로 유형을 갈라 보는 쓰임이 있다. '혼재'는 배합 결합이
    # 두 유형에 걸친 경우이고 '미상·미매핑'은 근거가 없는 경우다.
    binders = (sorted(x for x in shape_pool["바인더유형"].dropna().unique().tolist() if x)
               if "바인더유형" in shape_pool else [])
    sel_binders = []
    if len(binders) > 1:
        sel_binders = st.multiselect(
            "바인더 유형", binders, default=[],
            help="일액형=액상 1종, 이액형=액상+파우더. 비우면 전체입니다. "
                 "혼재=배합 결합이 두 유형에 걸침, 미상=배합 공란. "
                 "혼련물 대기시간이 충진깊이를 낮추는 관계는 일액형에서만 보입니다.")
        if sel_binders:
            shape_pool = shape_pool[shape_pool["바인더유형"].isin(sel_binders)]

    # 혼련기: B7 #1~#4. 로트의 97% 는 혼련기 1대에서 나온다. 여러 대에 걸친 로트는
    # '복수(#1+#4)', 혼련 기록이 없는 로트는 '미상' 이다. B5·B6 는 혼련 데이터가 없어 전부 미상.
    mixers = (sorted(x for x in shape_pool["혼련기"].dropna().unique().tolist() if x)
              if "혼련기" in shape_pool else [])
    sel_mixers = []
    if len(mixers) > 1:
        sel_mixers = st.multiselect(
            "혼련기", mixers, default=[],
            help="B7 혼련기 #1~#4. 비우면 전체입니다. 복수=로트를 여러 혼련기에서 나눠 만든 경우, "
                 "미상=혼련 기록 없음(B5·B6 포함). 열풍로 온도는 #3·#4 만 계측합니다.")
        if sel_mixers:
            shape_pool = shape_pool[shape_pool["혼련기"].isin(sel_mixers)]

    valid_dates = shape_pool["_생산시각"].dropna()
    dmin = valid_dates.min().date() if not valid_dates.empty else None
    dmax = valid_dates.max().date() if not valid_dates.empty else None
    # 기본 기간 = 2026-01-01 ~ 데이터 마지막 날(2026-12-01 사용자 결정 · 모든 메뉴에 걸린다).
    # 고른 재질 · 공장에 2026 데이터가 없으면 전체 기간을 기본으로 둔다.
    dstart = max(dmin, DEFAULT_DATE_FROM) if dmin and dmax and dmax >= DEFAULT_DATE_FROM else dmin
    # key 고정(2026-12-01) — 없으면 공장 · 혼련기를 바꿔 데이터 범위(min · max)가 달라질 때마다 새 칸으로 여겨
    # 고른 기간을 버리고 기본값(2026-01-01~)으로 되돌린다. 고른 기간이 새 범위 밖이면 범위 안으로 잘라 맞춘다.
    if dmin:
        prev = st.session_state.get("sb_dates")
        if isinstance(prev, (list, tuple)) and prev:
            p0 = prev[0]
            p1 = prev[1] if len(prev) == 2 else prev[0]
            c0, c1 = min(max(p0, dmin), dmax), min(max(p1, dmin), dmax)
            if p1 < dmin or p0 > dmax:
                # 고른 기간이 새 데이터 범위와 전혀 겹치지 않으면 하루로 짜부라뜨리지 않고 그 조건의 기본 기간으로
                c0, c1 = dstart, dmax
            if (c0, c1) != (p0, p1) and len(prev) == 2:
                st.session_state["sb_dates"] = (c0, c1)
                st.session_state["_date_clip_note"] = ((c0, c1),
                                                       f"기간을 데이터 범위({dmin} ~ {dmax})에 맞췄습니다: {p0} ~ {p1} → {c0} ~ {c1}")
            elif len(prev) == 1 and p0 != c0:
                st.session_state["sb_dates"] = (c0,)
    date_range = st.date_input("기간", value=(dstart, dmax), min_value=dmin, max_value=dmax, key="sb_dates",
                               help="기본은 2026-01-01 부터 데이터 마지막 날까지입니다(그 재질에 2026 데이터가 없으면 전체 기간). "
                                    "전체 기간을 보려면 시작일을 앞으로 옮기세요. 공장 · 제품을 바꿔도 고른 기간은 유지되고, "
                                    "새 데이터 범위 밖이면 범위 안으로 잘라 맞춥니다.") if dmin else None
    # 맞춘 기간이 그대로인 동안만 안내를 보인다(사용자가 기간을 다시 고르면 사라짐 · 제품 칸 숫자 맞추기 다시 실행에도 남음)
    _clip = st.session_state.get("_date_clip_note")
    if _clip and isinstance(date_range, (list, tuple)) and tuple(date_range) == tuple(_clip[0]):
        st.caption("📅 " + _clip[1])
    elif _clip:
        st.session_state.pop("_date_clip_note", None)
    # 제품 칸 (n) 의 기준(공장 · 기간)이 이번 실행에서 바뀌었으면 한 번 더 실행해 숫자를 맞춘다(한 번만 — 값이 같아지면 멈춘다)
    _dr = tuple(str(x) for x in date_range) if isinstance(date_range, (list, tuple)) else ()
    # 기간을 고르는 중(시작일만 고름)이면 그대로 둔다. 숫자가 실제로 달라질 때만 다시 실행한다.
    # 다시 실행은 사용자 조작 한 번에 **한 번만** — 기간 칸은 고른 제품에 따라 기본값 · 범위가 바뀌어 새 칸으로 다시 만들어지므로,
    # 제품을 바꾸면 기간 값이 흔들려 맞추기를 끝없이 되풀이할 수 있다(12-01 시험에서 발견). 숫자가 한 번 늦게 맞을 수는 있어도 멈추지 않는다.
    _just_reran = st.session_state.pop("_product_cnt_rerun", False)
    if len(_dr) == 2:
        _basis_now = (tuple(sel_plants), (_dr[0], _dr[1]))
        if _basis_now != cnt_basis:
            st.session_state["_product_cnt_basis"] = _basis_now
            # 「그래프 그리기」를 누른 실행에서는 다시 실행하지 않는다 — 다시 실행하면 버튼 누름이 사라져
            # 첫 번째 누름이 헛누름이 된다(12-01 브라우저 시험). 숫자는 다음 조작 때 맞춰진다.
            _pressed = any(bool(st.session_state.get(k)) for k in ("trend_g1_draw", "trend_g2_draw"))
            if not _just_reran and not _pressed and _product_lot_counts(_basis_now) != product_cnt:
                st.session_state["_product_cnt_rerun"] = True
                st.rerun()

    shapes = sorted(shape_pool["표준shape"].dropna().unique().tolist())
    sel_shapes = st.multiselect("Shape (형상)", shapes, default=[])
    recipes = sorted(x for x in shape_pool["배합"].dropna().unique().tolist() if x)
    sel_recipes = st.multiselect("Recipe (배합)", recipes, default=[])

    sel_states = st.multiselect("Lot 상태", STATE_LABELS, default=STATE_LABELS)
    min_quality = st.slider("데이터 품질 점수 (최소)", 0, 100, 0, step=5)

    # 선택 제품의 규격으로 교체 (미확정 제품은 빈 규격 → 적합 판정하지 않음)
    # 2개 이상 고른 경우도 빈 규격 — 서로 다른 규격을 한 판정선에 섞지 않는다.
    SPECS = {} if multi_product else specs_for(sel_product)
    pending_note = PRODUCT_PENDING.get(sel_product) if not multi_product else None
    if multi_product:
        st.warning(f"**제품 {len(sel_products)}개 동시 선택** — 제품별 규격이 달라 "
                   "적합 판정을 하지 않고 측정값만 표시합니다.", icon="⚠️")
    elif pending_note:
        st.warning(f"**{sel_product} 규격 미확정** — 적합 판정을 하지 않고 측정값만 표시합니다.", icon="⚠️")
    with st.expander("품질 규격 (로트에 적용된 규격)"):
        if multi_product:
            st.caption("제품을 하나만 선택하면 그 제품의 규격으로 적합 판정을 합니다. "
                       f"규격 확정 제품: {BASE_PRODUCT}"
                       + (f" · 미확정: {', '.join(PRODUCT_PENDING)}" if PRODUCT_PENDING else ""))
        elif pending_note:
            st.caption(_md_safe(pending_note))
        elif sel_product == "(전체)" and PRODUCT_PENDING:
            st.caption("_전체 보기의 적합 판정은 "
                       f"{BASE_PRODUCT} 규격 기준입니다._ 규격 미확정 제품: "
                       + ", ".join(PRODUCT_PENDING))
        if not multi_product:
            st.caption("_필터에 걸린 로트에 실제로 적용된 규격 — 괄호 = 로트 수. 출처는 Lot 조회 상세 참고._")
            SIDEBAR_SPEC_SLOT = st.container()
        if SPEC_DOC.get("pending"):
            st.caption("_미확정 항목:_ " + _md_safe(" / ".join(SPEC_DOC["pending"])))

    st.divider()
    steps = manifest.get("steps", [])
    ok = bool(steps) and all(s.get("status") in ("PASS", "OK", "SKIP") for s in steps)
    skipped = [s for s in steps if s.get("status") == "SKIP"]
    label = "✅ 전부 PASS" if ok else "⚠️ 확인 필요"
    if ok and skipped:
        label = f"✅ 전부 PASS · SKIP {len(skipped)}"
    st.markdown(f"**파이프라인 검증** &nbsp; {label}")
    if skipped:
        # SKIP 을 조용히 넘기면 '왜 빠졌는지' 가 묻힌다. 사유를 펼쳐 볼 수 있게 둔다.
        with st.expander(f"건너뛴 단계 {len(skipped)}개"):
            for s in skipped:
                st.caption(f"**{s.get('name')}** — {_md_safe(s.get('detail') or '사유 미기록')}")
    if not ok:
        failed = [s.get("name") for s in steps if s.get("status") not in ("PASS", "OK", "SKIP")]
        st.caption("실패 단계: " + ", ".join(failed))
    st.caption(f"최종 실행: {manifest.get('run_at', '—')}")
    st.caption(f"Dataset: {meta['path'].split('outputs')[-1]}")

# ---------------------------------------------------------------- 필터 적용
def _apply_filters(frame, products, binders, mixers, plants, dates, shapes, recipes, states, minq, hide_ex):
    """사이드바 필터 → 로트 Dataset. 품질 Trend 가 「그래프 그리기」 때 저장한 필터로 다시 거를 때도 쓴다."""
    out = frame
    if products:
        out = out[out["제품"].isin(products)]
        if hide_ex and "통계제외" in out and not set(products) & set(excluded):
            # 통계제외 제품을 명시적으로 고른 경우가 아니면 숨긴다
            out = out[out["통계제외"] != "Y"]
    elif hide_ex and "통계제외" in out:
        # 전체 보기에서도 통계제외 로트(시험 제조 · 그 밖 바인더)는 기본 제외 (수치 통계 오염 방지)
        out = out[out["통계제외"] != "Y"]
    if binders:
        out = out[out["바인더유형"].isin(binders)]
    if mixers:
        out = out[out["혼련기"].isin(mixers)]
    if plants:
        out = out[out["공장"].isin(plants)]
    if dates and isinstance(dates, (list, tuple)) and len(dates) == 2 and dates[0]:
        lo, hi = pd.Timestamp(dates[0]), pd.Timestamp(dates[1]) + pd.Timedelta(days=1)
        out = out[(out["_생산시각"].isna()) | ((out["_생산시각"] >= lo) & (out["_생산시각"] < hi))]
    if shapes:
        out = out[out["표준shape"].isin(shapes)]
    if recipes:
        out = out[out["배합"].isin(recipes)]
    if states:
        out = out[out["연결상태"].isin(states)]
    return out[out["데이터품질점수"].fillna(0) >= minq]


f = _apply_filters(df.copy(), sel_products, sel_binders, sel_mixers, sel_plants, date_range, sel_shapes,
                   sel_recipes, sel_states, min_quality, hide_excluded)

# 품질 Trend — 「그래프 그리기」 때 저장하는 사이드바 필터(이 이름들이 그대로 모듈 전역 이름이다)
TREND_FILTER_NAMES = ("sel_products", "sel_binders", "sel_mixers", "sel_plants", "date_range", "sel_shapes",
                      "sel_recipes", "sel_states", "min_quality", "hide_excluded")


def _trend_filter_state():
    g = globals()
    st_ = {}
    for n in TREND_FILTER_NAMES:
        v = g.get(n)
        if n == "date_range" and isinstance(v, (list, tuple)):
            v = tuple(str(x) for x in v)
        elif isinstance(v, list):
            v = tuple(v)
        st_[n] = v
    return st_


def _trend_filter_text(fl):
    def _l(v):
        return " · ".join(map(str, v)) if v else "전체"
    dr = fl.get("date_range")
    dtxt = f"{dr[0]} ~ {dr[1]}" if isinstance(dr, (list, tuple)) and len(dr) == 2 else (str(dr[0]) if dr else "전체")
    parts = [f"제품 {_l(fl.get('sel_products'))}", f"공장 {_l(fl.get('sel_plants'))}", f"기간 {dtxt}"]
    for n, lab in (("sel_shapes", "Shape"), ("sel_recipes", "Recipe"), ("sel_binders", "바인더"), ("sel_mixers", "혼련기")):
        if fl.get(n):
            parts.append(f"{lab} {_l(fl[n])}")
    if set(fl.get("sel_states") or ()) != set(STATE_LABELS):
        parts.append(f"Lot 상태 {_l(fl.get('sel_states'))}")
    if fl.get("min_quality"):
        parts.append(f"품질 점수 ≥ {fl['min_quality']}")
    return " / ".join(parts)


def _trend_frame(fl):
    dr = fl.get("date_range")
    dates = tuple(pd.Timestamp(x).date() for x in dr) if isinstance(dr, (list, tuple)) else dr
    return _apply_filters(df.copy(), list(fl["sel_products"] or []), list(fl["sel_binders"] or []),
                          list(fl["sel_mixers"] or []), list(fl["sel_plants"] or []), dates,
                          list(fl["sel_shapes"] or []), list(fl["sel_recipes"] or []), list(fl["sel_states"] or []),
                          fl["min_quality"], fl["hide_excluded"])


class _trend_scope:
    """그리는 동안만 모듈 전역(f · 사이드바 필터)을 저장된 값으로 바꿔 끼운다 — 품질 Trend 그리기 코드
    (_points · _pi_view · _step_lines …)는 전역을 읽으므로, 저장된 필터로 그리려면 이 방법이 가장 적게 고친다.
    끝나면(오류가 나도) 원래 값으로 되돌린다."""

    def __init__(self, frame, fl):
        self.frame, self.fl, self.saved = frame, fl, {}

    def __enter__(self):
        g = globals()
        for n in ("f",) + TREND_FILTER_NAMES:
            self.saved[n] = g.get(n)
        g["f"] = self.frame
        for n in TREND_FILTER_NAMES:
            v = self.fl.get(n)
            if n == "date_range" and isinstance(v, (list, tuple)):
                v = tuple(pd.Timestamp(x).date() for x in v)
            elif isinstance(v, tuple):
                v = list(v)
            g[n] = v
        return self

    def __exit__(self, *exc):
        globals().update(self.saved)
        return False


# ---------------------------------------------------------------- 로트 판정 = Dataset 판정 열 (2026-12-01 ③-B)
# 판정은 파이프라인(core/lot_specs)이 로트마다 그 로트에 적용된 규격으로 한 번만 낸다 — 대시보드는 다시 판정하지 않는다.
# 판정_<항목> = 사내 판정(로트에 연결된 시료 전체 · 물성 3개 최악값). 고객사 판정은 고객판정_<항목>(Lot 조회에만 표시).
# 규격 = 규격_<항목>_하한/상한/출처(MES 규격 행 · quality_specs(임시) · quality_specs). 단위만 quality_specs 에서 가져온다.
SPEC_UNITS = {k: (v or {}).get("unit", "") for k, v in BASE_SPECS.items()}
# 항목 순서 = quality_specs 기준 규격 순서(소지비중 → 물성 → 화학 → 입도) — 화면 선택 상자의 기본값이 예전과 같게
SPEC_FIELDS_ALL = ([c for c in BASE_SPECS if c in SPEC_TIER]
                   + [c for c in CORE_FINAL_SPECS + AUX_FINAL_SPECS + GATE_SPECS if c not in BASE_SPECS])


def _sshort(field):
    return str(field).replace("_평균", "")


def lot_verdict(frame, field):
    """로트 판정 Series(적합 / 이탈 / 미상). 제품을 여러 개 고르면 판정하지 않는다(전부 미상 — 사용자 결정 유지)."""
    col = f"판정_{_sshort(field)}"
    if multi_product or col not in frame.columns:
        return pd.Series("미상", index=frame.index)
    return frame[col].fillna("미상").astype(str)


def lot_spec(frame, field):
    """로트마다 적용된 규격 → (하한 Series, 상한 Series, 출처 Series)."""
    s = _sshort(field)
    nan = pd.Series(float("nan"), index=frame.index)
    lo = pd.to_numeric(frame[f"규격_{s}_하한"], errors="coerce") if f"규격_{s}_하한" in frame.columns else nan
    hi = pd.to_numeric(frame[f"규격_{s}_상한"], errors="coerce") if f"규격_{s}_상한" in frame.columns else nan
    src = (frame[f"규격_{s}_출처"].fillna("").astype(str) if f"규격_{s}_출처" in frame.columns
           else pd.Series("", index=frame.index))
    return lo, hi, src


def _nz(v):
    return None if v is None or pd.isna(v) else float(v)


def spec_pairs(frame, field):
    """필터된 로트에 적용된 (하한, 상한) 쌍 → [((하한, 상한), 로트수), …] 많은 순."""
    lo, hi, _ = lot_spec(frame, field)
    has = lo.notna() | hi.notna()
    return Counter((_nz(a), _nz(b)) for a, b in zip(lo[has], hi[has])).most_common()


def spec_text(frame, field, with_unit=True, max_items=3):
    """규격 표시 문구 — 한 가지면 '1 ~ 4 %', 여러 가지면 '1 ~ 4 (120) · 1 ~ 4.4 (3)'. 없으면 '—'."""
    pairs = spec_pairs(frame, field)
    if not pairs:
        return "—"
    if len(pairs) == 1:
        t = spec_label({"min": pairs[0][0][0], "max": pairs[0][0][1]})
    else:
        t = " · ".join(f"{spec_label({'min': a, 'max': b})} ({n:,})" for (a, b), n in pairs[:max_items])
        if len(pairs) > max_items:
            t += f" 외 {len(pairs) - max_items}종"
    unit = SPEC_UNITS.get(field, "")
    return f"{t} {unit}".strip() if with_unit else t


def spec_mode(frame, field):
    """가장 많이 적용된 규격 하나 → {'min', 'max', 'unit', 'n_kinds'} 또는 None (예측값처럼 값 하나를 대 볼 때)."""
    pairs = spec_pairs(frame, field)
    if not pairs:
        return None
    (a, b), _n = pairs[0]
    return {"min": a, "max": b, "unit": SPEC_UNITS.get(field, ""), "n_kinds": len(pairs)}


def spec_fields(frame, fields=None):
    """판정할 규격 항목 — 판정 열이 있고, 필터된 로트 중 규격이 적용된 로트가 하나라도 있는 항목(정의 순서)."""
    if multi_product:
        return []
    out = []
    for c in (fields if fields is not None else SPEC_FIELDS_ALL):
        if c not in frame.columns or f"판정_{_sshort(c)}" not in frame.columns:
            continue
        lo, hi, _ = lot_spec(frame, c)
        if (lo.notna() | hi.notna()).any():
            out.append(c)
    return out


# 사이드바 「품질 규격」 칸 채우기 — 필터 적용 뒤라야 로트에 적용된 규격을 셀 수 있다
if not multi_product:
    with SIDEBAR_SPEC_SLOT:
        _sf = spec_fields(f)
        if not _sf:
            st.caption("필터에 걸린 로트에 적용된 규격이 없습니다(규격 미확정 · 제품검사 미연결).")
        for _c in _sf:
            st.caption(f"**{_sshort(_c)}** {spec_text(f, _c)}  ·  {SPEC_TIER.get(_c, '')}")


def _out_of_spec(values, lo, hi):
    """값 Series 와 로트별 규격 → (하한미달 bool, 상한초과 bool). 규격이 비면 False."""
    v = pd.to_numeric(values, errors="coerce")
    return (lo.notna() & (v < lo)).fillna(False), (hi.notna() & (v > hi)).fillna(False)


def _mean(col):
    return f[col].dropna().mean() if col in f else None


# 상관 분석에서 형상·설비 효과를 제거할 때 쓰는 그룹 키.
# 충진깊이는 형상에 따라 62~291 로 4.7배 차이나므로, 형상을 섞은 상관은
# "무엇을 만들었는지"가 만든 값이 된다(깊이↔압축강도가 -0.08 로 부호까지 뒤집힘).
# 같은 형상·설비 안에서의 편차만 보면 공정 변동끼리의 관계가 드러난다(+0.34).
# 공장(B5·B6·B7)도 넣는다 — 소지비중 적합률이 공장별로 50~62% 로 갈려
# 공장을 섞으면 설비 능력 차이가 상관에 실린다. 규격 자체는 공장별로 같다.
GROUP_KEYS = [k for k in ("공장", "표준shape", "G2설비코드") if k in df.columns]
MIN_GROUP_N = 5  # 이보다 작은 그룹은 편차가 불안정해 제외


def _group_demean(frame, cols, min_n=MIN_GROUP_N):
    """형상·설비 그룹 평균을 뺀 편차 프레임. (편차프레임, 사용행수, 그룹수) 반환."""
    keys = [k for k in GROUP_KEYS if k in frame.columns]
    if not keys:
        return frame[cols].copy(), len(frame), 0
    sub = frame.dropna(subset=keys).copy()
    size = sub.groupby(keys)[keys[0]].transform("size")
    sub = sub[size >= min_n]
    if sub.empty:
        return sub[cols].copy(), 0, 0
    out = pd.DataFrame(index=sub.index)
    for c in cols:
        out[c] = sub[c] - sub.groupby(keys)[c].transform("mean")
    return out, len(sub), int(sub.groupby(keys).ngroups)


def _knead_wait_block(key: str, compact: bool = False, height: int | None = None):
    """혼련물 대기시간 → 상대충진 블록 (대시보드·통계분석 공용 · 2026-12-15 사용자 요청 — 충진깊이 편차 → 상대충진).

    상대충진(타) = 그 타 충진비율 / 같은 제품 · 형상 충진비율 중앙값(성형 1타 화면과 같은 값 · 1.0 = 그 형상의 보통 충진).
    형상 대비 ×1.3 밖(계측 이상치 · 성형 1타 화면과 같은 규칙)은 뺀다.

    별도 산출물(타 단위)을 읽어 그린다. Dataset 에는 없는 지표다 —
    대기시간 변동의 35% 가 로트 안에서 생기고 관계도 로트 내에서만 나타나
    로트 평균으로 누르면 사라지기 때문이다.
    """
    db_key = _shot_db_key()   # 성형 1타 조회용 DB(C1) — 있으면 고른 로트 · 재고 상한 이하만 꺼낸다
    wait = knead_wait_meta() if db_key else _knead_wait()
    if not wait or (not db_key and not wait.get("shots")):
        st.caption("혼련 대기시간 산출물이 없습니다. `run_pipeline.py` 를 실행하세요.")
        return
    sc = wait.get("scope", {})

    # 사이드바 필터(제품·공장·shape)를 타 단위에도 적용한다
    # 재고 상한은 산출물 scope 에서 읽는다(파이프라인 WAIT_CAP_H 와 자동 일치).
    # 키 형태: "4h초과_타" → 앞의 숫자만 뽑는다.
    cap = next((float(m.group(1)) for k in sc
                if (m := re.match(r"^([\d.]+)h초과_타$", k))), 4.0)
    lots = set(f["로트번호"].astype(str)) if "로트번호" in f.columns else None
    if db_key:
        sw = _knead_wait_db(db_key, tuple(sorted(lots)) if lots is not None else None, cap)["shots"].copy()
    else:
        h = {n: i for i, n in enumerate(wait["shot_headers"])}
        rows = [r for r in wait["shots"] if r[h["혼련물대기시간h"]] <= cap
                and (lots is None or str(r[h["로트번호"]]) in lots)]
        sw = pd.DataFrame(rows, columns=wait["shot_headers"])
    if len(sw) < 100:
        st.caption(f"현재 필터에 해당하는 타가 {len(sw):,}개로 적어 표시하지 않습니다. "
                   "사이드바 필터를 넓혀 주세요.")
        return

    # 상대충진(타) — 조회용 파일이면 성형 1타 값이 붙어 온다. 예전 run(JSON 길)은 같은 정의로 여기서 셈한다
    # (같은 제품 · 형상 충진비율 중앙값 — 대기시간이 산출된 타 기준이라 성형 1타 값과 조금 다를 수 있다)
    if "상대충진(타)" not in sw.columns:
        med = sw.groupby(["제품", "표준shape"])["충진비율"].transform("median")
        sw["상대충진(타)"] = sw["충진비율"] / med.where(med > 0)
        sw["_무효_상대충진(타)"] = (sw["상대충진(타)"] > FILL_REL_CAP) | (sw["상대충진(타)"] < 1 / FILL_REL_CAP)
    n_bad = int(sw["_무효_상대충진(타)"].fillna(False).sum())
    sw = sw[~sw["_무효_상대충진(타)"].fillna(False) & sw["상대충진(타)"].notna()]
    edges = [e for e in [0, .5, 1, 2, 3, 4, 6, 8] if e < cap] + [cap]
    names = {0.5: "≤30분", 1: "30-60분", 2: "1-2h", 3: "2-3h", 4: "3-4h",
             6: "4-6h", 8: "6-8h"}
    labels = [names.get(hi, f"{edges[i]:g}-{hi:g}h")
              for i, hi in enumerate(edges[1:])]
    sw["구간"] = pd.cut(sw["혼련물대기시간h"], edges,
                      labels=labels, include_lowest=True)

    # 바인더유형은 Dataset 에만 있으므로 로트로 붙인다
    if "바인더유형" in f.columns:
        bmap = f.drop_duplicates("로트번호").set_index("로트번호")["바인더유형"]
        sw["바인더유형"] = sw["로트번호"].astype(str).map(bmap)
    else:
        sw["바인더유형"] = "(미상)"

    opts = [b for b in ["일액형", "이액형"] if (sw["바인더유형"] == b).sum() >= 100]
    _bopts = ["(전체)"] + opts
    _bdef = _bopts.index("일액형") if (key == "dash" and "일액형" in _bopts) else 0   # 품질분석 칸 기본 = 일액형(12-16 사용자 결정)
    pick = st.selectbox("바인더유형", _bopts, index=_bdef, key=f"{key}_binder",
                        help="일액형(액상 1종)은 대기 중 마르기 쉽고, 이액형(액상+파우더)은 "
                             "파우더가 수분을 잡아 둔감합니다. 데이터도 그렇게 갈립니다.")
    view = sw if pick == "(전체)" else sw[sw["바인더유형"] == pick]

    agg = (view.groupby("구간", observed=True)
           .agg(타수=("상대충진(타)", "size"), 상대충진=("상대충진(타)", "mean")).reset_index())
    agg["비율%"] = (agg["타수"] / len(view) * 100).round(1)
    if agg.empty:
        st.caption("구간별 집계를 만들 데이터가 없습니다.")
        return

    r = view["혼련물대기시간h"].corr(view["상대충진(타)"])
    lo_, hi_ = float(agg["상대충진"].min()), float(agg["상대충진"].max())
    pad = max(0.005, (max(hi_, 1) - min(lo_, 1)) * 0.25)
    agg["_바닥"] = 1.0   # 막대 = 1.0(그 형상의 보통 충진)에서 위아래로
    bars = alt.Chart(agg).mark_bar().encode(
        x=alt.X("구간:N", title=None, sort=labels, axis=alt.Axis(labelAngle=-30, labelLimit=0)),
        y=alt.Y("상대충진:Q", title="상대충진(타) 평균 (1.0 = 그 형상의 보통)",
                scale=alt.Scale(domain=[min(lo_, 1) - pad, max(hi_, 1) + pad], zero=False)),
        y2="_바닥:Q",
        color=alt.Color("상대충진:Q", scale=alt.Scale(scheme="redblue", domainMid=1), legend=None),
        tooltip=["구간", "타수", "비율%", alt.Tooltip("상대충진:Q", format=".4f")])
    one = alt.Chart(pd.DataFrame({"y": [1.0]})).mark_rule(color="#868e96", strokeDash=[4, 3]).encode(y="y:Q")
    st.altair_chart((bars + one).properties(height=height or (200 if compact else 260)), use_container_width=True)

    st.caption(f"타 {len(view):,}개 · 상관 r = {r:+.3f} · 형상 대비 ×{FILL_REL_CAP:g} 밖 {n_bad:,}타 뺌 · "
               f"산출 로트 {sc.get('산출가능_로트', '?')}/{sc.get('로트_전체', '?')}"
               f" ({sc.get('산출가능_로트', 0) / max(sc.get('로트_전체', 1), 1) * 100:.0f}%)")
    if not compact:
        st.caption("**FIFO 추정값** — 혼련 배출 순서대로 쓴다고 보고 타별 혼련물 대기시간을 계산했습니다. "
                   f"수량이 맞지 않는 로트는 산출하지 않고, 재고 상한 {cap:g}h 초과 "
                   f"{sc.get(f'{cap:g}h초과_타', 0):,}타는 통계에서 제외했습니다. "
                   "상대충진(타) = 그 타 충진비율 / 같은 제품 · 형상 충진비율 중앙값(성형 1타 화면과 같은 값) — 1.0 보다 작으면 "
                   "그 형상의 보통보다 덜 채워진 것입니다. 일액형에서만 2시간 초과 시 충진 감소가 보이며, "
                   "**최종 물성 불량과의 관계는 확인되지 않았습니다**. "
                   "로트 간 충진 차이의 대부분은 대기시간이 아니라 혼련물 상태가 결정합니다.")


# 바인더온도 로트 열 표시 이름 — Dataset `바인더온도_평균` 은 이름과 달리 센서 (1) 값이다(2026-11-05).
BINDER_LABELS = {"바인더온도_평균": "바인더온도(1)", "바인더온도2_평균": "바인더온도(2)",
                 "바인더온도12_평균": "바인더온도(1·2평균)"}
# #4 혼련기 (1)·(2) 불일치 경고 — 2025-10 까지 중앙 40~87 vs 21~39℃, 2025-11 부터 같아진다.
BINDER_MIXER4_NOTE = ("⚠ **#4 혼련기 바인더온도 (1)·(2) 차이가 크다** — 2025-10 까지 (1) 중앙 40–87℃ · "
                      "(2) 21–39℃ 로 따로 움직이다가 2025-11 부터 같아진다. 센서 위치·측정 대상이 바뀐 "
                      "것으로 보이며 **이상 현상 확인이 필요하다**(공장 문의 중). 이 구간의 (1·2)평균은 "
                      "서로 다른 두 측정을 섞은 값일 수 있다.")


# ---------------------------------------------------------------- 제품검사 1시료 · 규격선 (2026-11-30 ③)
# 규격선을 켤 수 있는 표시 방식 — 점마다 적용 규격이 정해지는 단위만(월 평균 · 혼련 배치 · 성형 1타는 규격 항목이 아니다)
SPEC_LINE_GRAINS = {"점 · 로트", "점 · 벽돌 1매", "점 · 제품검사 1시료"}
SPEC_RED = "#d62728"


def _pi_view(include_unknown=False):
    """제품검사 시료 → 사이드바 공통 필터(제품 · 공장 · 기간 · Shape) 적용. (DataFrame, 안내문 목록).

    로트 Dataset 필터(f)를 쓰지 않는다 — 로트 미연결 시료까지 보려는 화면이라 시료 자신의 값으로 거른다.
    Recipe · 바인더 · 혼련기 · Lot 상태 · 품질 점수는 로트 속성이라 걸지 않는다(걸면 미연결 시료가 전부 빠진다).
    include_unknown = 공장 필터를 걸 때 공장 「미상」 시료도 남긴다(제품검사 조회 체크, 기본 꺼짐 — 사용자 결정 2026-12-01).
    미상 시료는 어느 공장인지 근거가 없다 — 파일 이름이 B7 이어도 B5 · B6 시료가 섞여 있다.
    """
    pi = _pi()
    if not pi:
        return pd.DataFrame(), []
    s = pi["samples"]
    notes = []
    if sel_products:
        s = s[s["제품"].isin(sel_products)]
    if hide_excluded and excluded and not set(sel_products) & set(excluded):
        s = s[~s["제품"].isin(excluded)]
    if sel_plants:
        unk = s["공장"] == "미상"
        n_unk = int(unk.sum())
        n_unk_dev = int((pd.to_numeric(s.loc[unk, "이탈항목수"], errors="coerce").fillna(0) > 0).sum())
        if include_unknown:
            s = s[s["공장"].isin(sel_plants) | unk]
            if n_unk:
                notes.append(f"공장 「미상」 시료 {n_unk:,}건을 함께 보입니다 — 성형설비 · 연결 로트가 없어 공장을 모르는 시료로, "
                             "다른 공장 시료가 섞여 있을 수 있습니다.")
        else:
            s = s[s["공장"].isin(sel_plants)]
            if n_unk:
                notes.append(f"공장 「미상」 시료 {n_unk:,}건(규격 이탈 {n_unk_dev:,}건)은 공장 필터에 걸리지 않아 빠졌습니다"
                             "(성형설비 · 연결 로트 둘 다 없음). 「공장 미상 시료 포함」을 켜거나 공장을 비우면 보입니다.")
    if date_range and isinstance(date_range, (list, tuple)) and len(date_range) == 2 and date_range[0]:
        lo, hi = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
        s = s[s["채취일"].isna() | ((s["채취일"] >= lo) & (s["채취일"] < hi))]
    if sel_shapes:
        s = s[s["표준shape"].isin(sel_shapes)]
    lot_only = [n for n, v in (("Recipe", sel_recipes), ("바인더 유형", sel_binders), ("혼련기", sel_mixers),
                                ("데이터 품질 점수", min_quality)) if v]
    if set(sel_states) != set(STATE_LABELS):
        lot_only.append("Lot 상태")
    if lot_only:
        notes.append(f"사이드바 {' · '.join(lot_only)} 필터는 로트 속성이라 제품검사 시료에는 걸지 않았습니다.")
    return s, notes


def _spec_short(field):
    """Dataset 지표 → 규격 열 이름 앞부분(core/lot_specs.short 와 같다). 규격 열이 없으면 None."""
    s = str(field).replace("_평균", "")
    return s if f"판정_{s}" in df.columns else None


def _attach_spec(src, grain, cols):
    """점 데이터(src)에 점마다 적용 규격(_하한::x · _상한::x)과 이탈 표시(_이탈::x)를 붙인다(제자리).

    - 점 · 로트: Dataset 규격 · 판정 열 그대로(판정 = 물성 3개 최악값 — 평균 점이 선 안이어도 빨갈 수 있다).
    - 점 · 제품검사 1시료: 산출물의 그 시료 규격 · 판정 그대로.
    - 점 · 벽돌 1매: 연결 로트의 Dataset 규격(로트 안 shape 끼리 규격이 다르면 비움). 이탈 = 그 벽돌 값이 규격 밖.
    """
    lot_spec = None
    for c, xs in cols.items():
        if grain == "점 · 제품검사 1시료":
            for x in xs:
                if f"{x}_판정" in src.columns:
                    src[f"_하한::{x}"], src[f"_상한::{x}"] = src[f"{x}_하한"], src[f"{x}_상한"]
                    src[f"_이탈::{x}"] = src[f"{x}_판정"] == "이탈"
                    src[f"_평균밖::{x}"] = src[f"_이탈::{x}"]
            continue
        sh = _spec_short(c)
        if not sh:
            continue
        lo_c, hi_c = f"규격_{sh}_하한", f"규격_{sh}_상한"
        if grain == "점 · 로트":
            for x in xs:
                src[f"_하한::{x}"] = pd.to_numeric(src[lo_c], errors="coerce")
                src[f"_상한::{x}"] = pd.to_numeric(src[hi_c], errors="coerce")
                src[f"_이탈::{x}"] = src[f"판정_{sh}"] == "이탈"
                # 점 = 로트 평균, 판정 = 물성 3개 최악값(MES 불량허용 0) — 평균이 규격 안인데 이탈인 로트는 속 빈 빨간 점
                v = pd.to_numeric(src[x], errors="coerce")
                lo, hi = src[f"_하한::{x}"], src[f"_상한::{x}"]
                src[f"_평균밖::{x}"] = src[f"_이탈::{x}"] & ((lo.notna() & (v < lo)) | (hi.notna() & (v > hi)))
                why = pd.Series("", index=src.index, dtype=object)
                wc = WORST_COLS.get(c)
                if wc and all(k in src.columns for k in wc):
                    mn = pd.to_numeric(src[wc[0]], errors="coerce")
                    mx = pd.to_numeric(src[wc[1]], errors="coerce")
                    b_lo = lo.notna() & (mn < lo)
                    b_hi = hi.notna() & (mx > hi) & ~b_lo
                    why[b_lo] = [f"시료 최소 {a:g} < 하한 {b:g}" for a, b in zip(mn[b_lo], lo[b_lo])]
                    why[b_hi] = [f"시료 최대 {a:g} > 상한 {b:g}" for a, b in zip(mx[b_hi], hi[b_hi])]
                src[f"_근거::{x}"] = why
        elif grain == "점 · 벽돌 1매":
            if lot_spec is None:
                lot_spec = {}
            if sh not in lot_spec:
                g = f[["로트번호", lo_c, hi_c]].copy()
                g[lo_c] = pd.to_numeric(g[lo_c], errors="coerce")
                g[hi_c] = pd.to_numeric(g[hi_c], errors="coerce")
                # 같은 로트의 shape 끼리 규격이 다르면 그 로트의 벽돌은 규격선 없이 둔다(어느 규격인지 정하지 않는다)
                agg = g.groupby("로트번호").agg(lambda v: v.dropna().iloc[0] if v.dropna().nunique() == 1 else float("nan"))
                lot_spec[sh] = agg
            agg = lot_spec[sh]
            for x in xs:
                lo = src["로트번호"].map(agg[lo_c])
                hi = src["로트번호"].map(agg[hi_c])
                v = pd.to_numeric(src[x], errors="coerce")
                src[f"_하한::{x}"], src[f"_상한::{x}"] = lo, hi
                src[f"_이탈::{x}"] = (lo.notna() & (v < lo)) | (hi.notna() & (v > hi))
                src[f"_평균밖::{x}"] = src[f"_이탈::{x}"]


def _spec_step_rows(pt, bound):
    """지표별 규격 값(bound = '_하한' · '_상한')의 시간 계단 — 값이 바뀌는 곳에서만 꺾이고, 규격이 없는 구간에서 끊는다."""
    out = []
    if bound not in pt.columns:
        return pd.DataFrame()
    for lab, g in pt.groupby("지표"):
        g = g[["_날짜", bound]].dropna(subset=["_날짜"]).sort_values("_날짜")
        if g.empty:
            continue
        vals = pd.to_numeric(g[bound], errors="coerce")
        run_id = (vals.ne(vals.shift()) & ~(vals.isna() & vals.shift().isna())).cumsum()
        seg = 0
        prev_nan = True
        runs = list(g.assign(_v=vals, _r=run_id).groupby("_r", sort=True))
        for i, (_, r) in enumerate(runs):
            v = r["_v"].iloc[0]
            if pd.isna(v):
                prev_nan = True
                continue
            if prev_nan:
                seg += 1
            prev_nan = False
            start = r["_날짜"].iloc[0]
            nxt = runs[i + 1][1] if i + 1 < len(runs) else None
            end = nxt["_날짜"].iloc[0] if nxt is not None and pd.notna(nxt["_v"].iloc[0]) else r["_날짜"].iloc[-1]
            out.append({"_날짜": start, "규격": v, "지표": lab, "_선": f"{lab}{bound}#{seg}", "경계": bound[1:]})
            out.append({"_날짜": end, "규격": v, "지표": lab, "_선": f"{lab}{bound}#{seg}", "경계": bound[1:]})
    return pd.DataFrame(out)


def _bin_points(pt, keys):
    """점 → 칸 집계. 가로 = 날짜를 BIN_NX 칸, 세로 = 지표마다 값 범위를 BIN_NY 칸(지표마다 단위가 달라 따로 나눈다).
    같은 (계열 · 지표 · 가로칸 · 세로칸) 의 점을 하나로 — 날짜 · 값 = 칸 안 중앙값, 점수 = 칸의 점 수. → (DataFrame, 칸 수)."""
    keys = list(dict.fromkeys(k for k in keys if k not in ("_날짜", "값")))   # 같은 열이 두 번 오지 않게(색 = 지표일 때)
    if "지표" not in keys:
        keys.append("지표")
    d = pt[["_날짜", "값"] + keys].dropna(subset=["_날짜", "값"]).copy()
    d["값"] = pd.to_numeric(d["값"], errors="coerce")
    d = d.dropna(subset=["값"])
    t = d["_날짜"].astype("int64")
    lo_t, hi_t = t.min(), t.max()
    d["_bx"] = ((t - lo_t) / max(hi_t - lo_t, 1) * (BIN_NX - 1)).round().astype(int)
    rng = d.groupby("지표")["값"].agg(["min", "max"])
    vmin, vmax = d["지표"].map(rng["min"]), d["지표"].map(rng["max"])
    d["_by"] = ((d["값"] - vmin) / (vmax - vmin).where(vmax > vmin, 1) * (BIN_NY - 1)).round().astype(int)
    g = (d.groupby(keys + ["_bx", "_by"], dropna=False)
         .agg(_날짜=("_날짜", "median"), 값=("값", "median"), 점수=("값", "size")).reset_index())
    return g.drop(columns=["_bx", "_by"]), len(g)


SPEC_BAD_FILLED = "규격 이탈"
SPEC_BAD_HOLLOW = "규격 이탈 — 평균은 규격 안(시료 이탈)"
SPEC_LINE_LABEL = "규격선(하한 · 상한)"


def _spec_layers(chart, pt, enc, lines_on=True):
    """규격 하한 · 상한(빨간 점선 계단) + 이탈 점(빨강)을 겹친다. → (차트, 안내문).

    - 지표가 2개 이상이면 아무것도 그리지 않는다 — 어느 지표의 선 · 점인지 구분되지 않는다(2026-12-14 사용자 결정).
    - lines_on=False = 제품 여러 개를 제품별로 나눠 그린 그래프 — 제품마다 규격이 달라 선은 긋지 않고 이탈 점만 칠한다.
    - 채운 빨간 점 = 점 값이 규격 밖 / 속 빈 빨간 점 = 점(로트 평균)은 규격 안이지만 시료 중 하나가 이탈(최악값 판정).
    - 그래프에 찍힌 값 범위 밖의 규격선은 긋지 않는다 — 축이 늘어나 점이 눌린다. 안내문에 값만 적는다.
    """
    if pt.empty or pt["지표"].nunique() > 1:
        return chart, "**규격 표시 없음** — 지표가 여러 개라 어느 지표의 규격인지 구분되지 않습니다. 지표를 1개만 고르면 규격선 · 이탈 점이 나옵니다."
    lines = pd.concat([_spec_step_rows(pt, "_하한"), _spec_step_rows(pt, "_상한")], ignore_index=True)
    has_spec = not lines.empty
    bad = pt[pt["_이탈"].fillna(False).astype(bool)].copy() if "_이탈" in pt.columns else pt.iloc[0:0].copy()
    if not has_spec and bad.empty:
        return chart, "**규격선** — 선택한 지표에 이 재질의 규격이 없습니다(규격 항목 아님 · 규격 미확정)."
    off, off_rows = [], []
    if lines_on and has_spec:
        v = pd.to_numeric(pt["값"], errors="coerce")
        vmin, vmax = v.min(), v.max()
        pad = (vmax - vmin) * 0.05 if vmax > vmin else abs(vmax) * 0.05
        inside = lines["규격"].between(vmin - pad, vmax + pad)
        # 정규화를 켜면 선 값도 0~1 눈금이다 — 안내에는 원래 규격 값을 적는다(_하한원 · _상한원)
        for (b, val), _ in lines[~inside].groupby(["경계", "규격"]):
            raw = val
            col, rcol = f"_{b}", f"_{b}원"
            if rcol in pt.columns:
                m = pd.to_numeric(pt[col], errors="coerce").sub(val).abs() < 1e-9
                if m.any():
                    raw = pd.to_numeric(pt.loc[m, rcol], errors="coerce").iloc[0]
            off.append(f"{b} {raw:.4g}")
        x0 = pd.to_datetime(pt["_날짜"]).min()
        for b, rows in lines[~inside].groupby("경계"):
            vals = [o.split(" ", 1)[1] for o in off if o.startswith(b + " ")]
            up = b == "상한"
            off_rows.append({"_날짜": x0, "y": vmax if up else vmin, "기준": "top" if up else "bottom",
                             "글": f"{'▲' if up else '▼'} {b} {' · '.join(vals)} — 그래프 범위 {'위' if up else '아래'}"})
        lines = lines[inside]
    else:
        lines = lines.iloc[0:0]
    if not lines.empty:
        lines["_규격선"] = SPEC_LINE_LABEL   # 이탈 점(_범례)과 열 이름을 나눈다 — 같으면 Vega 가 범례를 합쳐 선 기호가 사라진다
        chart = chart + alt.Chart(lines).mark_line(color=SPEC_RED, strokeWidth=1.4).encode(
            x="_날짜:T", y="규격:Q", detail="_선:N",
            strokeDash=alt.StrokeDash("_규격선:N", title=None, scale=alt.Scale(domain=[SPEC_LINE_LABEL], range=[[5, 3]]),
                                      legend=alt.Legend(symbolType="stroke", symbolStrokeColor=SPEC_RED, symbolStrokeWidth=2,
                                                         symbolOpacity=1, labelLimit=0)),
            tooltip=["지표", "경계", alt.Tooltip("규격:Q", format=".4g"),
                     alt.Tooltip("_날짜:T", title="날짜", format="%Y-%m-%d")])
    n_fill = n_hollow = 0
    if not bad.empty:
        out_m = bad["_평균밖"].fillna(True).astype(bool) if "_평균밖" in bad.columns else pd.Series(True, index=bad.index)
        bad["_범례"] = [SPEC_BAD_FILLED if o else SPEC_BAD_HOLLOW for o in out_m]
        n_fill, n_hollow = int(out_m.sum()), int((~out_m).sum())
        dom = [SPEC_BAD_FILLED] + ([SPEC_BAD_HOLLOW] if n_hollow else [])
        # 채움 · 테두리를 같은 열 · 같은 범례로 묶는다 — 범례 기호도 채운 점 · 속 빈 점으로 갈린다
        leg = _count_legend({SPEC_BAD_FILLED: n_fill, SPEC_BAD_HOLLOW: n_hollow},
                            symbolType="circle", symbolSize=70, symbolOpacity=1, symbolStrokeWidth=1.6)
        fill = alt.Fill("_범례:N", title=None, scale=alt.Scale(domain=dom, range=[SPEC_RED, "#ffffff"][:len(dom)]),
                        legend=leg)
        stroke = alt.Stroke("_범례:N", title=None, scale=alt.Scale(domain=dom, range=["#ffffff", SPEC_RED][:len(dom)]),
                            legend=leg)
        tip = list(enc["tooltip"]) + ([alt.Tooltip("_근거:N", title="이탈 근거")] if "_근거" in bad.columns else [])
        if n_fill:
            # 흰 테두리 — 계열 색(주황 등)과 겹쳐도 이탈 점이 갈린다
            chart = chart + alt.Chart(bad[out_m]).mark_point(filled=True, strokeWidth=0.8,
                                                             size=46, opacity=0.95).encode(
                x=enc["x"], y=enc["y"], fill=fill, stroke=stroke, tooltip=tip)
        if n_hollow:
            chart = chart + alt.Chart(bad[~out_m]).mark_point(filled=True, strokeWidth=1.6,
                                                              size=46, opacity=0.95).encode(
                x=enc["x"], y=enc["y"], fill=fill, stroke=stroke, tooltip=tip)
    # 범위 밖 규격 — 그래프 안에 빨간 글자로(상한 = 왼쪽 위 · 하한 = 왼쪽 아래, 2026-12-14 사용자 지시)
    for r in off_rows:
        chart = chart + alt.Chart(pd.DataFrame([r])).mark_text(
            color=SPEC_RED, fontWeight="bold", fontSize=12, align="left", baseline=r["기준"], dx=6,
            dy=4 if r["기준"] == "top" else -4).encode(x="_날짜:T", y="y:Q", text="글:N")
    bad_txt = (f"**빨간 점 = 규격 이탈 {n_fill + n_hollow:,}개**"
               + (f"(채운 점 {n_fill:,} = 값이 규격 밖 · **속 빈 점 {n_hollow:,} = 로트 평균은 규격 안이지만 시료 중 하나가 이탈** — "
                  "물성은 시료 최악값으로 판정합니다(MES 불량허용 0) · 툴팁에 이탈 근거)" if n_hollow else ""))
    if not lines_on:
        return chart, (bad_txt + " — 점마다 그 제품에 적용된 규격으로 판정했습니다. "
                       "제품마다 규격이 달라 규격선은 긋지 않습니다(제품을 1개만 고르면 규격선이 나옵니다).")
    changes = []
    if not lines.empty:
        for (lab, b), g in lines.groupby(["지표", "경계"]):
            k = g["규격"].nunique()
            if k > 1:
                changes.append(f"{lab} {b} {k}단계")
    no_spec = 0
    if {"_하한", "_상한"} <= set(pt.columns) and has_spec:
        no_spec = int((pt["_하한"].isna() & pt["_상한"].isna()).sum())
    note = ("**규격선** = 점마다 실제 적용된 규격(빨간 점선, 하한 · 상한) · " + bad_txt + " · "
            + ("기간 중 규격 변경: " + ", ".join(changes) if changes else "기간 중 규격 변경 없음")
            + (f" · 그래프 값 범위 밖이라 긋지 않은 규격: {', '.join(off)}" if off else "")
            + (f" · 규격 없는 점 {no_spec:,}개(선 없음)" if no_spec else ""))
    return chart, note


# 품질 Trend 지표 표시 이름 — G1 · G2 · G3 · G4 기호 대신 공정 이름 · 「검사행수」 → 「검사건수」(2026-12-14 사용자 결정).
# 화면 이름만 바꾼다 — Dataset 열 이름 · 파이프라인 · 검증 · 모델은 그대로(G1 = 혼련 · G2 = 성형 모니터링 · G3 = 성형검사 · G4 = 제품검사).
# 검사행수 = 그 로트에 연결된 검사 기록 줄 수(차수마다 한 줄) = 검사 건수. G1 원본행수 = 혼련 배치 수(1c 배치 머리행) ·
# G2 행수 = 성형 1타 수.
TREND_RENAME = {
    "연결그룹수": "연결공정수",
    "G1혼련설비수": "혼련_설비수", "G1원본행수": "혼련_배치수",
    "G2전체행수": "성형_전체타수", "G2통계사용행수": "성형_통계사용타수",
    "전체0행수": "성형_비가동0타수", "조정품행수": "성형_조정품타수",
    "G3검사행수": "성형검사_건수", "G3합격건수": "성형검사_합격건수", "G3불합격건수": "성형검사_불합격건수",
    "G3불합격비율": "성형검사_불합격비율",
    "G4검사행수": "제품검사_건수", "G4합격건수": "제품검사_합격건수", "G4불합격건수": "제품검사_불합격건수",
    "G4불합격비율": "제품검사_불합격비율", "G4재검사건수": "제품검사_재검사건수",
    "제품화학_유효행수": "제품검사_화학건수",
    "혼련입도_검사행수": "혼련입도_검사건수",
    "혼련물온도_계측실패행수": "혼련물온도_계측실패배치수",
}


def _trend_label(c):
    if c in TREND_RENAME:
        return TREND_RENAME[c].replace("혼련입도_", "입도 ")
    if c in BINDER_LABELS:
        return BINDER_LABELS[c]
    if c in PI_ONLY:
        return f"{PI_ONLY[c]}(제품검사)"
    return (str(c).replace("_평균초", "(초)").replace("_평균", "").replace("_종합", "")
            .replace("혼련입도_", "입도 ").replace("_가중", "(원료)"))


def _quality_trend():
    """품질 Trend — 두 라인 차트. 각 차트에 다중선택(전체 수치 지표 풀) + 분리 기준 + 정규화(0~1) 토글.

    기본: 그래프1 = 소지비중·부피비중·기공률 / 그래프2 = 압축강도·열간곡강도.
    규격·품질 파생치·공정 변수를 어느 그래프에든 추가/제거 가능. 정규화를 켜면
    스케일이 다른 지표들의 월별 경향을 한 그래프에서 직접 비교한다.

    분리 기준: 기본 '평균(합산)' 은 선택 지표를 월 평균 하나로 그린다. 배합·제품 등을
    고르면 그 값별로 선을 나눠, 여러 배합이 한 평균에 섞여 추세처럼 보이는 것을 막는다.
    """
    st.markdown("#### 품질 Trend &nbsp; <small>(생산월 평균 · 사이드바 필터 적용)</small>",
                unsafe_allow_html=True)

    # 옵션 풀: 규격 12개 → 대표 품질/공정 변수 → 나머지 모든 수치 컬럼(값 ≥ 3)
    pool, seen = [], set()
    for c in SPEC_FIELDS_ALL + QUALITY_VARS + list(meta.get("numeric_cols", [])):
        if c in f.columns and c not in seen and f[c].notna().sum() >= 3:
            pool.append(c)
            seen.add(c)
    # 상대 충진(형상 대비)은 로트 Dataset 로드 때 만든다(data_access). 혹시 열이 없을 때만 풀에 따로 넣는다
    # — 그때는 성형 1타에서만 그려지고 다른 표시 방식에서 '단위에 없음' 안내가 뜬다
    if "상대충진" not in seen:
        pool.append("상대충진")
        seen.add("상대충진")
    # F.C · Ig-loss 는 Dataset 에 없고 제품검사 1시료 단위에만 있다 — 다른 단위에서는 '단위에 없음' 안내
    for c in PI_ONLY:
        if c not in seen:
            pool.append(c)
            seen.add(c)
    # 표시 라벨 (충돌 시 원본 컬럼명 유지)
    lbl_map, used = {}, {}
    for c in pool:
        lab = _trend_label(c)
        if lab in used:
            lbl_map[c] = c
            lbl_map[used[lab]] = used[lab]
        else:
            lbl_map[c] = lab
            used[lab] = c

    def _points(out, use, by, norm, grain, key, hide_bad=True, trend=False, window=TREND_DEFAULT_WINDOW,
                spec_on=False, sub_sel=None, draw_all=False, spec_lines=True):
        """평균 없이 값을 점으로 모두 찍는다. 가로축 = 실제 날짜.

        로트 = 필터된 Dataset 그대로. 혼련 배치·벽돌 1매 = 필터에 걸린 로트의 행만 남긴다
        (로트번호로 잇는다). 분리 기준은 로트 속성이라 로트번호로 붙인다 — 단 혼련 배치의
        혼련기는 원본에 직접 적혀 있어 그 값을 쓴다(여러 혼련기에 걸친 로트도 배치별로 정확).
        """
        lots = set(f["로트번호"].astype(str))
        step_use = []
        pi_notes = []
        if grain == "점 · 로트":
            src = f.copy()
            src["_날짜"] = src["_생산시각"]
            cols = {c: [c] for c in use if c in src.columns}
            label_of = {c: lbl_map.get(c, c) for c in use}
        elif grain == "점 · 제품검사 1시료":
            # 로트 연결 여부와 관계없이 모든 시료 — 로트 필터 대신 시료 자신의 제품 · 공장 · 채취일로 거른다
            src, pi_notes = _pi_view()
            if src.empty:
                out.info("제품검사 1시료 산출물이 없거나 필터에 걸린 시료가 없습니다.")
                return
            src = src.copy()
            src["_날짜"] = src["채취일"]
            src["엑셀행"] = src["원본행"]
            src["_미연결"] = src["로트연결"] == "미연결"
            gm = GRAIN_MAP[grain]
            cols = {c: [x for x in gm[c] if x in src.columns] for c in use if c in gm}
            cols = {c: v for c, v in cols.items() if v}
            label_of = {x: lbl_map.get(c, c) for c, v in cols.items() for x in v}
            if by and by not in src.columns and by in f.columns:
                # 시료에 없는 분리 기준(배합 · 혼련기 …)은 연결 로트의 값 — 미연결 시료는 분리 값이 없어 빠진다
                lot_attr = f.drop_duplicates("로트번호").set_index("로트번호")[by]
                src[by] = src["로트번호"].map(lot_attr)
        else:
            if grain == "점 · 성형 1타":
                # 고른 로트만 꺼낸다(C1 조회용 DB — 없으면 JSON 전체에서 거름). 산출물 유무는 DB · JSON 둘 다 본다
                src = _shot_points_for(lots).copy()
                if src.empty and shot_db_path() is None and _shot_points().empty:
                    out.info(f"{grain} 산출물이 없습니다(현재 run).")
                    return
            else:
                raw = _batch_points() if grain == "점 · 혼련 배치" else _sample_points()
                if raw.empty:
                    out.info(f"{grain} 산출물이 없습니다(현재 run).")
                    return
                src = raw[raw["로트번호"].isin(lots)].copy()
            # 혼련 배치는 혼련기가 원본에 직접 있다. 사이드바 혼련기 필터는 로트가 아니라
            # 배치 자신의 혼련기로 건다 — 로트로만 걸면 #3+#4 공유 로트의 #4 배치가 섞인다.
            if grain == "점 · 혼련 배치" and sel_mixers:
                single = [m for m in sel_mixers if m.startswith("#")]
                if single:
                    src = src[src["혼련기"].isin(single)]
            gm = GRAIN_MAP[grain]
            cols = {c: [x for x in gm[c] if x in src.columns] for c in use if c in gm}
            cols = {c: v for c, v in cols.items() if v}
            if grain == "점 · 성형 1타":
                step_use = [c for c in use if c in SHOT_STEP_MAP and c not in cols]
            if grain == "점 · 혼련 배치":
                # 세부 선택 칸은 설정 줄에 있다(_trend_settings — 「그래프 그리기」를 눌러야 반영, 2026-12-01)
                for c, (title, dflt, hlp) in BATCH_SUB_PICK.items():
                    if c in cols and len(cols[c]) > 1:
                        chosen = [x for x in (sub_sel or {}).get(c, dflt) if x in cols[c]]
                        if chosen:
                            cols[c] = chosen
                        else:
                            cols.pop(c)
            label_of = {}
            for c, v in cols.items():
                for x in v:
                    label_of[x] = x
            if by and by in f.columns and not (by == "혼련기" and grain == "점 · 혼련 배치"):
                lot_attr = f.drop_duplicates("로트번호").set_index("로트번호")[by]
                src[by] = src["로트번호"].map(lot_attr)
        missing = [lbl_map.get(c, c) for c in use if c not in cols and c not in step_use]
        if missing:
            out.caption(f"⚠ {grain.replace('점 · ', '')} 단위에 없는 지표는 뺐습니다: {', '.join(missing)}")
        if not cols and not step_use:
            out.info(f"선택한 지표가 {grain.replace('점 · ', '')} 단위에 없습니다. "
                    "혼련 배치 = 혼련 변수(바인더온도·혼련물온도·모터전류 등), "
                    "벽돌 1매 = 성형·물성(소지비중·부피비중·기공률·압축강도 등), "
                    "성형 1타 = 충진비율·충진깊이·성형치수·고압측정(혼련 변수는 계단선으로 겹침).")
            return
        if spec_on:
            _attach_spec(src, grain, cols)
        recs = []
        wx_days = 0
        hidden = {}  # 지표 → 숨긴 계측실패·상한 초과 점 수
        for c, xs in cols.items():
            for x in xs:
                lab = label_of.get(x, lbl_map.get(x, x))
                byc = [by] if by and by in src.columns else []
                if x in DAILY_WEATHER_COLS:
                    # 같은 작업일의 배치는 모두 같은 기온 — 하루 1점(분리 기준 값별로 1점)만 찍는다
                    part = (src[["작업일", x] + byc].dropna(subset=[x, "작업일"])
                            .drop_duplicates(["작업일"] + byc)
                            .rename(columns={"작업일": "_날짜", x: "값"}))
                    part["로트번호"] = "(작업일 기온)"
                    wx_days = max(wx_days, part["_날짜"].nunique())
                else:
                    flag = f"_무효_{x}"
                    extra = {k: k for k in ("원본파일", "엑셀행", flag, "_미연결", "의뢰번호") if k in src.columns}
                    extra.update({f"{k}::{x}": k for k in ("_하한", "_상한", "_이탈", "_평균밖", "_근거")
                                  if f"{k}::{x}" in src.columns})
                    part = src[["_날짜", "로트번호", x] + byc + list(extra)].dropna(subset=[x, "_날짜"])
                    part = part.rename(columns={x: "값", **extra})
                    none = pd.Series(False, index=part.index)
                    bad_inv = part[flag].astype(bool) if flag in part.columns else none
                    bad_cap = ((part["값"] > TEMP_DISPLAY_CAP) & ~bad_inv) if x in TEMP_CAP_COLS else none
                    if hide_bad and (bad_inv.any() or bad_cap.any()):
                        def _n(mask):
                            # 원본 행 기준으로 센다(공유 배치를 로트별로 펼친 중복 제외)
                            sub = part.loc[mask]
                            return (len(sub.drop_duplicates(["원본파일", "엑셀행"])) if "엑셀행" in sub.columns
                                    else len(sub))
                        hidden[x] = (_n(bad_inv), _n(bad_cap))
                        part = part.loc[~(bad_inv | bad_cap)]
                    if flag in part.columns:
                        part = part.drop(columns=[flag])
                    if grain == "점 · 혼련 배치":
                        # 여러 로트가 함께 쓴 배치는 로트별로 펼쳐 두었다 — 같은 측정값이 겹쳐
                        # 찍히지 않게 원본 행 하나 = 점 하나로 되돌린다.
                        part = part.drop_duplicates(["원본파일", "엑셀행"])
                part["지표"] = lab
                recs.append(part)
        steps, step_hidden = pd.DataFrame(), {}
        if step_use:
            st_cols = []
            for c in step_use:
                st_cols += SHOT_STEP_MAP.get(c, [])
            tmin = pd.concat([r["_날짜"] for r in recs]).min() if recs else f["_생산시각"].min()
            tmax = pd.concat([r["_날짜"] for r in recs]).max() if recs else f["_생산시각"].max()
            steps, step_hidden = _step_lines(_batch_points(), lots, st_cols, tmin, tmax, hide_bad, sel_mixers)
        if not recs and steps.empty:
            out.info("표시할 값이 없습니다.")
            return
        pt = pd.concat(recs, ignore_index=True) if recs else pd.DataFrame(columns=["_날짜", "로트번호", "값", "지표"])
        if by and by in pt.columns:
            pt = pt.dropna(subset=[by])
            pt[by] = pt[by].astype(str)
        # 극단값은 그래프에서만 뺀다(「이상치 숨기기」와 같이 켜고 끈다, 2026-12-01 사용자 결정) — 정규화 · 추세선 · 칸 집계도 뺀 점으로
        fenced = None
        if hide_bad and not pt.empty:
            fm = _fence_keep_spec(_trend_fence(pt), pt)
            if fm.any():
                fenced = pt.loc[fm].copy()
                pt = pt.loc[~fm].reset_index(drop=True)
        n_pts = len(pt) + len(steps)
        binned = False
        if n_pts > POINT_BIN_FROM:
            # 「모든 점 그리기」 칸은 설정 줄에 있다(_trend_settings)
            binned = not (draw_all and n_pts <= POINT_ALL_MAX)
            if draw_all and n_pts > POINT_ALL_MAX:
                out.caption(f"⚠ 점이 {n_pts:,}개로 {POINT_ALL_MAX:,}개를 넘어 칸 집계로 그렸습니다. 모든 점을 보려면 사이드바에서 기간 · 혼련기를 좁혀 주세요.")
        if norm:
            for k in ("_하한", "_상한"):
                if k in pt.columns:
                    pt[f"{k}원"] = pd.to_numeric(pt[k], errors="coerce")
            # 원본이 정수뿐인 지표(혼련물온도·총혼련시간 등)는 '값' 이 int64 라 0~1 소수를 제자리에 못 쓴다 — 실수로 바꾼다
            pt["값"] = pd.to_numeric(pt["값"], errors="coerce").astype(float)
            if not steps.empty:
                steps["값"] = pd.to_numeric(steps["값"], errors="coerce").astype(float)
            for lab in pt["지표"].unique():
                mk = pt["지표"] == lab
                lo, hi = pt.loc[mk, "값"].min(), pt.loc[mk, "값"].max()
                if hi > lo:
                    pt.loc[mk, "값"] = (pt.loc[mk, "값"] - lo) / (hi - lo)
                    # 규격선도 같은 눈금으로 옮긴다 — 점과 같은 축에서 이탈 여부가 그대로 보이게
                    for k in ("_하한", "_상한"):
                        if k in pt.columns:
                            pt.loc[mk, k] = (pd.to_numeric(pt.loc[mk, k], errors="coerce") - lo) / (hi - lo)
            for lab in (steps["지표"].unique() if not steps.empty else []):
                mk = steps["지표"] == lab
                lo, hi = steps.loc[mk, "값"].min(), steps.loc[mk, "값"].max()
                if hi > lo:
                    steps.loc[mk, "값"] = (steps.loc[mk, "값"] - lo) / (hi - lo)
        tip = [alt.Tooltip("_날짜:T", title="날짜", format="%Y-%m-%d %H:%M"), "로트번호", "지표",
               alt.Tooltip("값:Q", format=".4g")]
        if by and by in pt.columns:
            tip.append(alt.Tooltip(f"{by}:N", title=by))
        # 의뢰번호 · 원본파일 · 엑셀행은 툴팁에서 뺀다(사용자 결정 2026-12-01) — 점마다 긴 글자를 보내면
        # 브라우저 그리기가 느려진다(30만 점 12.4 → 9.4초 실측). 숨긴 점 세기 · 배치 중복 제거는 위에서 이미 끝났다.
        pt = pt.drop(columns=[k for k in ("의뢰번호", "원본파일", "엑셀행") if k in pt.columns])
        color_field = by if by and by in pt.columns else "지표"
        # 범례 (n) = 그 계열에서 그린 점 수(이상치 · 극단값으로 뺀 점 제외 · 칸 집계여도 원래 점 수)
        n_color = pt[color_field].astype(str).value_counts().to_dict()
        enc = {
            "x": alt.X("_날짜:T", title=None, axis=_month_axis(pt["_날짜"])),
            "y": alt.Y("값:Q", title="정규화 (0~1)" if norm else None, scale=alt.Scale(zero=False)),
            "color": alt.Color(f"{color_field}:N", title=None, legend=_count_legend(n_color),
                               **({"scale": sc} if (sc := _series_scale(pt[color_field])) else {})),
            "tooltip": tip,
        }
        if color_field != "지표" and pt["지표"].nunique() > 1:
            enc["shape"] = alt.Shape("지표:N", title=None, legend=_count_legend(pt["지표"].value_counts().to_dict()))
        # 점이 겹치는 그래프라 너무 투명하면 색이 섞여 흐려진다 — 불투명도 0.45 → 0.7.
        # 추세선을 켜면 점을 흐리게(0.25) 해 선이 앞에 보이게 한다.
        # 로트 미연결 시료(제품검사 1시료)는 속 빈 점 — 같은 색 · 같은 모양에 속만 비운다.
        op = 0.25 if trend else 0.7
        bin_note = None
        if binned:
            gp, n_cells = _bin_points(pt, [c for c in (color_field, "지표") if c in pt.columns])
            benc = dict(enc)
            benc["tooltip"] = [alt.Tooltip("_날짜:T", title="날짜(칸 가운데)", format="%Y-%m-%d"), "지표"] + (
                [alt.Tooltip(f"{color_field}:N", title=color_field)] if color_field != "지표" else []) + [
                alt.Tooltip("값:Q", title="값(칸 중앙값)", format=".4g"), alt.Tooltip("점수:Q", title="칸의 점 수")]
            benc["opacity"] = alt.Opacity("점수:Q", scale=alt.Scale(type="log", range=[0.2 if trend else 0.3, 0.9 if not trend else 0.5]),
                                          legend=alt.Legend(title="칸의 점 수"))
            chart = alt.Chart(gp).mark_point(filled=True, size=22).encode(**benc)
            bin_note = (f"**칸 집계로 그렸습니다** — 점 {n_pts:,}개를 가로 {BIN_NX:,} × 세로 {BIN_NY} 칸으로 나눠 같은 칸의 점을 하나로 모았습니다"
                        f"(칸 {n_cells:,}개 · 진할수록 그 칸에 점이 많음). 전체 모양은 같고, 점 하나하나의 로트번호는 툴팁에 없습니다. "
                        "추세선 · 규격선 · 규격 이탈 점은 원본 점으로 그렸습니다. 기간을 좁혀 점이 "
                        f"{POINT_BIN_FROM:,}개 이하가 되면 모든 점으로 그립니다.")
        elif "_미연결" in pt.columns:
            pt["_미연결"] = pt["_미연결"].fillna(False).astype(bool)
            un = pt["_미연결"]
            chart = alt.Chart(pt[~un]).mark_point(filled=True, opacity=op, size=22).encode(**enc)
            if un.any():
                chart = chart + alt.Chart(pt[un]).mark_point(filled=False, opacity=0.9, size=30,
                                                             strokeWidth=1.2).encode(**enc)
        else:
            chart = alt.Chart(pt).mark_point(filled=True, opacity=op, size=22).encode(**enc)
        spec_note = None
        if spec_on:
            chart, spec_note = _spec_layers(chart, pt, enc, lines_on=spec_lines)
        if not steps.empty:
            # 혼련 지표 계단선 — 혼련기 색 고정(MIXER_COLORS), 지표는 선 모양으로 구분
            steps["_선"] = steps["혼련기"].astype(str) + " · " + steps["지표"] + " #" + steps["_구간"].astype(str)
            steps["계열"] = "혼련 " + steps["혼련기"].astype(str)
            mix_vals = sorted(steps["혼련기"].astype(str).unique())
            sc_m = alt.Scale(domain=["혼련 " + m for m in mix_vals],
                             range=[MIXER_COLORS.get(m, "#888888") for m in mix_vals])
            # 범례 (n) = 그 혼련기의 배치 수(배치 배출 시각 기준 — 계단선의 끝점 중복은 세지 않는다)
            n_mix = (steps.drop_duplicates(["혼련기", "_날짜"]).groupby("계열").size().to_dict())
            senc = {"x": alt.X("_날짜:T"), "y": alt.Y("값:Q"),
                    "color": alt.Color("계열:N", title=None, scale=sc_m, legend=_count_legend(n_mix)), "detail": alt.Detail("_선:N"),
                    "tooltip": [alt.Tooltip("_날짜:T", title="배치 배출", format="%Y-%m-%d %H:%M"),
                                alt.Tooltip("혼련기:N"), alt.Tooltip("지표:N"), "로트번호",
                                alt.Tooltip("값:Q", format=".4g")]}
            if steps["지표"].nunique() > 1:
                senc["strokeDash"] = alt.StrokeDash("지표:N", title=None)
            sline = alt.Chart(steps).mark_line(strokeWidth=1.6, opacity=0.9, interpolate="linear").encode(**senc)
            chart = (sline if pt.empty else alt.layer(chart, sline).resolve_scale(color="independent"))
        trend_note = None
        if trend:
            series_cols = [color_field] + (["지표"] if color_field != "지표" else [])
            tl = _rolling_median(pt, series_cols, window)
            if tl.empty:
                trend_note = (f"추세선 없음 — {window}일 창 안에 점이 {TREND_MIN_PTS}개 이상인 구간이 없습니다. "
                              "창을 넓히거나 사이드바 필터를 넓혀 보세요.")
            else:
                tl["_선"] = tl[series_cols].astype(str).agg(" · ".join, axis=1) + " #" + tl["_구간"].astype(str)
                lenc = {
                    "x": alt.X("_날짜:T"), "y": alt.Y("추세:Q"),
                    "color": enc["color"], "detail": alt.Detail("_선:N"),
                    "tooltip": [alt.Tooltip("_날짜:T", title="날짜", format="%Y-%m-%d"),
                                alt.Tooltip(f"{color_field}:N", title=color_field if color_field != "지표" else "지표"),
                                alt.Tooltip("추세:Q", title=f"{window}일 이동 중앙값", format=".4g")],
                }
                if "지표" in series_cols and color_field != "지표" and pt["지표"].nunique() > 1:
                    lenc["strokeDash"] = alt.StrokeDash("지표:N", title=None)
                    lenc["tooltip"].insert(2, "지표")
                chart = chart + alt.Chart(tl).mark_line(strokeWidth=2.5).encode(**lenc)
                # 끊긴 비율을 알려 준다 — 선이 이어진 점의 비율
                # 선이 걸친 비율 = 선이 이어진 평가점 / 중앙값을 구한 점(계열마다 최대 TREND_EVAL_MAX 개를 고르게 뽑는다)
                n_eval = int(tl.groupby(series_cols)["_평가점"].first().sum()) if "_평가점" in tl.columns else len(tl)
                cover = len(tl) / max(n_eval, 1)
                trend_note = (f"**추세선** = {window}일 이동 중앙값(각 점 기준 앞뒤 {window // 2}일) · "
                              f"창 안 점 {TREND_MIN_PTS}개 미만이거나 점 사이가 {window // 2}일 넘게 빈 곳은 "
                              f"선을 끊었습니다 · 선이 걸친 점 {cover * 100:.0f}%")
        chart = _ref_line_layers(chart, pt, steps, key)
        chart = chart.properties(height=TREND_POINT_H)
        if len(pt) > POINT_CANVAS_MIN:
            # 점이 많으면 SVG 대신 canvas 로 그린다 — SVG 는 점 하나가 화면 요소 하나라 3만 점이면
            # 브라우저가 3만 개 요소를 관리해 마우스 반응이 끊긴다(2026-11-09 실측).
            chart = chart.properties(usermeta={"embedOptions": {"renderer": "canvas"}})
        out.altair_chart(chart, use_container_width=True)
        if fenced is not None:
            fenced = fenced.sort_values(["지표", "_날짜"])
            fenced["날짜"] = pd.to_datetime(fenced["_날짜"]).dt.strftime("%Y-%m-%d %H:%M")
            if "의뢰번호" not in fenced.columns and "로트번호" in fenced.columns:
                pass
            _show_fenced(out, fenced, ["지표", "로트번호", "날짜", "값"] + ([by] if by and by in fenced.columns else []))
        out.caption(REF_LINE_NOTE)
        if bin_note:
            out.caption(bin_note)
        if trend_note:
            out.caption(trend_note)
        if spec_note:
            out.caption(spec_note)
        if grain == "점 · 제품검사 1시료":
            n_un = int(pt["_미연결"].sum()) if "_미연결" in pt.columns else 0
            out.caption(f"점 {len(pt):,}개 · 제품검사 시료 1건(의뢰번호+자재코드+검사차수) = 점 하나 · 가로축 = **채취일** · "
                       f"**속 빈 점 = 로트 미연결 시료 {n_un:,}개**(로트 통계에는 빠지는 시료) · 기간 필터도 채취일로 겁니다.")
            for nt in pi_notes:
                out.caption(nt)
        else:
            out.caption(f"점 {len(pt):,}개 · 평균 없이 값 그대로 · "
                       + ("원본 행 하나 = 점 하나(여러 로트가 함께 쓴 배치도 한 번)" if grain == "점 · 혼련 배치"
                          else "성형 원본 1행 = 점 하나(비가동 0행·조정품 제외)" if grain == "점 · 성형 1타"
                          else "필터에 걸린 로트의 값만 표시"))
        if not steps.empty:
            out.caption(f"**혼련 지표 = 계단선**(혼련기별) — 배치 배출 시점의 값을 같은 혼련기의 다음 배치 배출까지 이어 그렸습니다. "
                       f"배치 사이가 {STEP_GAP_H:g}시간을 넘으면 끊었습니다. **시간 근사**라 그 시각 성형 타가 그 배치를 썼다는 뜻이 "
                       "아닙니다(배출→성형 중앙 약 1시간 시차, 1:1 짝짓기 아님). 단위가 다르면 정규화를 켜세요."
                       + (" · 이상치 숨김: " + " · ".join(f"{k} {v:,}배치" for k, v in step_hidden.items()) if step_hidden else ""))
        if hidden:
            segs = []
            for k, (n_inv, n_cap) in hidden.items():
                part_txt = []
                if n_inv:
                    part_txt.append((f"이상치({BATCH_INVALID_NOTE.get(k, '')}) " if "충진" in k
                                     else f"계측실패({BATCH_INVALID_NOTE.get(k, '')}) ") + f"{n_inv:,}점")
                if n_cap:
                    part_txt.append(f"{TEMP_DISPLAY_CAP:g}℃ 초과 {n_cap:,}점")
                segs.append(f"{label_of.get(k, lbl_map.get(k, k))} " + " · ".join(part_txt))
            fill_only = all("충진" in k for k in hidden)
            out.caption("**이상치 숨김** — " + " / ".join(segs)
                       + (" — 충진비율 이상치는 같은 제품·형상 중앙값 대비 ×1.3 초과·×0.77 미만이며 **그래프에서만** 숨깁니다"
                          "(로트 평균·Dataset 에는 그대로). '이상치 숨기기' 를 끄면 보입니다." if fill_only else
                          f" — 계측실패는 평균에서도 빠지고, {TEMP_DISPLAY_CAP:g}℃ 초과·충진비율 형상 대비 이상치는 **그래프에서만** 숨깁니다"
                          "(평균·Dataset·모델에는 그대로). '이상치 숨기기' 를 끄면 보입니다."))
        elif not hide_bad:
            out.caption("이상치 표시 중 — 계측실패·상한 초과 값도 그대로 찍었습니다 "
                       "(혼련물온도 0℃ 이하 · 바인더온도(1) 150℃ 초과 · 바인더온도(2) 0℃ · 모터전류 0A · 총혼련시간 0초 · "
                       f"혼련물·바인더온도 {TEMP_DISPLAY_CAP:g}℃ 초과).")
        if wx_days:
            out.caption(f"기온은 **기상청 포항(138) 관측값**이고 공장 안 온도가 아닙니다 — 혼련 배치가 있는 "
                       f"작업일(오전 8시~다음날 8시) {wx_days:,}일에 하루 1점씩 찍었습니다.")

    def _settings(default, key, grain_default="월 평균", norm_default=False, trend_default=False):
        """그래프 1개의 설정 칸 — 값만 읽어 dict 로 돌려준다. 그리기는 「그래프 그리기」 버튼을 눌러야 한다(2026-12-01 사용자 지시).
        서로 잠기는 칸(추세선 → 창, 표시 방식 · 제품 수 → 규격선)은 바로 반응한다."""
        default = [c for c in default if c in pool]
        cc1, cc2, cc4, cc3, cc5, cc6, cc7, cc8 = st.columns([3, 1.3, 1.3, 1.1, 1.2, 0.9, 1.0, 1.0])
        picked = cc1.multiselect("표시 지표", pool, default=default, format_func=lambda c: lbl_map.get(c, c),
                                 key=f"{key}_pick", label_visibility="collapsed")
        split_opts = ["평균(합산)"] + [c for c in SPLIT_CANDIDATES if c in f.columns]
        split = cc2.selectbox("분리 기준", split_opts, key=f"{key}_split",
                              label_visibility="collapsed",
                              help="평균(합산) = 선택 지표를 월 평균 하나로. "
                                   "분리 기준을 고르면 그 값별로 선을 나눠 그린다 "
                                   "(여러 배합·제품이 한 평균에 섞이는 것을 피할 때).")
        # 지표 1개면 정규화를 끄고 잠근다 — 원래 값 · 단위로 본다(2026-12-14 사용자 지시). 키를 나눠 여러 지표일 때 고른 값은 남긴다
        multi_ind = len(picked or default) > 1
        norm = cc3.checkbox("정규화(0~1)", value=norm_default if multi_ind else False,
                            key=f"{key}_norm" if multi_ind else f"{key}_norm_single", disabled=not multi_ind,
                            help="지표별 최소~최대를 0~1로 스케일. 스케일이 다른 지표를 한 그래프에서 비교할 때 사용. "
                                 "지표가 1개면 원래 값으로 그리도록 꺼진다.")
        hide_bad = cc5.checkbox("이상치 숨기기", value=True, key=f"{key}_hidebad",
                                help="점 그래프에서 이상치를 숨긴다. ① 계측실패(평균에서도 빠짐): 혼련물온도 0℃ 이하 · "
                                     "바인더온도(1) 150℃ 초과 · 바인더온도(2) 0℃ · Mixer모터전류 0A · 총혼련시간 0초. "
                                     "② 표시 상한(그래프에서만): 혼련물온도·바인더온도(1)(2)(평균) 80℃ 초과 · "
                                     "충진비율(성형 1타) 같은 형상 중앙값 대비 ×1.3 초과·×0.77 미만. "
                                     "③ 극단값(그래프에서만): 지표마다 그린 점의 Q1 − 3×IQR 미만 · Q3 + 3×IQR 초과 — 그래프 아래 표에 따로 적는다. "
                                     "데이터는 지우지 않고, 숨긴 점 수를 그래프 아래에 적는다. 월 평균도 극단 로트를 빼고 평균한다.")
        trend = cc6.checkbox("추세선", value=trend_default, key=f"{key}_trend",
                             help=f"점 그래프 위에 이동 중앙값 선을 겹친다. 창 안 점이 {TREND_MIN_PTS}개 미만인 "
                                  "구간은 선을 끊어 데이터가 없는 곳을 잇지 않는다. 중앙값이라 이상치에 끌려가지 않는다. "
                                  "월 평균 표시에는 해당 없음(이미 선).")
        window = cc7.selectbox("창", TREND_WINDOWS, index=TREND_WINDOWS.index(TREND_DEFAULT_WINDOW),
                               format_func=lambda d: f"{d}일 창", key=f"{key}_window",
                               label_visibility="collapsed", disabled=not trend,
                               help="추세선 계산 창. 넓을수록 선이 많이 이어지지만 더 뭉뚱그려진다.")
        grain = cc4.selectbox("표시 방식", POINT_GRAINS, index=POINT_GRAINS.index(grain_default), key=f"{key}_grain",
                              label_visibility="collapsed",
                              help="월 평균 = 선 그래프. 나머지는 평균 없이 값을 점으로 모두 찍는다 — "
                                   "로트(로트+shape 1개=점 1개) · 혼련 배치(혼련 원본 행, 혼련 변수만) · "
                                   "벽돌 1매(성형검사↔후공정 같은 벽돌, 물성만). 가로축은 실제 날짜다.")
        # 규격 표시(2026-12-14 사용자 결정 — 조건이 맞으면 처음부터 켜져 있고, 칸은 끄는 용도):
        #  제품 1개 → 규격선 + 이탈 점 빨강 / 제품 여러 개 + 분리 기준 「제품」 + 지표 1개 → 이탈 점 빨강만
        #  (제품마다 규격이 달라 선은 긋지 않는다) / 그 밖(제품이 한 계열에 섞임) → 표시 없음
        #  지표가 2개 이상이면 표시 없음(어느 지표의 선 · 점인지 구분되지 않는다)
        one_prod = len(sel_products) == 1
        one_ind = len(picked or default) == 1
        multi_split = (not one_prod) and split == "제품"
        spec_ok = grain in SPEC_LINE_GRAINS and one_ind and (one_prod or multi_split)
        # 잠긴 칸은 체크 없이 보인다 — 켜진 것처럼 보이면 표시가 없는 까닭을 헷갈린다. 키를 나눠 사용자가 끈 값은 남긴다
        spec_on = cc8.checkbox("규격선 표시", value=True if spec_ok else False,
                               key=f"{key}_spec" if spec_ok else f"{key}_spec_locked", disabled=not spec_ok,
                               help="제품(재질) **1개**: 점마다 실제로 적용된 규격의 하한 · 상한을 빨간 점선으로 그리고, "
                                    "규격을 벗어난 점은 빨갛게 칠한다(기간 중 규격이 바뀌면 계단선). "
                                    "점 · 로트는 점이 로트 평균이라, 평균은 규격 안인데 시료 중 하나가 벗어난 로트는 속 빈 빨간 점. "
                                    "제품 **여러 개** + 분리 기준 「제품」 + 지표 1개: 제품마다 규격이 달라 선은 긋지 않고, "
                                    "점마다 그 제품의 규격으로 벗어난 점만 빨갛게 칠한다. "
                                    "제품이 한 계열에 섞이면(분리 기준이 제품이 아님) · 지표가 2개 이상이면 표시하지 않는다. "
                                    "점 · 로트 / 벽돌 1매 / 제품검사 1시료에서만. 조건이 맞으면 처음부터 켜져 있다.")
        spec_lines = bool(spec_on and spec_ok and one_prod)
        spec_on = spec_on and spec_ok
        use = picked or default
        sub_sel = {}
        if grain == "점 · 혼련 배치":
            gm = GRAIN_MAP[grain]
            for c, (title, dflt, hlp) in BATCH_SUB_PICK.items():
                opts = gm.get(c, [])
                if c in use and len(opts) > 1:
                    sub_sel[c] = st.multiselect(title, opts, default=[d for d in dflt if d in opts],
                                                key=f"{key}_{c}_sub", help=hlp)
        draw_all = False
        if grain != "월 평균":
            draw_all = st.checkbox(
                f"모든 점 그리기(느림 · {POINT_ALL_MAX:,}개까지)", value=False, key=f"{key}_allpts",
                help=f"점이 {POINT_BIN_FROM:,}개를 넘으면 칸 집계로 빠르게 그린다(모양은 같고 점 하나하나의 툴팁은 없다). "
                     f"켜면 모든 점을 그린다 — 10만 점마다 약 3.5초 더 걸린다. {POINT_ALL_MAX:,}개가 넘으면 브라우저가 멈출 수 있어 "
                     f"켜도 칸 집계로 그린다. 점이 {POINT_BIN_FROM:,}개 이하면 이 칸과 관계없이 모든 점을 그린다.")
        return {"use": tuple(use), "split": split, "norm": bool(norm), "hide_bad": bool(hide_bad),
                "trend": bool(trend), "window": window, "grain": grain, "spec_on": bool(spec_on),
                "spec_lines": spec_lines, "sub_sel": {k: tuple(v) for k, v in sub_sel.items()}, "draw_all": bool(draw_all)}

    def _draw(out, cfg, key, note=None):
        """저장된 설정(cfg)으로 그래프 1개를 그린다. 출력은 모두 out(그릇)에."""
        use, split, norm, hide_bad = list(cfg["use"]), cfg["split"], cfg["norm"], cfg["hide_bad"]
        trend, window, grain, spec_on = cfg["trend"], cfg["window"], cfg["grain"], cfg["spec_on"]
        if not use:
            out.caption("표시할 지표를 선택하세요.")
            return
        by = None if split == "평균(합산)" else split
        if by and by not in f.columns:
            by = None
        # #4 혼련기 바인더온도 (1)·(2) 불일치 — 바인더온도를 그리고 #4 데이터가 화면에 있으면 경고
        if any(c in BINDER_LABELS for c in use) and "혼련기" in f.columns \
                and f["혼련기"].astype(str).str.contains("#4").any():
            out.warning(BINDER_MIXER4_NOTE, icon="🔍")
        if grain != "월 평균":
            _points(out, use, by, norm, grain, key, hide_bad, trend, window, spec_on,
                    sub_sel=cfg["sub_sel"], draw_all=cfg["draw_all"], spec_lines=cfg.get("spec_lines", True))
            if note:
                out.caption(note)
            return
        base = f.dropna(subset=["_월"])
        dropped_note = None
        if by:
            base = base.dropna(subset=[by])
            # 고유값이 많으면(배합 79·shape 147) 전부 그리면 읽을 수 없다.
            # 행수 상위 N개만 그리고 무엇이 빠졌는지 명시한다.
            counts = base[by].value_counts()
            if len(counts) > MAX_TREND_SERIES:
                keep = counts.head(MAX_TREND_SERIES).index
                kept_rows = int(counts.head(MAX_TREND_SERIES).sum())
                dropped_note = (
                    f"{by} {len(counts)}개 중 데이터가 많은 상위 {MAX_TREND_SERIES}개만 표시합니다 "
                    f"(해당 {kept_rows:,}/{len(base):,} 행). "
                    f"특정 {by} 를 보려면 사이드바 필터에서 골라 주세요.")
                base = base[base[by].isin(keep)]
        recs = []
        miss_m = [lbl_map.get(c, c) for c in use if c not in base.columns]
        if miss_m:
            out.caption(f"⚠ 월 평균(로트) 단위에 없는 지표는 뺐습니다: {', '.join(miss_m)}")
        fenced_rows = []
        for c in use:
            if c not in base.columns:
                continue
            sub = base.dropna(subset=[c])
            if hide_bad and len(sub):
                # 월 평균도 극단 로트를 빼고 낸다(그래프에서만 — Dataset 평균은 그대로)
                tmp = pd.DataFrame({"지표": lbl_map.get(c, c), "값": pd.to_numeric(sub[c], errors="coerce")}, index=sub.index)
                fm = _trend_fence(tmp)
                if fm.any():
                    g = sub.loc[fm]
                    fenced_rows.append(pd.DataFrame({"지표": lbl_map.get(c, c), "로트번호": g["로트번호"].astype(str),
                                                     "날짜": g["_생산시각"].dt.strftime("%Y-%m-%d %H:%M"), "값": g[c]}))
                    sub = sub.loc[~fm]
            keys = ["_월"] + ([by] if by else [])
            grp = sub.groupby(keys)[c]
            m, n = grp.mean(), grp.count()
            for idx in m.index:
                month, grp_val = (idx, None) if by is None else (idx[0], idx[1])
                label = lbl_map.get(c, c)
                series = label if by is None else f"{label} · {grp_val}"
                recs.append({"_월": month, "지표": label, "계열": series,
                             "분리": "(합산)" if by is None else str(grp_val),
                             "값": float(m[idx]), "n": int(n[idx])})
        tr = pd.DataFrame(recs)
        if tr.empty:
            out.caption("월별 데이터가 없습니다.")
            return
        if dropped_note:
            out.caption(dropped_note)
        elif by and tr["계열"].nunique() > MAX_TREND_SERIES:
            out.caption(f"계열 {tr['계열'].nunique()}개 — 읽기 어려우면 지표 수를 줄여 주세요.")
        # 공장 온·습도는 전부 기상청 값이다(2026-11-25 — 검사 파일 기록값은 쓰지 않는다).
        # 분리해 보면 계열 차이는 그 지표의 차이가 아니라 '그 계열이 어느 날 생산됐나' 의 차이다.
        if by:
            wx = [lbl_map.get(c, c) for c in use if c in WEATHER_PROXY_COLS]
            if wx:
                srcs = (f["온습도_출처"].value_counts().to_dict()
                        if "온습도_출처" in f.columns else {})
                est = int(sum(v for k, v in srcs.items() if str(k).startswith("기상청")))
                tot = int(sum(srcs.values())) or 1
                out.warning(
                    f"**{' · '.join(wx)}** 은(는) 현재 필터에서 {est:,}/{tot:,}행"
                    f"({est / tot * 100:.0f}%)이 **기상청 기온·습도**입니다(공장 실측 온·습도는 아직 수집하지 않습니다). "
                    f"'{by}' 별로 나눠 보이는 차이는 공장 안 온도 차이가 아니라 "
                    f"**그 {by} 가 생산된 날짜(계절) 차이**입니다. 같은 날이면 값이 같습니다.",
                    icon="🌡️")

        # 생산이 없던 달에서 선을 끊는다 — 몇 달 떨어진 점을 직선으로 이으면 그 사이에
        # 데이터가 있는 것처럼 보인다. 연속 월 축을 만들고 빈 달은 값 없음(None)으로 둔다.
        months = pd.period_range(min(tr["_월"]), max(tr["_월"]), freq="M").astype(str).tolist()
        gaps = []
        for ser, g in tr.groupby("계열"):
            have = set(g["_월"])
            lo, hi = g["_월"].min(), g["_월"].max()
            for mth in months:
                if lo <= mth <= hi and mth not in have:
                    row0 = g.iloc[0]
                    gaps.append({"_월": mth, "지표": row0["지표"], "계열": ser,
                                 "분리": row0["분리"], "값": None, "n": 0})
        if gaps:
            tr = pd.concat([tr, pd.DataFrame(gaps)], ignore_index=True)
        tr = tr.sort_values(["계열", "_월"]).reset_index(drop=True)

        if norm:
            # 정규화는 지표 단위로 (분리된 계열끼리 같은 축에서 비교되도록). 정수 열에 소수를 못 쓰므로 실수로 바꾼다
            tr["값"] = pd.to_numeric(tr["값"], errors="coerce").astype(float)
            for lab in tr["지표"].unique():
                mask = tr["지표"] == lab
                lo, hi = tr.loc[mask, "값"].min(), tr.loc[mask, "값"].max()
                if pd.notna(lo) and pd.notna(hi) and hi > lo:
                    tr.loc[mask, "값"] = (tr.loc[mask, "값"] - lo) / (hi - lo)
        tr["표본"] = tr["n"].map(lambda x: "n≥3" if x >= 3 else "n<3")

        tooltip = ["_월", "지표"] + ([alt.Tooltip("분리:N", title=by)] if by else []) + [
            alt.Tooltip("값:Q", format=".3g"), alt.Tooltip("n:Q", title="표본수")]
        x = alt.X("_월:N", title=None, sort=months)
        y = alt.Y("값:Q", title="정규화 (0~1)" if norm else None, scale=alt.Scale(zero=False))
        sc = _series_scale(tr["계열"])
        # 범례 (n) = 그 계열의 월 평균에 들어간 로트 수 합(월 점 개수가 아님 — 2026-12-01 사용자 결정)
        n_ser = tr.groupby("계열")["n"].sum().to_dict()
        color = alt.Color("계열:N", title=None, legend=_count_legend(n_ser), **({"scale": sc} if sc else {}))
        enc = {"x": x, "y": y, "color": color}
        if by and len(use) > 1:
            # 지표가 여러 개면 선 모양으로도 구분해 색만으로 읽지 않게 한다
            enc["strokeDash"] = alt.StrokeDash("지표:N", title=None,
                                               legend=_count_legend(tr.groupby("지표")["n"].sum().to_dict()))
        line = alt.Chart(tr).mark_line().encode(**enc)
        pts = alt.Chart(tr.dropna(subset=["값"])).mark_point(filled=True).encode(
            x=x, y=y, color=color,
            opacity=alt.Opacity("표본:N", scale=alt.Scale(domain=["n≥3", "n<3"], range=[1.0, 0.25]),
                                legend=None),
            size=alt.Size("표본:N", scale=alt.Scale(domain=["n≥3", "n<3"], range=[50, 16]), legend=None),
            tooltip=tooltip,
        )
        out.altair_chart((line + pts).properties(height=TREND_LINE_H), use_container_width=True)
        if fenced_rows:
            _show_fenced(out, pd.concat(fenced_rows, ignore_index=True), ["지표", "로트번호", "날짜", "값"])
        if note:
            out.caption(note)

    def _trend_block(title, dflt_txt, dflt, key, note):
        _trend_block_impl(title, dflt_txt, dflt, key, note, _settings, _draw)

    NOTE = ("스케일이 다른 지표를 함께 보려면 **정규화(0\\~1)** 를 켜세요 (지표별 최소\\~최대 → 0\\~1, 경향만 비교). "
            "커버리지 낮은 지표(열간곡강도·제품화학·일부 원료·건조로)는 그 달 표본 n<3 이면 작고 흐린 점으로 표시.")
    # 기본 구성 (2026-12-01 사용자 확정) — 그래프 1 = 압축강도 · 상대충진 · Mixer모터전류 / 그래프 2 = 압축강도 · 부피비중 · 기공률.
    # (예전 11-09 구성: 그래프 1 혼련 갈래 상대충진·모터전류·압축강도·입도 0.075mm이하 / 그래프 2 성형 갈래 고압측정·기공률·상대충진 — LOG 45절)
    # 「그래프 그리기」는 그래프마다 하나(2026-12-01 사용자 지시 — 설정 · 버튼 · 그래프를 한 묶음으로 붙여 놓는다).
    _trend_block("그래프 1", "압축강도·상대충진·Mixer모터전류", TREND_DEFAULT_G1, "trend_g1", NOTE)
    st.markdown("")
    _trend_block("그래프 2", "압축강도·부피비중·기공률", TREND_DEFAULT_G2, "trend_g2", NOTE)


def _trend_block_impl(title, dflt_txt, dflt, key, note, settings, draw):
    """그래프 1개 = 설정 줄 → 「그래프 그리기」 → 그래프. 설정 칸 · 사이드바를 바꿔도 바로 다시 그리지 않는다.
    버튼을 누른 순간의 설정(그래프 설정 + 사이드바 필터)을 session_state 에 저장하고 그 설정으로 그린다.
    처음 들어오면 기본 설정으로 한 번 그린다. 설정이 바뀌면 이전 그래프를 그대로 두고 알린다.
    서버는 그림이 아니라 설정만 기억한다 — 다시 그릴 때는 저장된 설정으로 다시 계산한다."""
    st.markdown(f"**{title}** &nbsp; <small>(기본: {dflt_txt} · 지표 추가/제거 가능)</small>", unsafe_allow_html=True)
    cfg = settings(dflt, key, grain_default="점 · 로트", norm_default=True, trend_default=True)
    cur = {"g": cfg, "filters": _trend_filter_state()}
    sk, tk = f"{key}_applied", f"{key}_applied_at"
    b1, b2 = st.columns([1, 6])
    if b1.button("▶ 그래프 그리기", type="primary", key=f"{key}_draw") or sk not in st.session_state:
        st.session_state[sk] = cur
        st.session_state[tk] = pd.Timestamp.now().strftime("%H:%M:%S")
    applied = st.session_state[sk]
    if applied != cur:
        b2.warning("설정이 바뀌었습니다 — 아래는 이전 설정의 그래프입니다. **「그래프 그리기」** 를 누르면 새 설정으로 그립니다.",
                   icon="✏️")
    else:
        b2.caption(f"그린 시각 {st.session_state.get(tk, '')} · 아래 그래프는 지금 설정과 같습니다.")
    fl = applied["filters"]
    st.caption("그린 설정 · 사이드바: " + _trend_filter_text(fl))
    with _trend_scope(_trend_frame(fl), fl):
        draw(st.container(), applied["g"], key, note=note)


def _spec_pass_ratio(frame, spec_cols=None):
    """지정한 규격 지표를 모두 만족하는 로트 비율 (값이 있는 지표만 대상). → (비율%, 판정대상수).

    물성 3개는 최악값으로 판정한다 — _spec_group_masks 와 같은 기준이어야 한다.
    """
    cols = spec_fields(frame, spec_cols)
    if not cols:
        return None, 0
    verd = pd.DataFrame({c: lot_verdict(frame, c) for c in cols}, index=frame.index)
    judged_mask = (verd != "미상").any(axis=1)
    n = int(judged_mask.sum())
    if not n:
        return None, 0
    ok = int((judged_mask & ~(verd == "이탈").any(axis=1)).sum())
    return ok / n * 100, n


LOW_N = 50  # 판정대상이 이보다 적으면 저표본 경고


def _wilson_lower(k, n, z=1.96):
    """적합 비율 k/n 의 Wilson score 하한 (근사). n=0 이면 None."""
    if not n:
        return None
    ph = k / n
    denom = 1 + z * z / n
    center = ph + z * z / (2 * n)
    margin = z * ((ph * (1 - ph) / n + z * z / (4 * n * n)) ** 0.5)
    return max(0.0, (center - margin) / denom)


def _spec_conformance_rows(frame):
    """지표별 규격 부적합 분해 — 건수·비율·커버리지·적합률 하한(Wilson)."""
    total = len(frame)
    rows = []
    for field_ in spec_fields(frame):
        vd_all = lot_verdict(frame, field_)
        judged = vd_all != "미상"
        n = int(judged.sum())
        if n == 0:
            continue
        vv = pd.to_numeric(frame.loc[judged, field_], errors="coerce")
        dev = int((vd_all == "이탈").sum())
        lo, hi, _src = lot_spec(frame.loc[judged], field_)
        u_m, o_m = _out_of_spec(vv, lo, hi)
        under, over = int(u_m.sum()), int(o_m.sum())
        wl = _wilson_lower(n - dev, n)
        rows.append({
            "계층": SPEC_TIER.get(field_, "기타"),
            "_순서": SPEC_ORDER.get(field_, 99),
            "지표": _short(field_),
            "규격": spec_text(frame.loc[judged], field_, with_unit=False),
            "중앙값": round(float(vv.median()), 3) if vv.notna().any() else None,
            "부적합률(%)": round(dev / n * 100, 1),
            "부적합 건수": dev,
            "하한미달": under,
            "상한초과": over,
            "판정대상": n,
            "판정제외": total - n,
            "커버리지(%)": round(n / total * 100, 1) if total else 0.0,
            "적합률 하한(%)": round(wl * 100, 1) if wl is not None else None,
            "저표본": n < LOW_N,
        })
    return rows


def kpi_row():
    k1, k2, k3, k4, k5 = st.columns(5)
    n = len(f)
    complete_ratio = (f["연결상태"] == "COMPLETE").mean() * 100 if n else 0
    scope_label = ", ".join(sel_products) if sel_products else "전체 제품"
    if sel_plants:
        scope_label += " · " + "·".join(sel_plants)
    k1.metric("분석 데이터 건수", f"{n:,} Lot.",
              help=f"필터 적용 결과 ({scope_label}). 전체 Dataset {len(df):,}개")
    k2.metric("COMPLETE 비율", f"{complete_ratio:.1f} %",
              help="혼련·성형·성형검사·후공정검사 4개 그룹이 모두 연결된 로트의 비율(COMPLETE). "
                   "2~3개만 연결되면 PARTIAL, 1개면 MINIMAL")
    k3.metric("평균 데이터 품질 점수", f"{_fmt(f['데이터품질점수'].mean(), 1)} / 100",
              help="Traceability·Completeness·Consistency·Timeliness 4개 축을 종합한 점수")
    fr, fn = _spec_pass_ratio(f, CORE_FINAL_SPECS + AUX_FINAL_SPECS)
    gr, gn = _spec_pass_ratio(f, GATE_SPECS)
    ar, an = _spec_pass_ratio(f)  # 전항목(참고)
    # 재질마다 규격이 있는 계층이 다르다 — 새 재질 32종은 최종 규격만 있고 소지비중·입도는 미확정이다(2026-11-25).
    # 판정 대상이 없는 계층은 숫자 대신 '규격 미확정' 으로 적는다(None 을 숫자 서식에 넣으면 화면 전체가 멈춘다).
    def _pct(r, n_):
        return f"{r:.1f} % / {n_:,}" if r is not None else "— (규격 미확정 · 판정 대상 없음)"
    k4.metric("최종 제품 규격 적합", f"{fr:.1f} %" if fr is not None else "—",
              help=(f"G4 물성·화학 규격 모두 적합 / 판정대상 {fn:,}\n"
                    f"중간 관문(소지비중·입도) 통과: {_pct(gr, gn)}\n"
                    f"전 규격 항목(중간 포함): {_pct(ar, an)}"
                    if fr is not None else
                    (f"{sel_product} 규격 미확정 — 적합 판정하지 않음"
                     if pending_note else "판정 대상 없음")))
    # 「모델 버전」 → 「데이터 기준일」(2026-12-14 사용자 결정 — 회귀 · ML 조기경보는 신뢰도가 낮아 첫 화면에서 내림)
    _last = pd.to_datetime(df["_생산시각"], errors="coerce").max() if "_생산시각" in df.columns else None
    _run_at = str(manifest.get("run_at", ""))[:16].replace("T", " ")
    k5.metric("데이터 기준일", _last.strftime("%Y-%m-%d") if _last is not None and pd.notna(_last) else "—",
              help=f"전체 Dataset 에서 가장 늦은 로트 생산 시각(필터와 무관). 갱신(run) 시각 {_run_at or '—'}.")


# ================================================================ 3σ 조기경보 (2026-12-14 사용자 승인 · LOG 86)
SPC_COLORS = {"이탈": "#c92a2a", "경보": "#f08c00", "주의": "#f08c00"}   # 12-15: 보이는 등급 = 이탈 · 경보 둘(주의는 경보로)


def _lot_view(lots, since):
    """로트 기간 셈 — analysis_pipeline.spc_alarm_pipeline.lot_view(메일 · 검증과 같은 함수 · 2026-12-16 (나))."""
    import sys
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from analysis_pipeline.spc_alarm_pipeline import lot_view, lot_counts
    rows = lot_view(lots, since)
    return rows, lot_counts(rows)


LOT_GRADE_COLORS = {"3σ 이탈": "#c92a2a", "규격 이탈": "#c92a2a", "3σ 경보": "#f08c00"}


def _lot_text(lot, src) -> str:
    """3σ 표의 로트 칸(2026-12-16 사용자 결정) — 로트번호 글자 그대로(예 261130P0007 · 숫자로 바꾸지 않는다) ·
    연속추정은 「(추정)」 · 로트가 없으면 「미연결」."""
    lot = "" if lot is None else str(lot)
    if not lot:
        return "미연결"
    return f"{lot} (추정)" if src == "연속추정" else lot


@st.cache_data(show_spinner="3σ 조기경보 불러오는 중…")
def _spc_cached(ver: float = 0.0):
    return load_spc_alarm()


def _spc():
    import os
    fp = Path(os.environ.get("FUTUREM_SPC_JSON") or Path(__file__).resolve().parent.parent / "outputs" / "current.txt")
    return _spc_cached(fp.stat().st_mtime if fp.exists() else 0.0)


def _spc_chart(spc, prod, plant, item, mark_day=None, mark_req=None):
    """한 단위(재질 · 공장 · 항목) 관리도 — 점 = 의뢰 1건(1·2차 평균) · 중심선 μ · 경보선 · 주의선(판정일마다 직전 365일 기준선) · 규격.
    mark_day · mark_req = 표에서 고른 줄 — 그 날 세로 점선 · 그 의뢰 점에 검은 고리."""
    ch = spc["chart"]
    c = ch[(ch["제품"] == prod) & (ch["공장"] == plant) & (ch["항목"] == item)].copy()
    chart_from = spc.get("params", {}).get("관리도_시작", "2025-01-01")
    if c.empty:
        st.caption(f"관리도 점이 없습니다({chart_from[:7]} 이후 점만 싣습니다).")
        return
    if mark_day and str(mark_day)[:10] < chart_from:
        st.caption(f"고른 줄({str(mark_day)[:10]})은 관리도 범위 밖입니다({chart_from[:7]} 이후 점만 싣습니다).")
    al = spc["alarms"]
    al = al[(al["제품"] == prod) & (al["공장"] == plant) & (al["항목"] == item)]
    first = set(zip(al["시작일"], al["의뢰번호"], al["자재코드"]))
    if "울림" not in c.columns:   # 예전 산출물(12-14 첫 판) — 묶음 첫 점만 안다
        g1 = dict(zip(zip(al["시작일"], al["의뢰번호"], al["자재코드"]), al["첫_등급"]))
        c["울림"] = [g1.get(k, "") for k in zip(c["day"], c["의뢰번호"], c["자재코드"])]
    c["울림"] = c["울림"].fillna("")
    c["묶음"] = ["첫 점" if k in first else ("묶음 안" if g else "")
                for k, g in zip(zip(c["day"], c["의뢰번호"], c["자재코드"]), c["울림"])]
    if "평균_규격이탈" not in c.columns:
        c["평균_규격이탈"] = c["규격이탈"]
    c["평균_규격이탈"] = c["평균_규격이탈"].fillna("")
    c["점"] = ["평균 규격 이탈" if a == "Y" else ("시료 하나만 이탈" if b == "Y" else "규격 안")
              for a, b in zip(c["평균_규격이탈"], c["규격이탈"])]
    c["day"] = pd.to_datetime(c["day"])
    long = []
    for col, lab in (("μ", "중심(직전 365일 평균)"), ("경보선_하", "경보선"), ("경보선_상", "경보선"),
                     ("주의선_하", "주의선"), ("주의선_상", "주의선"), ("하한", "규격"), ("상한", "규격")):
        if col in c.columns and c[col].notna().any():
            t = c[["day", col]].dropna().groupby("day", as_index=False)[col].first().rename(columns={col: "선값"})
            t["선"], t["쪽"] = lab, col
            long.append(t)
    base = alt.Chart(c)
    x = alt.X("day:T", title=None, axis=alt.Axis(format="%y-%m"))
    layers = []
    if long:
        L = pd.concat(long)
        dom = [d for d in ("중심(직전 365일 평균)", "경보선", "주의선", "규격") if d in set(L["선"])]
        rng = {"중심(직전 365일 평균)": "#868e96", "경보선": "#e03131", "주의선": "#f08c00", "규격": "#212529"}
        dash = {"중심(직전 365일 평균)": [1, 0], "경보선": [6, 3], "주의선": [2, 2], "규격": [1, 0]}
        layers.append(alt.Chart(L).mark_line(interpolate="step-after", strokeWidth=1.5).encode(
            x=x, y=alt.Y("선값:Q"), detail="쪽:N",
            color=alt.Color("선:N", title=None, scale=alt.Scale(domain=dom, range=[rng[d] for d in dom]),
                            legend=alt.Legend(orient="top")),
            strokeDash=alt.StrokeDash("선:N", scale=alt.Scale(domain=dom, range=[dash[d] for d in dom]), legend=None),
            tooltip=[alt.Tooltip("day:T", title="날", format="%Y-%m-%d"), alt.Tooltip("선:N"),
                     alt.Tooltip("선값:Q", format=".3f")]))
    tip = [alt.Tooltip("day:T", title="검사일", format="%Y-%m-%d"), alt.Tooltip("의뢰번호:N"), alt.Tooltip("자재코드:N"),
           alt.Tooltip("값:Q", format=".3f"), alt.Tooltip("시료수:Q", title="시료(차수)"),
           alt.Tooltip("기준선_점수:Q", title="기준선 점수"), alt.Tooltip("점:N", title="규격"),
           alt.Tooltip("울림:N"), alt.Tooltip("묶음:N", title="경보 묶음")]
    yv = alt.Y("값:Q", title=item, scale=alt.Scale(zero=False))
    # 점: 파란 = 규격 안 · 꽉 찬 빨강 = 1·2차 평균(점 위치)도 규격 밖 · 속 빈 빨강 = 평균은 안 · 시료 하나만 이탈
    pdom = [d for d in ("규격 안", "평균 규격 이탈", "시료 하나만 이탈") if d in set(c["점"])]
    pfill = {"규격 안": "#4c78a8", "평균 규격 이탈": SPEC_RED, "시료 하나만 이탈": "#ffffff"}
    pstroke = {"규격 안": "#4c78a8", "평균 규격 이탈": SPEC_RED, "시료 하나만 이탈": SPEC_RED}
    c["_순"] = c["점"].map({"규격 안": 0, "시료 하나만 이탈": 1, "평균 규격 이탈": 2})
    layers.append(alt.Chart(c.sort_values("_순")).mark_point(size=45, filled=True, strokeWidth=1.5, opacity=0.85).encode(
        x=x, y=yv, tooltip=tip, order="_순:Q",
        fill=alt.Fill("점:N", title="점(1·2차 평균)", scale=alt.Scale(domain=pdom, range=[pfill[d] for d in pdom]),
                      legend=alt.Legend(orient="bottom", direction="horizontal")),
        stroke=alt.Stroke("점:N", title="점(1·2차 평균)", scale=alt.Scale(domain=pdom, range=[pstroke[d] for d in pdom]),
                          legend=alt.Legend(orient="bottom", direction="horizontal"))))
    # 고리 = 이탈 · 경보가 새로 울린 점(묶음 첫 점)만(2026-12-14 사용자 결정 — 같은 묶음 안 다시 울린 점은 그리지 않음)
    rung = c[c["묶음"] == "첫 점"]
    if not rung.empty:
        gdom = [d for d in ("이탈", "경보") if d in set(rung["울림"])]
        layers.append(alt.Chart(rung).mark_point(size=200, strokeWidth=2.2, filled=False).encode(
            x=x, y=yv, tooltip=tip,
            stroke=alt.Stroke("울림:N", title="새로 울린 점(고리)",
                              scale=alt.Scale(domain=gdom, range=[SPC_COLORS[d] for d in gdom]),
                              legend=alt.Legend(orient="bottom", direction="horizontal"))))
    if mark_day:
        layers.append(alt.Chart(pd.DataFrame({"day": [pd.Timestamp(mark_day)]})).mark_rule(
            color="#868e96", strokeDash=[3, 3], strokeWidth=1.2).encode(x="day:T"))
    if mark_req:
        sel = c[(c["의뢰번호"] == str(mark_req)) &
                ((c["day"] == pd.Timestamp(mark_day)) if mark_day else True)]
        if not sel.empty:
            layers.append(alt.Chart(sel).mark_point(size=420, strokeWidth=2.5, filled=False, color="#212529").encode(
                x=x, y=yv, tooltip=tip))
    st.altair_chart(alt.layer(*layers).resolve_scale(color="independent", stroke="independent", fill="independent")
                    .properties(height=380),
                    use_container_width=True)
    st.caption("점 = 의뢰 1건(1·2차 평균) · 파란 점 = 규격 안 · 꽉 찬 빨간 점 = 평균도 규격 밖 · 속 빈 빨간 점 = 평균은 규격 안이고 "
               "1·2차 중 하나만 이탈 · 진빨강 고리 = 이탈 · 주황 고리 = 경보가 새로 울린 점(같은 방향 7일 안 다시 울린 점은 고리 없이 "
               "앞 묶음에 들어감) · 경보선 · 주의선은 경보를 가르는 두 선(규격 가까운 쪽은 주의선 · 먼 쪽은 경보선이 먼저 걸림) · "
               "큰 검은 고리 · 회색 세로 점선 = 표에서 고른 줄. "
               "선은 판정일마다 직전 365일(최소 20점) 기준선으로 다시 그은 값 — 기준선이 모자란 날은 선이 없습니다.")


def P_LEAD(spc) -> int:
    return int(spc.get("params", {}).get("이후_일", 28))


def _spc_lot_tab(spc, lrows, label, days, asof, picks, _mark):
    """로트별 탭(2026-12-16 사용자 결정 (나)) — 제품 × 공장 로트 수 · 로트 표(누르면 그 로트의 전체 의뢰 · 관리도)."""
    lpm = spc.get("lot_plant_month")
    if days == "이번 달" and lpm is not None and not lpm.empty:
        pmm = lpm[lpm["달"] == f"{asof:%Y-%m}"].copy()
        if not pmm.empty:
            pmm["걸린 항목"] = pmm["걸린_항목"].map(lambda xs: " · ".join(xs))
            st.markdown(f"**제품 × 공장별 {label}** — 로트 수 (규격 이탈 로트 ⊃ 3σ 이탈 로트 · 3σ 경보 로트는 규격 이탈 로트 뺌)")
            st.dataframe(pmm.sort_values(["규격_이탈_로트", "3σ_이탈_로트", "3σ_경보_로트"], ascending=False)
                         [["제품", "공장", "규격_이탈_로트", "3σ_이탈_로트", "3σ_경보_로트", "규격_이탈_의뢰", "걸린 항목"]]
                         .rename(columns={"규격_이탈_로트": "규격 이탈 로트", "3σ_이탈_로트": "그중 3σ 이탈", "3σ_경보_로트": "3σ 경보 로트",
                                          "규격_이탈_의뢰": "규격 이탈 의뢰"}),
                         hide_index=True, use_container_width=True, height="auto")
    if not lrows:
        st.caption(f"{label} 규격 이탈 · 3σ 울림이 있는 로트가 없습니다.")
        return
    v = pd.DataFrame([{
        "등급": r["등급"], "로트번호": (_lot_text(r["로트번호"], "") if r["로트번호"] else "미연결 · " + r["로트"].split("|")[1]),
        "제품": r["제품"], "공장": r["공장"],
        "이탈 의뢰 / 전체 의뢰": f"{r['기간_이탈의뢰']} / {r['전체_의뢰']}",
        "검사 구성": r["검사_구성"], "부위(비고)": r["부위"], "걸린 항목": " · ".join(r["걸린_항목"]),
        "처음": r["처음"], "마지막": r["마지막"]} for r in lrows])
    cols = list(v.columns)
    st.caption("행 왼쪽을 클릭하면 아래에 그 로트의 전체 의뢰와 관리도가 나옵니다. "
               "등급 = 그 로트에서 가장 높은 것(3σ 이탈 › 규격 이탈 › 3σ 경보) · 이탈 의뢰 = 이 기간 규격 이탈 의뢰 · "
               "전체 의뢰 = 그 로트의 모든 제품검사 의뢰(기간 상관없음 · 합격 포함) · 부위 = 비고 글에서 읽음")
    ev = st.dataframe(v.style.apply(lambda r: [f"color: {LOT_GRADE_COLORS.get(r['등급'], '')}; font-weight: 600"
                                               if c_ == "등급" else "" for c_ in cols], axis=1),
                      hide_index=True, use_container_width=True, height="auto", key="spc_lot_table",
                      on_select=lambda: _mark("lot"), selection_mode="single-row-required")
    rows = getattr(ev.selection, "rows", []) if ev else []
    L = lrows[rows[0] if rows and rows[0] < len(lrows) else 0]
    # 관리도 = 그 로트의 가장 높은 등급 이벤트(3σ 이탈 › 규격 › 경보)의 첫 것
    rank = {"이탈": 3, "규격": 2, "경보": 1}
    e = sorted(L["기간_이벤트"], key=lambda e: (-rank[e[1]], e[0]))[0]
    q = next((q for q in L["의뢰"] if q["의뢰번호"] == e[2] and q["자재코드"] == e[3]), {})
    item = e[4].split("(")[0]
    picks["lot"] = {"제품": q.get("제품", L["제품"]), "공장": q.get("공장", L["공장"]), "항목": item, "day": e[0], "req": e[2],
                    "label": f"로트 {L['로트번호'] or '미연결'} · {e[2]} ({e[0]})"}
    ev_by = {}
    for x in L["기간_이벤트"]:
        ev_by.setdefault((x[2], x[3]), []).append(("규격 이탈" if x[1] == "규격" else "3σ " + x[1]) + " " + x[4])
    st.markdown(f"**로트 {L['로트번호'] or '미연결'} — 전체 의뢰 {len(L['의뢰'])}**")
    st.dataframe(pd.DataFrame([{
        "검사일": qq["검사일"], "의뢰번호": qq["의뢰번호"], "자재코드": qq["자재코드"], "검사유형": qq["검사유형"],
        "원의뢰번호": qq["원의뢰번호"], "부위(비고)": qq["부위"], "평가": qq["평가"],
        "이 기간 이탈 · 울림": " · ".join(dict.fromkeys(ev_by.get((qq["의뢰번호"], qq["자재코드"]), [])))} for qq in L["의뢰"]]),
        hide_index=True, use_container_width=True, height="auto")


def _spc_panel():
    """첫 화면 3σ 조기경보 패널 — 이탈 · 경보(건) · 제품 × 공장 · 규격 이탈 · 기준선 부족 · 월별 + 고른 줄의 관리도. 산출물이 없는 예전 run 이면 숨긴다."""
    spc = _spc()
    if not spc:
        return
    S = spc["summary"]
    asof = pd.Timestamp(S["판정기준일"])
    st.markdown("#### 3σ 조기경보 &nbsp; <small>(제품검사 · 상위 10 재질 × 공장 × 규격 항목 · R1)</small>",
                unsafe_allow_html=True)
    st.caption("사이드바 필터(제품 · 공장 · 기간)와 따로 — 상위 10 재질 전체를 봅니다. 판정 기준일 = 제품검사 마지막 검사일.")
    # 기간 — 이번 달(메일과 같은 셈 · 12-15) · 최근 14 · 30 · 90일
    opts = ["이번 달", 14, 30, 90]
    days = st.radio("기간", opts, index=0, horizontal=True, key="spc_days",
                    format_func=lambda d: d if isinstance(d, str) else f"최근 {d}일", label_visibility="collapsed")
    since = (asof.replace(day=1) if days == "이번 달" else asof - pd.Timedelta(days=days - 1)).strftime("%Y-%m-%d")
    label = f"{asof:%m}월 누적" if days == "이번 달" else f"최근 {days}일"
    al, r3, units = spc["alarms"], spc["r3"], spc["units"]
    cases = [c for c in spc.get("cases", []) if c["처음_울림"] >= since]
    n_out = sum(c["등급"] == "이탈" for c in cases)
    n_al = sum(c["등급"] == "경보" for c in cases)
    r3_now = r3[r3["day"] >= since]
    n_r3 = r3_now[["의뢰번호", "자재코드"]].drop_duplicates().shape[0] if not r3_now.empty else 0
    short = units[units["상태"] == "기준선 부족"]
    lots_all = spc.get("lots") or []
    lrows, lc = _lot_view(lots_all, since) if lots_all else ([], None)
    if lc is not None:   # 로트 중심(2026-12-16 사용자 결정 (나)) — 큰 숫자 = 로트 · 의뢰 수는 작은 글씨
        k = st.columns(4)
        k[0].metric("규격 이탈 로트", f"{lc['규격_이탈_로트']:,}",
                    help="같은 기간 제품검사에서 규격 밖 시료(1·2차 중 하나라도)가 나온 로트 수. 아래 3σ 이탈 로트를 포함합니다. "
                         "작은 글씨 = 그 로트들의 규격 이탈 의뢰 수(재검사 · 부위별 검사 등 한 로트에 여러 의뢰)")
        k[1].metric("그중 3σ 이탈", f"{lc['3σ_이탈_로트']:,}",
                    help="규격 이탈 로트 가운데 3σ 관리도에서 「이탈」이 울린 로트(의뢰의 1·2차 평균이 규격 밖) — 바로 조치. "
                         "나머지는 1·2차 중 한 시료만 규격 밖")
        k[2].metric("3σ 경보 로트", f"{lc['3σ_경보_로트']:,}",
                    help="규격 안이지만 평소와 다른 값(경보)이 울린 로트 — 규격 이탈 로트는 빼고 셉니다. 곧 이탈한다는 예측이 아니라 원인 확인 알림")
        k[3].metric("판정 기준일", S["판정기준일"],
                    help=f"감시 단위 {S['감시_단위']} · 기준선 부족 {S['기준선_부족_단위']} (직전 365일 점 < 20)")
        st.caption(f"{label} · 숫자 = 로트 · 규격 이탈 로트 {lc['규격_이탈_로트']}개의 규격 이탈 의뢰 {lc['규격_이탈_의뢰']}건 · "
                   f"3σ 건(같은 항목 7일 묶음 · 의뢰 기준)은 이탈 {n_out} · 경보 {n_al} — 「3σ 건 (의뢰)」 탭"
                   + (f" · 로트 미연결 의뢰 {lc['미연결']}" if lc["미연결"] else ""))
    k = st.columns(4) if lc is None else None
    if lc is None:
      k[0].metric("이탈", f"{n_out:,}", help="울린 점의 1·2차 평균이 이미 규격 밖 — 바로 조치. 건 = 처음 울린 의뢰가 같은 항목 묶음을 한 건으로 "
                                         "합친 것(같은 재질 · 공장 · 항목 · 방향 7일 안 반복 = 한 묶음 · 하나라도 이탈이면 이탈)")
    if lc is None:
      k[1].metric("경보", f"{n_al:,}", help="규격 안이지만 평소와 다른 값 — 이 제품을 확인해 보세요. 곧 이탈한다는 예측이 아니라 원인 확인 알림")
    if lc is None:
      k[2].metric("규격 이탈 의뢰", f"{n_r3:,}", help="같은 기간 규격 밖 의뢰 수(의뢰번호 + 자재코드 하나 = 1 · 공장 미상 · 기준선 부족 단위 포함)")
    if lc is None:
      k[3].metric("판정 기준일", S["판정기준일"],
                  help=f"감시 단위 {S['감시_단위']} · 기준선 부족 {S['기준선_부족_단위']} (직전 365일 점 < 20)")
    names = [f"3σ 건 (의뢰) ({n_out + n_al})", f"규격 이탈 의뢰 ({n_r3})", f"기준선 부족 ({len(short)})", "월별 · 규칙"]
    if lc is not None:
        tabs_ = st.tabs([f"로트별 ({len(lrows)})"] + names)
        tab_lot, tabs = tabs_[0], tabs_[1:]
    else:
        tab_lot, tabs = None, st.tabs([f"이탈 · 경보 ({n_out + n_al})", f"규격 이탈 ({n_r3})", f"기준선 부족 ({len(short)})", "월별 · 규칙"])
    # 세 표 높이 = "auto"(2026-12-15 사용자 요청) — 숫자로 고정하면 전체화면(Fullscreen)에서도 그 높이에 머문다.
    # "auto" 는 평소 약 10줄(400px)에서 스크롤 · 전체화면에서는 화면 높이까지 커진다(Streamlit 1.64 실측).
    # 관리도 = 세 표 중 마지막에 누른 줄(탭이 열린 것은 코드가 알 수 없어 누른 순서로 가린다). 처음 = 이탈 · 경보 첫 줄.
    def _mark(src):
        st.session_state["spc_src"] = src
    picks = {}
    if tab_lot is not None:
        with tab_lot:
            _spc_lot_tab(spc, lrows, label, days, asof, picks, _mark)
    with tabs[0]:
        pm = spc.get("plant_month") if tab_lot is None else None
        mon = f"{asof:%Y-%m}"
        if days == "이번 달" and pm is not None and not pm.empty:
            pmm = pm[pm["달"] == mon].copy()
            if not pmm.empty:
                pmm["걸린 항목"] = pmm["걸린_항목"].map(lambda xs: " · ".join(xs))
                st.markdown(f"**제품 × 공장별 {label}** — 울린 의뢰 수(같은 의뢰가 이탈에도 울렸으면 이탈로만)")
                st.dataframe(pmm.sort_values(["이탈_의뢰", "경보_의뢰"], ascending=False)[["제품", "공장", "이탈_의뢰", "경보_의뢰", "걸린 항목"]]
                             .rename(columns={"이탈_의뢰": "이탈 의뢰", "경보_의뢰": "경보 의뢰"}),
                             hide_index=True, use_container_width=True, height="auto")
        if not cases:
            st.caption(f"{label} 이탈 · 경보가 없습니다.")
        else:
            rows_ = []
            for c in sorted(cases, key=lambda c: (c["등급"] != "이탈", c["처음_울림"])):
                for i, it in enumerate(c["항목"]):
                    sp = f"하 {it['하한']:g}" if it["방향"] == "하" and it["하한"] is not None else \
                         (f"상 {it['상한']:g}" if it["상한"] is not None else "")
                    rows_.append({"등급": c["등급"] if i == 0 else "", "처음 울림": c["처음_울림"] if i == 0 else "",
                                  "제품": c["제품"] if i == 0 else "", "공장": c["공장"] if i == 0 else "",
                                  "의뢰번호": c["의뢰번호"] if i == 0 else "",
                                  "로트번호": _lot_text(c.get("로트번호"), c.get("로트연결")) if i == 0 else "",
                                  "항목(방향)": f"{it['항목']}({it['방향']})" + ("" if it["등급"] == c["등급"] else f" — {it['등급']}"),
                                  "값": it["값"], "규격": sp, "_제품": c["제품"], "_공장": c["공장"], "_항목": it["항목"],
                                  "_day": it["대표일"], "_req": c["의뢰번호"], "_등급": c["등급"]})
            v = pd.DataFrame(rows_)
            cols = ["등급", "처음 울림", "제품", "공장", "의뢰번호"] + (["로트번호"] if any("로트번호" in c for c in cases) else []) \
                + ["항목(방향)", "값", "규격"]
            ev = st.dataframe(
                v[cols].style.apply(lambda r: [f"color: {SPC_COLORS.get(r['등급'], '')}; font-weight: 600"
                                               if c_ == "등급" else "" for c_ in cols], axis=1),
                hide_index=True, use_container_width=True, height="auto", key="spc_alarm_table",
                on_select=lambda: _mark("alarm"), selection_mode="single-row-required",
                column_config={"값": st.column_config.NumberColumn(format="%.3f")})
            rows = getattr(ev.selection, "rows", []) if ev else []
            r = v.iloc[rows[0] if rows and rows[0] < len(v) else 0]
            picks["alarm"] = {"제품": r["_제품"], "공장": r["_공장"], "항목": r["_항목"], "day": r["_day"],
                              "req": r["_req"], "label": f"{r['_등급']} {r['_req']} ({r['_day']})"}
            rt = S.get("이탈가능성_표", {}).get("이탈")
            st.caption("한 건 = 처음 울린 의뢰가 같은 항목 묶음(같은 재질 · 공장 · 항목 · 방향 7일 안 반복)을 합친 것 · 하나라도 이탈이면 이탈 · "
                       "「— 경보」 = 이탈 건 안의 경보 항목. "
                       + (f"지난 1년 이탈 등급이 울린 뒤 {P_LEAD(spc)}일 안에 같은 단위에서 다시 이탈한 비율 {rt[0]}%(근거 {rt[1]}). " if rt else "")
                       + "경보는 곧 이탈한다는 예측이 아니라 「평소와 다른 값 — 원인을 확인해 보세요」 알림입니다.")
    with tabs[1]:
        if r3_now.empty:
            st.caption(f"최근 {days}일 규격 이탈 의뢰가 없습니다.")
        else:
            v3 = r3_now.reset_index(drop=True)
            for c_ in ("값", "하한", "상한"):
                v3[c_] = pd.to_numeric(v3[c_], errors="coerce")   # 규격 빈칸이 「None」 글자로 보이지 않게
            st.caption("행 왼쪽을 클릭하면 아래 관리도가 그 재질 · 공장 · 항목으로 바뀝니다.")
            if "로트번호" in v3.columns:   # 예전 산출물(12-16 전)은 로트 칸이 없다 — 숨긴다
                v3["로트번호"] = [_lot_text(a, b) for a, b in zip(v3["로트번호"], v3.get("로트연결", [""] * len(v3)))]
            cols3 = ["day", "제품", "공장", "항목", "방향", "값", "하한", "상한", "의뢰번호"] + \
                (["로트번호"] if "로트번호" in v3.columns else []) + ["자재코드"]
            ev3 = st.dataframe(v3[cols3]
                               .rename(columns={"day": "검사일"}), hide_index=True, use_container_width=True,
                               height="auto", key="spc_r3_table",
                               on_select=lambda: _mark("r3"), selection_mode="single-row")
            rows = getattr(ev3.selection, "rows", []) if ev3 else []
            if rows and rows[0] < len(v3):
                r = v3.iloc[rows[0]]
                picks["r3"] = {"제품": r["제품"], "공장": r["공장"], "항목": r["항목"], "day": r["day"],
                               "req": r["의뢰번호"], "label": f"규격 이탈 {r['의뢰번호']} ({r['day']})"}
    with tabs[2]:
        st.caption("직전 365일 점이 20 보다 적어 감시하지 않는 단위 — 점이 차면 자동으로 감시를 시작합니다. "
                   "행 왼쪽을 클릭하면 아래에 그 단위의 점 · 규격이 그려집니다.")
        vs = short.sort_values(["제품", "공장", "항목"]).reset_index(drop=True)
        evs = st.dataframe(vs[["제품", "공장", "항목", "기준선_점수", "점수_전체", "마지막_점"]]
                           .rename(columns={"기준선_점수": "직전 365일 점", "점수_전체": "전체 점", "마지막_점": "마지막 점"}),
                           hide_index=True, use_container_width=True, height="auto", key="spc_short_table",
                           on_select=lambda: _mark("short"), selection_mode="single-row")
        rows = getattr(evs.selection, "rows", []) if evs else []
        if rows and rows[0] < len(vs):
            r = vs.iloc[rows[0]]
            picks["short"] = {"제품": r["제품"], "공장": r["공장"], "항목": r["항목"], "day": r["마지막_점"],
                              "req": None, "label": f"기준선 부족 · 마지막 점 {r['마지막_점']}"}
    with tabs[3]:
        P, sc = spc["params"], S.get("성적_2026", {})
        mt = spc.get("monthly")
        if mt is not None and not mt.empty:
            yr = asof.year if asof.month > 1 else asof.year - 1
            mm = mt[mt["달"].str.startswith(str(yr))].copy()
            mm["월"] = mm["달"].str[5:].astype(int).astype(str) + "월"
            if "로트_규격_이탈_로트" in mm.columns:   # 로트 중심(12-16 (나))
                st.markdown(f"**{yr}년 월별 실적 (로트)** — 규격 이탈 로트(그중 3σ 이탈) · 3σ 경보 로트 · 규격 이탈 의뢰 · 3σ 건")
                mm["규격 이탈 로트 (그중 3σ 이탈)"] = [f"{a} ({b})" for a, b in zip(mm["로트_규격_이탈_로트"], mm["로트_3σ_이탈_로트"])]
                mm["3σ 건 (이탈 · 경보)"] = [f"{a} · {b}" for a, b in zip(mm["이탈"], mm["경보"])]
                show = mm[["월", "규격 이탈 로트 (그중 3σ 이탈)", "로트_3σ_경보_로트", "규격이탈_의뢰", "3σ 건 (이탈 · 경보)"]] \
                    .rename(columns={"로트_3σ_경보_로트": "3σ 경보 로트", "규격이탈_의뢰": "규격 이탈 의뢰"})
                st.dataframe(show, hide_index=True, use_container_width=True, height="auto")
            else:
                st.markdown(f"**{yr}년 월별 실적** — 이탈 · 경보 = 건 수 · 규격 이탈 의뢰 = 의뢰번호 + 자재코드 하나 = 1")
                mm["규격 이탈 의뢰 (평균도 이탈 · 시료 하나만)"] = [f"{a} ({b} · {c})" for a, b, c in
                                                         zip(mm["규격이탈_의뢰"], mm["규격이탈_평균"], mm["규격이탈_시료만"])]
                show = mm[["월", "이탈", "경보", "규격 이탈 의뢰 (평균도 이탈 · 시료 하나만)"]]
                if asof.month == 1 and len(mm):
                    avg = pd.DataFrame([{"월": "월평균", "이탈": round(mm["이탈"].mean(), 1), "경보": round(mm["경보"].mean(), 1),
                                         "규격 이탈 의뢰 (평균도 이탈 · 시료 하나만)": f"{mm['규격이탈_의뢰'].mean():.1f}"}])
                    show = pd.concat([show, avg], ignore_index=True)
                st.dataframe(show, hide_index=True, use_container_width=True, height="auto")
        st.markdown(
            f"- **대상**: {' · '.join(P.get('대상_재질', []))} × 공장(미상 제외) × {' · '.join(P.get('항목', []))}\n"
            f"- **점** = 의뢰(의뢰번호 + 자재코드) 1건의 1·2차 평균 · **기준선** = 판정일 전 {P.get('기준선_일')}일 점의 평균 μ · "
            f"표준편차 σ(최소 {P.get('기준선_최소점')}점 — 모자라면 감시 안 함)\n"
            "- **이탈** = 울린 점의 1·2차 평균이 이미 규격 밖 — 바로 조치하세요\n"
            "- **경보** = 규격 안이지만 평소와 다른 값 — 이 제품을 확인해 보세요. 평소 흩어짐에 비춰 크게 벗어났거나(경보선 · 규격이 먼 쪽), "
            "규격이 가까운 쪽에서 규격까지 거리의 70% 를 지났을 때(주의선) 울립니다\n"
            f"- 같은 재질 · 공장 · 항목 · 방향에서 {P.get('묶음_일')}일 안 다시 울리면 한 묶음 · 처음 울린 의뢰가 같은 묶음은 한 건\n"
            f"- **2026 성적**: 규격 이탈 사건 {sc.get('R3_사건', 0)} 중 먼저 울림 {sc.get('조기', 0)} · 같은 날 {sc.get('동시', 0)} · "
            f"못 잡음 {sc.get('못잡음', 0)} (먼저 울림 = 그 사건 전 {P.get('성적_먼저울림_일', 42)}일 안)")
        if spc.get("verification"):
            ok = all(c[1] in ("PASS", "SKIP") for c in spc["verification"])
            st.caption(f"독립 재현 검증 {'전부 PASS' if ok else '실패 있음'} ({len(spc['verification'])}항목)")
    # 관리도 — 마지막에 누른 표의 줄(그 표에서 고른 것이 없으면 이탈 · 경보 줄), 둘 다 없으면 직접 고름
    src = st.session_state.get("spc_src", "lot" if tab_lot is not None else "alarm")
    pick = picks.get(src) or picks.get("lot") or picks.get("alarm")
    with st.expander("관리도", expanded=pick is not None):
        if pick is None:
            u = units[units["상태"] == "감시"]
            if u.empty:
                return
            c1, c2, c3 = st.columns(3)
            prod = c1.selectbox("재질", sorted(u["제품"].unique()), key="spc_p")
            plant = c2.selectbox("공장", sorted(u[u["제품"] == prod]["공장"].unique()), key="spc_pl")
            item = c3.selectbox("항목", sorted(u[(u["제품"] == prod) & (u["공장"] == plant)]["항목"].unique()), key="spc_i")
            pick = {"제품": prod, "공장": plant, "항목": item, "day": None, "req": None, "label": "직접 고름"}
        prod, plant, item = pick["제품"], pick["공장"], pick["항목"]
        if plant == "미상":
            # 공장 미상 시료는 감시 단위가 없다 — 같은 재질 · 항목의 다른 공장 관리도를 고르게 한다(고른 점 표시는 없음)
            others = sorted(units[(units["제품"] == prod) & (units["항목"] == item)]["공장"].unique())
            st.markdown(f"**{prod} · 공장 미상 · {item}** — {pick['label']}")
            st.caption("공장 미상 시료는 감시 단위가 없어 관리도가 없습니다(성형설비 · 로트 · 성형검사 의뢰 · 원 의뢰로 공장을 못 찾음). "
                       "같은 재질 · 항목의 다른 공장 관리도를 볼 수 있습니다.")
            if not others:
                return
            plant = st.selectbox("다른 공장 관리도 보기", others, key="spc_unknown_plant")
            st.markdown(f"**{prod} · {plant} · {item}**")
            _spc_chart(spc, prod, plant, item, mark_day=pick["day"])
            return
        st.markdown(f"**{prod} · {plant} · {item}** — {pick['label']}")
        ust = units[(units["제품"] == prod) & (units["공장"] == plant) & (units["항목"] == item)]["상태"]
        if not ust.empty and ust.iloc[0] == "기준선 부족":
            st.caption("기준선 부족 단위 — 지금은 직전 365일 점이 20 보다 적어 경보선 · 주의선이 없습니다"
                       "(예전에 기준선이 찼던 날은 그때의 선이 그려집니다). 점과 규격만 봅니다.")
        _spc_chart(spc, prod, plant, item, mark_day=pick["day"], mark_req=pick["req"])


# ================================================================ 대시보드
def render_dashboard():
    st.title("품질분석")
    st.caption("Overview")
    _spc_panel()          # 12-16 사용자 결정: 3σ 조기경보를 맨 위로(사이드바 필터와 무관)
    st.divider()
    kpi_row()             # 여기부터 사이드바 필터 적용
    st.divider()

    c_left, c_right = st.columns([3, 2])
    with c_left:
        st.markdown("#### 주요 품질 지표 &nbsp; <small>(기간 평균)</small>", unsafe_allow_html=True)
        m1, m2, m3, m4 = st.columns(4)
        for col, label, field in [(m1, "부피비중", "부피비중_평균"), (m2, "기공률", "기공률_평균"),
                                  (m3, "압축강도", "압축강도_평균"), (m4, "소지비중", "소지비중_평균")]:
            st_ = spec_text(f, field) if field in spec_fields(f, [field]) else None
            col.metric(label, f"{_fmt(_mean(field))}",
                       help=f"규격 {st_} (로트에 적용된 규격 · 괄호 = 로트 수)" if st_ else "규격 미확정")

    with c_right:
        st.markdown("#### 규격 적합 요약 &nbsp; <small>(핵심 최종 물성 3축 · G4 전수)</small>",
                    unsafe_allow_html=True)
        cj, cd, cverd = _spec_group_masks(f, CORE_FINAL_SPECS)
        nj = int(cj.sum())
        if nj == 0:
            st.caption("핵심 최종 규격 판정 대상이 없습니다 (필터 확인).")
        else:
            all_ok = int((cj & ~cd).sum())
            any_dev = int(cd.sum())
            dev_cnt = (cverd[cj] == "이탈").sum(axis=1)
            s1, s2 = st.columns(2)
            s1.metric("핵심 규격 동시 적합", f"{all_ok / nj * 100:.1f} %",
                      help=f"{all_ok:,} / {nj:,} lot · 부피비중·기공률·압축강도 모두 적합")
            s2.metric("1개+ 이탈 lot", f"{any_dev:,}",
                      help=f"판정 대상 {nj:,} 중 · 로트당 평균 이탈 지표 {dev_cnt.mean():.2f} 개")
            dev_df = cverd[cd]
            if not dev_df.empty:
                combos = dev_df.apply(
                    lambda r: " + ".join(_short(c) for c in dev_df.columns if r[c] == "이탈"),
                    axis=1)
                top = combos[combos != ""].value_counts().head(3)
                if not top.empty:
                    st.caption("**가장 흔한 이탈 조합:** "
                               + " · ".join(f"{k} ({v})" for k, v in top.items()))
            gr, gn = _spec_pass_ratio(f, GATE_SPECS)
            if gr is not None:
                st.caption(f"중간 관문(소지비중·입도) 통과: {gr:.1f} % / {gn:,} lot "
                           "— **최종 합격 판정 아님**")
        st.caption("지표별 부적합률·커버리지 → 관리자 메뉴 **규격 적합 분석** 맨 위 「규격 부적합 상세」.")

    # 품질 Trend 는 전체 폭 — 점 그래프에서 날짜축이 좁으면 점이 뭉친다(2026-11-05 사용자 요청)
    st.divider()
    _quality_trend()

    st.divider()

    # 변수 중요도(회귀 모델) 칸은 내렸다 — 모델 R² 가 낮아 순위를 믿기 어렵다(2026-12-14 사용자 결정). 코드 · 관리자 「모델 성능」 화면은 그대로
    # Heatmap | 혼련 대기시간 → 상대충진 나란히(2026-12-15 사용자 결정 · 1 : 1 · 높이 맞춤 — 히트맵 높이 = 칸 수 × 칸 크기 + 축 글자)
    h_col, w_col = st.columns(2, gap="large")
    hm_h = 420

    with h_col:
        st.markdown("#### 변수 상관관계 Heatmap")
        present = [c for c in QUALITY_VARS if c in f and f[c].notna().sum() >= 5]
        if len(present) >= 3:
            corr = f[present].corr(numeric_only=True)
            cm = corr.reset_index().melt("index", var_name="var2", value_name="corr")
            cm.columns = ["var1", "var2", "corr"]
            short = {c: c.replace("_평균", "").replace("_종합", "") for c in present}
            cm["var1"] = cm["var1"].map(short)
            cm["var2"] = cm["var2"].map(short)
            order = list(short.values())
            # 통계 분석 탭과 같은 처리 — Step 으로 정사각 셀 + 라벨 전부 표시.
            # 여기는 좁은 컬럼 안이라 셀 상한을 조금 낮춘다.
            cell = max(14, min(28, int(420 / len(order))))
            hm_h = cell * len(order) + 230   # 칸 + 아래 축 글자(세로) · 범례
            axis = alt.Axis(labelLimit=0, labelOverlap=False)
            st.altair_chart(
                alt.Chart(cm).mark_rect().encode(
                    x=alt.X("var1:N", title=None, sort=order, axis=axis),
                    y=alt.Y("var2:N", title=None, sort=order, axis=axis),
                    color=alt.Color("corr:Q", title="상관", scale=alt.Scale(scheme="redblue", domain=[-1, 1]),
                                    legend=alt.Legend(orient="bottom", direction="horizontal", gradientLength=200)),
                    tooltip=["var1", "var2", alt.Tooltip("corr:Q", format=".2f")],
                ).properties(width=alt.Step(cell), height=alt.Step(cell)), width="content",
            )
            st.caption(f"Pearson 상관 · 변수 {len(order)}개 · 전체 {len(f):,}행(형상 혼재). "
                       "형상별 크기 차이가 큰 변수는 **통계 분석** 화면에서 "
                       "'형상·설비 효과 제거'를 켜고 보세요.")
        else:
            st.caption("상관 분석에 필요한 변수 데이터가 부족합니다 (필터 확인).")

    with w_col:
        st.markdown("#### 혼련 대기시간 → 상대충진 &nbsp; <small>(FIFO 추정 · 타 단위)</small>",
                    unsafe_allow_html=True)
        _knead_wait_block("dash", compact=True, height=max(260, hm_h - 110))

    st.divider()
    # 「Lot별 품질 예측」 · 「조기 경보 · 관찰 목록」(ML) 칸은 내렸다(2026-12-14 사용자 결정) · 「최근 Lot 요약」 표도 내렸다
    # (2026-12-15 사용자 결정 — 같은 정보는 「Lot 조회」 화면). 관리자 화면 · 파이프라인 단계는 그대로.
    st.divider()
    with st.expander("데이터 · 검증 정보"):
        _verification_block()
    st.divider()
    __import__("recycle_ledger_view").render(embedded=True)   # 재생원료 수불(12-16 사용자 결정 · 안 A · 맨 끝)


# ================================================================ Lot 조회
def render_lot_query():
    st.title("Lot 조회")
    st.caption(f"필터 적용 대상 {len(f):,} 건 · 로트번호(문자열, 앞자리 0 보존)로 검색")

    c1, c2, c3 = st.columns([2, 1, 1])
    q = c1.text_input("로트번호 검색 (부분일치)", "").strip()
    shape_pick = c2.selectbox("Shape", ["(전체)"] + sorted(f["표준shape"].dropna().unique().tolist()))
    spec_pick = c3.selectbox(
        "사내 판정", ["(전체)", "적합", "이탈", "— (판정 불가)"],
        help="사내 판정 = 로트에 연결된 제품검사 시료 전체(고객제출 · TEST · 비고 · 연속추정)의 최종 규격(핵심 3축 + 보조 5개) 판정. "
             "자세한 뜻은 표의 '사내 판정' 열 도움말 참조.")

    cand = f
    if q:
        cand = cand[cand["로트번호"].astype(str).str.contains(q, case=False, na=False)]
    if shape_pick != "(전체)":
        cand = cand[cand["표준shape"] == shape_pick]

    # 규격 판정은 300건을 자르기 '전에' 한다. 뒤에 하면 상위 300건 안의 이탈만
    # 걸러져 전체 이탈 건을 놓친다.
    final_fields = CORE_FINAL_SPECS + AUX_FINAL_SPECS
    judged_all, defect_all, verd_all = _spec_group_masks(cand, final_fields)
    has_spec = bool(judged_all.any())
    if spec_pick != "(전체)" and has_spec:
        if spec_pick == "적합":
            cand = cand[judged_all & ~defect_all]
        elif spec_pick == "이탈":
            cand = cand[defect_all]
        else:
            cand = cand[~judged_all]
    elif spec_pick != "(전체)":
        st.caption("규격 판정 대상이 없어 판정 필터를 적용하지 않았습니다.")

    cand = cand.sort_values("_생산시각", ascending=False, na_position="last")

    st.markdown(f"**검색 결과 {len(cand):,} 건**")
    if cand.empty:
        st.info("조건에 맞는 Lot·shape 이 없습니다.")
        return

    top = cand.head(300)
    view = top[["로트번호", "제품", "표준shape", "배합", "연결상태", "데이터품질점수", "_생산시각"]].rename(
        columns={"표준shape": "Shape", "배합": "Recipe", "연결상태": "상태",
                 "데이터품질점수": "품질점수", "_생산시각": "생산시각"})

    # 최종 규격(핵심 3축 + 보조 5개) 중 하나라도 이탈하면 표시한다.
    # 판정은 _spec_group_masks 를 재사용한다 — 같은 기준을 두 번 구현하면 어긋난다.
    # 색칠 대신 텍스트로 둔 이유: st.dataframe 에 Styler 를 넣으면 열 정렬이 막힌다.
    cfg = {"품질점수": st.column_config.NumberColumn(format="%.1f")}
    if has_spec:
        judged, defect = judged_all.loc[top.index], defect_all.loc[top.index]
        n_dev = (verd_all.loc[top.index] == "이탈").sum(axis=1)
        view.insert(5, "사내 판정", [
            f"⚠ 이탈 {n}" if d else ("적합" if j else "—")
            for j, d, n in zip(judged, defect, n_dev)])
        cfg["사내 판정"] = st.column_config.TextColumn(
            "사내 판정",
            help="사내 판정 — 로트에 연결된 제품검사 시료 **전체**(고객제출 · TEST · 비고 로트 · 비고 의뢰번호 · 연속추정, 1차 부적합 포함)의 "
                 "최종 규격(핵심 3축: 부피비중·기공률·압축강도 + 보조: 열간곡강도·제품화학) 판정. 하나라도 이탈하면 '⚠ 이탈 N'(N=이탈 항목 수). "
                 "'적합'은 측정된 항목이 전부 규격 안이라는 뜻이고 전 항목을 검사했다는 뜻은 "
                 "아니다 — 보조 최종은 커버리지가 낮다. '—'는 판정할 값이 없는 경우.")
        if "고객판정_종합" in top.columns:
            view.insert(6, "고객사 판정", top["고객판정_종합"].map(
                lambda v: "⚠ 이탈" if v == "이탈" else "적합" if v == "적합" else "—").values)
            cfg["고객사 판정"] = st.column_config.TextColumn(
                "고객사 판정",
                help="고객사 제출용 판정 — 생산 LotNo 칸에 로트가 적힌 시료 중 TEST · 실로 TEST 가 아닌 시료만. "
                     "1차 부적합 뒤 재검사가 있으면 재검사 의뢰 결과로 판정(재검사 합격 = 합격 출고). "
                     "'—' = 고객제출 시료가 없는 로트. 이 시스템의 분석은 사내 판정을 쓴다.")
    elif multi_product:
        st.caption("제품을 여러 개 선택해 규격 판정 열을 표시하지 않습니다 "
                   "(제품별 규격이 달라 한 판정선에 섞지 않습니다).")

    # 표에서 행을 고르면 아래 상세가 그 Lot 으로 바뀐다. single-row-required 는
    # 항상 한 행이 선택된 상태를 유지하므로(없으면 첫 행) 상세가 비는 일이 없다.
    st.caption("행 왼쪽을 클릭하면 아래 상세가 그 Lot·shape 으로 바뀝니다.")
    ev = st.dataframe(view, hide_index=True, use_container_width=True, height=240,
                      column_config=cfg, key="lot_table",
                      on_select="rerun", selection_mode="single-row-required")
    if len(cand) > 300:
        st.caption("상위 300건만 표시. 검색어로 좁혀 주세요.")

    # 선택 행 → 상세. 필터를 바꿔 행 수가 줄면 이전 선택 번호가 범위를 넘을 수 있어
    # 그때는 첫 행으로 되돌린다.
    rows = getattr(ev.selection, "rows", []) if ev else []
    pos = rows[0] if rows and rows[0] < len(top) else 0
    row = top.iloc[pos]

    st.divider()
    # 로트번호는 11자(240507P0059)라 metric 칸에 넣으면 잘린다. 제목으로 올려 창 크기와
    # 무관하게 전부 보이게 한다.
    st.subheader(str(row["로트번호"]))
    h2, h3, h4, h5, h6, h7 = st.columns(6)
    h2.metric("제품", str(row["제품"]) if "제품" in row else "—")
    h3.metric("공장", str(row["공장"]) if "공장" in row and row["공장"] else "—")
    h4.metric("Shape", str(row["표준shape"]))
    h5.metric("배합", str(row["배합"]) or "—")
    h6.metric("연결상태", str(row["연결상태"]))
    h7.metric("데이터 품질 점수", _fmt(row["데이터품질점수"], 1))

    g1, g2, g3, g4 = (str(row[c]) for c in ["G1연결", "G2연결", "G3연결", "G4연결"])
    binder = str(row["바인더유형"]) if "바인더유형" in df.columns and row.get("바인더유형") else "—"
    st.caption(f"그룹 연결 — G1 {g1} · G2 {g2} · G3 {g3} · G4 {g4}  |  바인더유형: {binder}  |  "
               f"온·습도 출처: {row['온습도_출처']}  ·  미수집 변수: {row['미수집변수']}")

    # 규격 판정
    sv = []
    one = df.loc[[row.name]] if row.name in df.index else None
    cust_map = {"부피비중_평균": "부피비중", "기공률_평균": "기공률", "압축강도_평균": "압축강도",
                "열간곡강도_평균": "열간곡강도", "제품_MgO_평균": "MgO", "제품_TC_평균": "T.C",
                "제품_Al2O3_평균": "Al2O3", "제품_SiO2_평균": "SiO2"}
    for field in (spec_fields(one) if one is not None else []):
        v = row.get(field)
        lo_s, hi_s, src_s = lot_spec(one, field)
        lo_, hi_, src = _nz(lo_s.iloc[0]), _nz(hi_s.iloc[0]), src_s.iloc[0]
        if lo_ is None and hi_ is None:
            continue   # 이 로트에 적용된 규격이 없는 항목(검사 항목 아님 · 규격 미확정 · 규격혼재)
        # 물성 3개는 최악값으로 판정하고 실측 칸에 min~max 를 함께 보여준다.
        # 평균만 보이면 "4.0 인데 왜 이탈?" 처럼 판정 근거를 알 수 없다.
        cols = WORST_COLS.get(field)
        lo_v, hi_v = (row.get(cols[0]), row.get(cols[1])) if cols else (None, None)
        shown = (f"{_fmt_cell(field, v)} (최소 {_fmt_cell(field, lo_v)} ~ 최대 {_fmt_cell(field, hi_v)})"
                 if cols and pd.notna(lo_v) and pd.notna(hi_v) else _fmt_cell(field, v))
        rec = {"계층": SPEC_TIER.get(field, "기타"), "지표": field.replace("_평균", ""),
               "규격": f"{spec_label({'min': lo_, 'max': hi_})} {SPEC_UNITS.get(field, '')}".strip(),
               "규격출처": src, "실측": shown,
               "판정": lot_verdict(one, field).iloc[0], "판정근거": "최악값" if cols else "평균"}
        if field in cust_map and f"고객판정_{cust_map[field]}" in one.columns:
            cv = row.get(f"고객판정_{cust_map[field]}")
            rec["고객사 판정"] = cv if isinstance(cv, str) and cv else "—"
        sv.append(rec)
    if sv:
        st.markdown("#### 규격 판정")
        svd = pd.DataFrame(sv)
        svd["계층"] = pd.Categorical(svd["계층"], SPEC_TIER_ORDER, ordered=True)
        svd = svd.sort_values("계층")
        fin = svd[svd["계층"].isin(["핵심 최종", "보조 최종"])]
        fin_iss = int((fin["판정"] == "이탈").sum())
        gate_iss = int((svd[svd["계층"] == "중간 관문"]["판정"] == "이탈").sum())
        st.caption(f"최종 제품 규격 이탈 {fin_iss}건 · 중간 관문 이탈 {gate_iss}건 "
                   f"(판정 {int((svd['판정'] != '미상').sum())}건 / 규격 {len(sv)}개). "
                   "**판정 = 사내 판정**(이 로트에 연결된 제품검사 시료 전체). 중간 관문(소지비중·입도)은 최종 합격 판정이 아님. "
                   "물성 3개는 시료 중 최악값으로 판정합니다(MES 불량허용수 0). "
                   "규격 = 이 로트에 적용된 규격(규격출처: MES 규격행 = 그 로트 시료의 MES 규격 행 · quality_specs(임시) = 규격 행 없는 커밋본 시료 · "
                   "quality_specs = 소지비중 · 입도). 이 로트에 규격이 없는 항목은 표에 나오지 않습니다.")
        if "고객판정_종합" in df.columns:
            cj = row.get("고객판정_종합")
            if isinstance(cj, str) and cj:
                st.caption(f"**고객사 판정: {cj}** — 근거 의뢰 {row.get('고객판정_근거의뢰') or '—'}"
                           + (" · **재검사 판정**(1차 부적합 뒤 재검사 의뢰로 판정)" if row.get("고객판정_재검사") == "Y" else "")
                           + " · 고객제출 시료(생산 LotNo 칸 · TEST 제외)만 봅니다.")
            else:
                st.caption("고객사 판정: — (고객제출 시료 없음 — 생산 LotNo 칸에 이 로트가 적힌 TEST 외 시료가 없다)")

        def _highlight_deviation(row):
            style = "background-color: #FFF59D" if row["판정"] == "이탈" else ""
            return [style] * len(row)

        st.dataframe(svd.style.apply(_highlight_deviation, axis=1),
                     hide_index=True, use_container_width=True)
    elif not multi_product:
        st.markdown("#### 규격 판정")
        st.caption("이 로트에 적용된 규격이 없습니다 — 제품검사(G4) 시료가 연결되지 않았거나 이 재질의 규격이 미확정입니다.")

    for title, cols in LOT_GROUPS.items():
        present = [c for c in cols if c in df.columns]
        if not present:
            continue
        with st.expander(title, expanded=title.startswith(("성형 검사", "후공정"))):
            pairs = [{"항목": c, "값": _fmt_cell(c, row.get(c))} for c in present]
            half = (len(pairs) + 1) // 2
            cc1, cc2 = st.columns(2)
            cc1.dataframe(pd.DataFrame(pairs[:half]), hide_index=True, use_container_width=True)
            cc2.dataframe(pd.DataFrame(pairs[half:]), hide_index=True, use_container_width=True)

    _lot_predictions(row)


def _lot_predictions(row):
    mt = models.get("targets", {})
    if not mt:
        return
    lot, shape = str(row["로트번호"]), str(row["표준shape"])
    hits = []
    for tgt, tr in mt.items():
        if "skipped" in tr:
            continue
        for p in tr.get("predictions", []):
            if str(p[0]) == lot and str(p[1]) == shape:
                hits.append({"예측 항목": tgt.replace("_평균", ""), "측정값": p[2],
                             "예측값": p[3], "오차": p[4],
                             "구간(하한)": p[5], "구간(상한)": p[6]})
                break
    st.markdown("#### 이 Lot 의 모델 예측 (교차검증 OOF)")
    if hits:
        st.dataframe(pd.DataFrame(hits).round(3), hide_index=True, use_container_width=True)
        st.caption("이 Lot 이 학습셋에 포함된 경우에만 표시됩니다. 구간 = 예측 ± 1.96·RMSE (경험적).")
    else:
        st.caption("이 Lot·shape 는 모델 학습셋(COMPLETE 로트)에 포함되지 않아 예측 기록이 없습니다.")


# ================================================================ 데이터 관리
# ---------------------------------------------------------------- 제품검사 조회 (2026-11-30 ③ · 사용자 승인)
# MES 「제품 검사실적조회」 처럼 시료 1건 = 1행. 로트에 연결되지 않은 시료까지 모두 본다(로트 통계에는 빠지는 시료).
# 규격 · 판정은 파이프라인 산출물(product_inspection.json) 값 그대로 — 화면에서 다시 판정하지 않는다.
PI_TABLE_MAX = 2000  # 표에 그리는 최대 행 — 넘으면 최근 채취일 순으로 자르고 CSV 로 전체를 받게 한다(빨간 글자 서식이 행마다 든다)


def render_inspection_query():
    st.title("제품검사 조회")
    pi = _pi()
    if not pi:
        st.warning("현재 run 에 제품검사 시료 산출물(product_inspection/product_inspection.json)이 없습니다.")
        return
    inc_unk = st.checkbox(
        "공장 미상 시료 포함", value=False, key="pi_include_unknown",
        help="사이드바에서 공장을 골랐을 때 공장 「미상」 시료(성형설비 · 연결 로트 둘 다 없음)도 함께 봅니다. "
             "미상 시료는 어느 공장인지 근거가 없고, 파일 이름이 B7 이어도 B5 · B6 시료가 섞여 있습니다. "
             "공장을 비우면 이 체크와 관계없이 모두 보입니다. (기본 꺼짐 — 사용자 결정 2026-12-01)")
    s, notes = _pi_view(include_unknown=inc_unk)
    scope = pi.get("scope", {})
    st.caption(f"제품검사 시료 1건(의뢰번호 + 자재코드 + 검사차수) = 1행 · 전체 {scope.get('시료', len(pi['samples'])):,}건 중 "
               f"사이드바 필터(제품 · 공장 · 기간=채취일 · Shape) 적용 {len(s):,}건 · "
               "로트에 연결되지 않은 시료도 모두 포함합니다.")
    for nt in notes:
        st.caption(nt)

    tab_q, tab_s = st.tabs(["시료 조회", "시료 통계"])
    with tab_s:
        _render_sample_stats(s)
    with tab_q:
        _render_sample_query(pi, s)


def _render_sample_query(pi, s):
    c1, c2, c3, c4 = st.columns([2.2, 1, 1, 1])
    q = c1.text_input("검색 (의뢰번호 · 로트번호 · 자재코드 · 원본 LotNo, 부분일치)", "").strip()
    only_dev = c2.checkbox("규격 이탈만", value=False, help="측정 항목 중 하나라도 그 시료 규격 밖인 시료(이탈항목수 ≥ 1).")
    only_unl = c3.checkbox("로트 미연결만", value=False,
                           help="원본 LotNo · 비고 로트번호 · 비고 의뢰번호 어느 것으로도 로트를 찾지 못한 시료 — 로트 통계에 빠진다.")
    only_ng = c4.checkbox("불합격만", value=False, help="MES 평가 = 불합격 인 시료(원본 기록 그대로).")
    if q:
        hit = pd.Series(False, index=s.index)
        for c in ("의뢰번호", "로트번호", "자재코드", "원본LotNo"):
            hit |= s[c].astype(str).str.contains(q, case=False, regex=False, na=False)
        s = s[hit]
    if only_dev:
        s = s[pd.to_numeric(s["이탈항목수"], errors="coerce").fillna(0) > 0]
    if only_unl:
        s = s[s["로트연결"] == "미연결"]
    if only_ng:
        s = s[s["평가"] == "불합격"]
    s = s.sort_values(["채취일", "의뢰번호", "검사차수"], ascending=[False, False, True], na_position="last")

    n = len(s)
    dev = pd.to_numeric(s["이탈항목수"], errors="coerce").fillna(0) > 0
    unl = s["로트연결"] == "미연결"
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("시료", f"{n:,}")
    m2.metric("규격 이탈 시료", f"{int(dev.sum()):,}", help="항목 하나라도 이탈. 규격 · 판정은 시료마다 그 시료에 적용된 규격 기준.")
    m3.metric("로트 미연결", f"{int(unl.sum()):,}")
    m4.metric("이탈 중 미연결", f"{int((dev & unl).sum()):,}", help="로트 통계(대시보드 · 규격 적합 분석)에는 나오지 않는 이탈 시료.")
    m5.metric("MES 불합격", f"{int((s['평가'] == '불합격').sum()):,}",
              help="MES 평가 칸 그대로. 규격 이탈과 1:1 이 아니다(재검사 · 의뢰검사 등).")
    if n == 0:
        st.info("조건에 맞는 시료가 없습니다.")
        return

    # 항목별 요약 — 측정 · 이탈 · 규격없음 건수(판정 값 그대로 센다)
    items = [it for it in INSPECTION_ITEMS if f"{it}_판정" in s.columns and s[it].notna().any()]
    summ = []
    for it in items:
        vc = s[f"{it}_판정"].value_counts()
        meas = int(s[it].notna().sum())
        k = int(vc.get("이탈", 0))
        summ.append({"항목": it, "측정": meas, "적합": int(vc.get("적합", 0)), "이탈": k,
                     "이탈률(측정 대비)": f"{k / meas * 100:.1f} %" if meas else "—",
                     "규격없음(측정됨)": int((s[it].notna() & (s[f"{it}_판정"] == "규격없음")).sum()),
                     "이탈 중 미연결": int(((s[f"{it}_판정"] == "이탈") & unl).sum())})
    with st.expander("항목별 요약", expanded=True):
        st.dataframe(pd.DataFrame(summ), hide_index=True, use_container_width=True)
        st.caption("규격없음(측정됨) = 값은 있는데 그 시료에 규격이 없는 경우(예: F.C 는 새 재질 규격에서 뺐다 — 기록만). "
                   "판정 기준: 측정값 < 하한 또는 > 상한 → 이탈(산출물 값 그대로).")

    # 고객제출(12-01 사용자 지시 — C단계는 이 열만) = 생산 LotNo 칸에 로트가 적힌 시료 중 TEST · 실로 TEST 아님. 산출물 값 그대로.
    base_cols = ["채취일", "의뢰번호", "자재코드", "제품", "표준shape", "검사차수", "공장", "로트번호", "로트연결",
                 "고객제출", "평가", "검사유형", "이탈항목"]
    base_cols = [c for c in base_cols if c in s.columns]
    view = s[base_cols + items].copy()
    view["로트번호"] = view["로트번호"].where(view["로트연결"] != "미연결", "(미연결)")
    view["채취일"] = view["채취일"].dt.strftime("%Y-%m-%d %H:%M")
    shown = view.head(PI_TABLE_MAX)
    verd = s.loc[shown.index, [f"{it}_판정" for it in items]]

    def _style(frame):
        out = pd.DataFrame("", index=frame.index, columns=frame.columns)
        for it in items:
            out.loc[verd[f"{it}_판정"] == "이탈", it] = f"color: {SPEC_RED}; font-weight: 700"
        un_mask = frame["로트연결"] == "미연결"
        out.loc[un_mask, "로트번호"] = "color: #8a8a8a; font-style: italic"
        out.loc[un_mask, "로트연결"] = "background-color: #FFF3E0"
        out.loc[frame["평가"] == "불합격", "평가"] = f"color: {SPEC_RED}"
        return out

    sty = shown.style.apply(_style, axis=None).format({it: "{:g}" for it in items}, na_rep="")
    st.dataframe(sty, hide_index=True, use_container_width=True, height=460)
    st.caption(f"**빨간 글자 = 그 시료 규격을 벗어난 값** · 로트번호 「(미연결)」 = 로트를 찾지 못한 시료(주황 칸) · "
               "고객제출 「Y」 = 생산 LotNo 칸에 로트가 적힌 시료 중 TEST · 실로 TEST 가 아닌 것(고객사 판정 대상) · "
               f"채취일 최근 순" + (f" · 표는 {PI_TABLE_MAX:,}행까지만 — 전체 {n:,}행은 CSV 로 받으세요." if n > PI_TABLE_MAX else ""))

    # CSV — 규격 하한 · 상한 · 판정까지 시료 행 그대로(원본 값 · 빈칸 보존)
    csv_cols = (["의뢰번호", "자재코드", "제품", "표준shape", "검사차수", "고객사", "배합명", "원본LotNo", "로트번호", "로트연결", "고객제출",
                 "성형설비", "공장", "의뢰일시", "채취일", "검사일", "평가", "검사유형", "재검사", "비고", "판정근거", "이탈항목", "이탈항목수"]
                + [c for it in INSPECTION_ITEMS for c in (it, f"{it}_하한", f"{it}_상한", f"{it}_판정")] + ["원본파일", "원본행"])
    csv = s[[c for c in csv_cols if c in s.columns]].to_csv(index=False).encode("utf-8-sig")
    st.download_button(f"CSV 내려받기 ({n:,}행 · 규격 하한/상한/판정 포함)", csv,
                       file_name="제품검사_조회.csv", mime="text/csv")

    # 규격 이력 — 재질 · 항목별 (하한, 상한) 구간(MES 규격 행). 기간 중 규격 변경을 여기서 본다.
    sh = pi.get("spec_history")
    if sh is not None and not sh.empty:
        prods = sorted(s["제품"].dropna().unique().tolist())
        shp = sh[sh["제품"].isin(prods)]
        with st.expander(f"규격 이력 (MES 규격 행 · {len(shp):,}구간 · 선택 재질)"):
            if shp.empty:
                st.caption("선택한 재질에 MES 규격 행이 없습니다 — 커밋본 시료는 quality_specs(임시) 규격으로 판정합니다"
                           "(2023-08~2026-07 검사 All 수령 전).")
            else:
                st.dataframe(shp, hide_index=True, use_container_width=True)
            st.caption("같은 재질 · 항목에서 (하한, 상한)이 바뀌면 구간이 나뉜다. 판정근거 「quality_specs(임시)」 시료의 규격은 이 표에 없다.")
    with st.expander("조회 규칙"):
        rules = pi.get("rules", [])
        if rules:
            st.dataframe(pd.DataFrame(rules, columns=pi.get("rule_headers", ["구분", "적용기준"])),
                         hide_index=True, use_container_width=True)
        src_cnt = s["판정근거"].value_counts().to_dict()
        st.caption("판정근거(현재 조회): " + " · ".join(f"{k} {v:,}" for k, v in src_cnt.items()))



def _sample_position(memo):
    """비고 → 채취 부위(가동 · 비가동 · 중간 · 잔바리 · 그 밖 · 비고 없음). 낱말이 둘 이상이면 「그 밖」.
    「비가동」 안의 「가동」은 가동으로 세지 않는다. 원본 비고는 바꾸지 않는다(표시용 분류)."""
    t = str(memo or "").strip()
    if not t or t.lower() == "nan":
        return "비고 없음"
    hits = [k for k, pat in (("비가동", r"비가동"), ("가동", r"(?<!비)가동"), ("중간", r"중간"), ("잔바리", r"잔바리"))
            if re.search(pat, t)]
    return hits[0] if len(hits) == 1 else "그 밖"


SAMPLE_STAT_BASES = {"연결 여부": "_연결여부", "채취 부위": "_채취부위", "검사유형": "검사유형", "공장": "공장"}


def _render_sample_stats(s):
    st.info("**시료 단위 통계** — 제품검사 시료 1건을 1개로 센다. 로트 통계(대시보드 · 규격 적합 분석 · 통계 분석)와 다르다: "
            "시료가 많이 찍힌 로트가 크게 반영되고, 로트에 연결되지 않은 시료도 들어간다. "
            "검사 관행(연결 · 채취 부위 · 검사유형) 진단용이며 공정 조건 상관 · 모델에는 쓰지 않는다.")
    if s.empty:
        st.info("조건에 맞는 시료가 없습니다.")
        return
    s = s.copy()
    s["_연결여부"] = s["로트연결"].map(lambda v: "미연결" if v == "미연결" else ("로트 제외(LotNo비정형)" if v == "LotNo비정형" else "연결"))
    s["_채취부위"] = s["비고"].map(_sample_position)
    items = [it for it in INSPECTION_ITEMS if f"{it}_판정" in s.columns and s[it].notna().any()]
    c1, c2 = st.columns([1, 2])
    base = c1.radio("나누는 기준", list(SAMPLE_STAT_BASES), horizontal=False, key="pi_stat_base")
    core = [it for it in ("기공률", "부피비중", "압축강도") if it in items]
    sel = c2.multiselect("항목", items, default=core or items[:3], key="pi_stat_items")
    col = SAMPLE_STAT_BASES[base]
    grp = s[col].fillna("(빈칸)").replace("", "(빈칸)")

    dev_any = pd.to_numeric(s["이탈항목수"], errors="coerce").fillna(0) > 0
    head = (pd.DataFrame({"g": grp, "dev": dev_any}).groupby("g")
            .agg(시료=("dev", "size"), 이탈시료=("dev", "sum")).sort_values("시료", ascending=False))
    head["이탈시료율"] = (head["이탈시료"] / head["시료"] * 100).map(lambda v: f"{v:.1f} %")
    head = head.reset_index().rename(columns={"g": base})
    st.markdown(f"**{base}별 시료 수 · 이탈 시료**(항목 하나라도 그 시료 규격 밖)")
    st.dataframe(head, hide_index=True, use_container_width=True)

    out = []
    for it in sel:
        v = pd.to_numeric(s[it], errors="coerce")
        jd = s[f"{it}_판정"]
        for g, idx in grp.groupby(grp).groups.items():
            vv = v.loc[idx].dropna()
            j = jd.loc[idx]
            judged = int(j.isin(["적합", "이탈"]).sum())
            k = int((j == "이탈").sum())
            out.append({base: g, "항목": it, "n": int(len(vv)),
                        "평균": round(vv.mean(), 4) if len(vv) else None,
                        "표준편차": round(vv.std(ddof=1), 4) if len(vv) > 1 else None,
                        "이탈": k, "이탈률(판정 대비)": f"{k / judged * 100:.1f} %" if judged else "—",
                        "규격없음(측정됨)": int((v.loc[idx].notna() & (j == "규격없음")).sum())})
    if out:
        st.markdown(f"**{base} × 항목별 n · 평균 · 표준편차 · 이탈률**")
        st.dataframe(pd.DataFrame(out), hide_index=True, use_container_width=True)
    st.caption("n = 측정값이 있는 시료 · 표준편차 = 표본 표준편차(n−1) · 이탈률 = 이탈 ÷ (적합 + 이탈) — 규격없음 시료는 분모에서 뺀다. "
               "판정 · 규격은 산출물 값 그대로(시료마다 그 시료에 적용된 규격). "
               "채취 부위 = 비고 글자 분류(가동 · 비가동 · 중간 · 잔바리 — 둘 이상이거나 해당 없으면 「그 밖」, 비고 빈칸은 「비고 없음」). "
               "공장 「미상」 = 성형설비 · 연결 로트 둘 다 없는 시료(어느 공장인지 근거 없음).")


def render_data_mgmt():
    st.title("데이터 관리")
    sc = meta["scope"]
    st.caption(f"통합 Dataset · {len(df):,} 행 × {len(meta['headers'])} 열 · grain = 로트+제품+표준shape")

    a, b, c, d = st.columns(4)
    a.metric("전체 Lot·shape", sc.get("universe_keys", len(df)))
    b.metric("COMPLETE", sc.get("연결상태", {}).get("COMPLETE", "—"))
    c.metric("소지비중 있음", sc.get("소지비중_있음", "—"))
    d.metric("최종품질(G4) 있음", sc.get("최종품질_있음", "—"))

    st.divider()
    left, right = st.columns(2)
    with left:
        st.markdown("#### 그룹 연결 커버리지")
        cov = []
        for g in ["G1연결", "G2연결", "G3연결", "G4연결"]:
            y = int((df[g].astype(str).str.upper() == "Y").sum())
            cov.append({"그룹": g.replace("연결", ""), "연결(Y)": y, "비율(%)": round(y / len(df) * 100, 1)})
        st.dataframe(pd.DataFrame(cov), hide_index=True, use_container_width=True)
        st.markdown("#### 연결상태 분포")
        stt = sc.get("연결상태", {})
        st.dataframe(pd.DataFrame([{"상태": k, "건수": v, "비율(%)": round(v / len(df) * 100, 1)}
                                   for k, v in stt.items()]), hide_index=True, use_container_width=True)
    with right:
        st.markdown("#### 온·습도 출처 분포")
        wsrc = sc.get("온습도출처", {})
        st.dataframe(pd.DataFrame([{"출처": k, "건수": v, "비율(%)": round(v / len(df) * 100, 1)}
                                   for k, v in wsrc.items()]), hide_index=True, use_container_width=True)
        st.caption("기상청_성형시각 = 성형 시각의 기상청 포항(138) 값 · 기상청_G3채취 = 성형 시각이 없어 성형검사 채취 시각 값 · "
                   "MISSING = 둘 다 없음. 공장 실측 온·습도는 쓰지 않는다(검사 파일 기록률 낮고 이상치 — 2026-11-25)")
        st.markdown("#### 미수집 가설 변수")
        st.dataframe(pd.DataFrame(meta["uncollected"], columns=meta["uncollected_headers"]),
                     hide_index=True, use_container_width=True)

    st.divider()
    st.markdown("#### 컬럼별 결측 현황")
    info = []
    for col in df.columns:
        if col.startswith("_"):
            continue
        nonnull = int(df[col].notna().sum() - (df[col] == "").sum() if df[col].dtype == object else df[col].notna().sum())
        kind = "datetime" if col in DT else ("numeric" if col in NUMERIC else "text")
        info.append({"컬럼": col, "유형": kind, "유효": nonnull,
                     "결측": len(df) - nonnull, "유효율(%)": round(nonnull / len(df) * 100, 1)})
    idf = pd.DataFrame(info)
    only_missing = st.checkbox("결측 있는 컬럼만", value=False)
    st.dataframe(idf[idf["결측"] > 0] if only_missing else idf,
                 hide_index=True, use_container_width=True, height=360)

    st.divider()
    st.markdown("#### 통합 Dataset 검증 결과")
    st.dataframe(pd.DataFrame(meta["verification"], columns=meta["verification_headers"]),
                 hide_index=True, use_container_width=True)
    st.markdown("#### 집계 기준")
    st.dataframe(pd.DataFrame(meta["rules"], columns=meta["rule_headers"]),
                 hide_index=True, use_container_width=True)


# ================================================================ 통계 분석
# 평균과 동일 경향(최소·최대)이거나 품질과 무관한 순수 건수·행수·설비수·그룹수 계열은
# 변수 선택 목록에서 제외한다(이 화면에만 적용, meta["numeric_cols"] 자체는 유지).
STATS_EXCLUDE = {
    # 평균과 동일 경향 → 최소/최대 제거, 평균만 유지
    "소지비중_최소", "소지비중_최대",
    "부피비중_최소", "부피비중_최대",
    "기공률_최소", "기공률_최대",
    "압축강도_최소", "압축강도_최대",
    # 품질과 무관한 순수 건수/행수/설비수/그룹수
    "연결그룹수", "G1혼련설비수", "G1원본행수",
    "G2전체행수", "G2통계사용행수", "전체0행수",
    "G3검사행수", "G3합격건수", "G3불합격건수",
    "G4검사행수", "G4합격건수", "G4불합격건수", "G4재검사건수",
    "제품화학_유효행수",
    "혼련입도_검사행수", "혼련입도_불합격건수",
}


def render_stats():
    st.title("통계 분석")
    st.caption("기술 통계(분포·요약·상관·그룹 비교)만 제공합니다. "
               "상관 Heatmap 은 대시보드와 동일한 이미 검증된 계산입니다.")

    num_cols = [c for c in meta["numeric_cols"]
                if c in f.columns and f[c].notna().sum() >= 3 and c not in STATS_EXCLUDE]
    if not num_cols:
        st.info("필터 결과에 통계 낼 수치 데이터가 없습니다.")
        return

    st.markdown("#### 요약 통계")
    default_sel = [c for c in ["소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균",
                               "혼련물온도_평균", "성형시간_평균", "공장온도_종합"] if c in num_cols]
    sel = st.multiselect("변수 선택", num_cols, default=default_sel or num_cols[:6])
    if sel:
        desc = f[sel].describe().T.rename(columns={
            "count": "유효수", "mean": "평균", "std": "표준편차", "min": "최소",
            "25%": "P25", "50%": "중앙값", "75%": "P75", "max": "최대"})
        st.dataframe(desc.round(3), use_container_width=True)

    st.divider()
    d1, d2 = st.columns(2)
    with d1:
        st.markdown("#### 단일 변수 분포")
        hv = st.selectbox("변수", num_cols, key="hist_var")
        vals = f[[hv]].dropna()
        if not vals.empty:
            st.altair_chart(
                alt.Chart(vals).mark_bar().encode(
                    x=alt.X(f"{hv}:Q", bin=alt.Bin(maxbins=30), title=hv),
                    y=alt.Y("count()", title="건수"),
                ).properties(height=260), use_container_width=True)
            st.caption(f"n={len(vals)} · 평균 {vals[hv].mean():.3g} · 중앙값 {vals[hv].median():.3g} "
                       f"· 표준편차 {vals[hv].std():.3g}")
    with d2:
        st.markdown("#### 두 변수 산점도")
        xv = st.selectbox("X 축", num_cols, key="sx",
                          index=num_cols.index("혼련물온도_평균") if "혼련물온도_평균" in num_cols else 0)
        yv = st.selectbox("Y 축", num_cols, key="sy",
                          index=num_cols.index("소지비중_평균") if "소지비중_평균" in num_cols else min(1, len(num_cols) - 1))
        cv = st.selectbox("색 구분", ["(없음)", "제품", "공장", "연결상태", "표준shape", "배합", "바인더유형"], key="sc")
        sub = f[[xv, yv] + ([] if cv == "(없음)" else [cv])].dropna()
        if not sub.empty:
            enc = dict(x=alt.X(f"{xv}:Q", scale=alt.Scale(zero=False)),
                       y=alt.Y(f"{yv}:Q", scale=alt.Scale(zero=False)))
            if cv != "(없음)":
                enc["color"] = alt.Color(f"{cv}:N", title=cv)
            st.altair_chart(alt.Chart(sub).mark_circle(opacity=0.5).encode(**enc).properties(height=260),
                            use_container_width=True)
            if len(sub) >= 3:
                line = f"Pearson r = {sub[xv].corr(sub[yv]):.3f} · n={len(sub)}"
                if xv != yv:
                    dv, n_used, n_grp = _group_demean(f[[xv, yv] + GROUP_KEYS].dropna(
                        subset=[xv, yv]), [xv, yv])
                    if len(dv) >= 30:
                        line += (f"  |  공장·형상·설비 효과 제거 r = {dv[xv].corr(dv[yv]):.3f}"
                                 f" (n={n_used:,}, 그룹 {n_grp})")
                st.caption(line)

    st.divider()
    st.markdown("#### 변수 상관관계 Heatmap")
    present = [c for c in QUALITY_VARS if c in num_cols and f[c].notna().sum() >= 5]
    corr_sel = st.multiselect("상관 변수", num_cols, default=present)
    present = [c for c in corr_sel if f[c].notna().sum() >= 5]
    demean = st.checkbox(
        "공장·형상·설비 효과 제거 (그룹 내 편차 기준)", value=False, key="corr_demean",
        help="끄면 전체 로트를 그대로 비교합니다. 충진깊이·소지부피처럼 형상에 따라 크게 "
             "다른 값은 '무엇을 만들었는지'가 상관을 만들어 부호까지 뒤집힐 수 있습니다. "
             f"켜면 같은 공장·형상·설비(로트 {MIN_GROUP_N}건 이상) 안에서의 편차로 계산해 "
             "공정 변동끼리의 관계만 봅니다.")
    if len(present) >= 3:
        if demean:
            src, n_used, n_grp = _group_demean(f, present)
            note = f"공장·형상·설비 효과 제거 · {n_used:,}행 / 그룹 {n_grp}개"
        else:
            src, note = f[present], f"전체 {len(f):,}행 (공장·형상 혼재)"
        corr = src[present].corr(numeric_only=True)
        cm = corr.reset_index().melt("index", var_name="var2", value_name="corr")
        cm.columns = ["var1", "var2", "corr"]
        short = {c: c.replace("_평균", "").replace("_종합", "") for c in present}
        cm["var1"] = cm["var1"].map(short)
        cm["var2"] = cm["var2"].map(short)
        order = list(short.values())
        # 셀을 정사각으로: alt.Step 으로 '한 칸' 크기를 직접 지정한다.
        # width/height 에 px 를 주면 그건 플롯 영역 크기여서 축 라벨·범례가 차지하는
        # 공간만큼 셀 비율이 틀어진다. Step 은 칸 크기를 고정하므로 항상 정사각이다.
        cell = max(18, min(40, int(720 / len(order))))
        axis = alt.Axis(labelLimit=0, labelOverlap=False)
        st.altair_chart(
            alt.Chart(cm).mark_rect().encode(
                x=alt.X("var1:N", title=None, sort=order, axis=axis),
                y=alt.Y("var2:N", title=None, sort=order, axis=axis),
                color=alt.Color("corr:Q", scale=alt.Scale(scheme="redblue", domain=[-1, 1])),
                tooltip=["var1", "var2", alt.Tooltip("corr:Q", format=".2f")],
            ).properties(width=alt.Step(cell), height=alt.Step(cell)), width="content")
        st.caption(f"Pearson 상관 · 변수 {len(order)}개 · {note}. 값이 5개 미만인 변수는 제외.")
        if not demean:
            st.caption("⚠ 공장(B5·B6·B7)·형상이 섞여 있습니다. 충진깊이처럼 형상별 차이가 큰 변수, "
                       "소지비중처럼 공장별 적합률이 갈리는 변수는 위 체크박스를 켜거나 "
                       "사이드바에서 공장·Shape 을 좁혀 보세요.")
    else:
        st.caption("상관 분석에 필요한 변수 데이터가 부족합니다.")

    st.divider()
    st.markdown("#### 혼련 대기시간 → 상대충진 &nbsp; <small>(FIFO 추정 · 타 단위 별도 산출물)</small>",
                unsafe_allow_html=True)
    _knead_wait_block("stat")

    st.divider()
    st.markdown("#### 그룹별 비교")
    g1, g2, g3, g4 = st.columns([2, 2, 1.4, 1])
    by = g1.selectbox("그룹 기준", [c for c in ["제품", "공장", "배합", "바인더유형", "표준shape", "성형기(G2)"] if c in f.columns], key="gb_by")
    metric = g2.selectbox("지표", [c for c in num_cols], key="gb_metric",
                          index=num_cols.index("소지비중_평균") if "소지비중_평균" in num_cols else 0)
    order_by = g3.selectbox("정렬", ["평균 높은 순", "평균 낮은 순", "건수 많은 순"], key="gb_order",
                            help="표시할 상위 그룹을 고르는 기준입니다. "
                                 "'건수 많은 순' 은 표본이 충분한 그룹부터 봅니다.")
    min_n = int(g4.number_input("최소 건수", 1, 50, 3, key="gb_minn",
                                help="로트가 이보다 적은 그룹은 평균이 불안정해 제외합니다."))
    grp = (f.dropna(subset=[metric]).groupby(by)[metric]
           .agg(["count", "mean", "std", "min", "median", "max"]).reset_index()
           .rename(columns={"count": "건수", "mean": "평균", "std": "표준편차",
                            "min": "최소", "median": "중앙값", "max": "최대"}))
    total_groups = len(grp)
    grp = grp[grp["건수"] >= min_n]
    # 그룹이 많으면(표준shape 90개·배합 41개) 한 화면에 다 그리면 라벨이 겹친다.
    # 상위 GROUP_TOP_N 개만 그리고, 아래 표에는 전체를 남긴다.
    if order_by == "건수 많은 순":
        ranked = grp.sort_values("건수", ascending=False)
    else:
        ranked = grp.sort_values("평균", ascending=(order_by == "평균 낮은 순"))
    shown = ranked.head(GROUP_TOP_N)
    if not shown.empty:
        st.altair_chart(
            alt.Chart(shown).mark_bar().encode(
                x=alt.X("평균:Q", title=f"{metric} 평균"),
                y=alt.Y(f"{by}:N", title=None,
                        sort=shown[by].astype(str).tolist(),
                        axis=alt.Axis(labelLimit=0, labelOverlap=False)),
                tooltip=[by, "건수", alt.Tooltip("평균:Q", format=".3g"),
                         alt.Tooltip("표준편차:Q", format=".3g")],
            ).properties(height=max(160, 28 * len(shown))), use_container_width=True)
        note = f"{by} {total_groups}개 중 건수 {min_n} 이상 {len(grp)}개"
        if len(grp) > len(shown):
            note += f", 그중 {order_by} 상위 {len(shown)}개만 표시"
        st.caption(note + ". 아래 표는 조건을 만족한 전체 그룹입니다. "
                          f"특정 {by} 를 보려면 사이드바 필터에서 고르세요.")
        st.dataframe(ranked.round(3), hide_index=True, use_container_width=True)
    else:
        st.caption(f"건수 {min_n} 이상인 {by} 그룹이 없습니다. 최소 건수를 낮춰 보세요.")


# ================================================================ 모델 성능
def render_model_perf():
    st.title("모델 성능")
    st.warning(MODEL_REFERENCE_NOTE, icon="⚠️")
    if not models.get("targets"):
        st.info("모델 결과가 없습니다. `python run_pipeline.py` (scikit-learn 설치 필요) 를 실행하세요.")
        return

    m1, m2, m3 = st.columns(3)
    m1.metric("모델 버전", models.get("model_version", "—"))
    m2.metric("생성 시각", str(models.get("generated_at", "—"))[:16])
    m3.metric("random_state", models.get("random_state", "—"))
    cvcfg = models.get("cv", {})
    cv_text = cvcfg if isinstance(cvcfg, str) else f"KFold {cvcfg.get('folds', cvcfg.get('n_splits', 5))}"
    st.caption(f"교차검증: {cv_text}")
    st.caption("알고리즘 후보: " + ", ".join(models.get("algorithm_pool", [])) + " · "
               + models.get("select_criterion", "각 target 별 CV R² 최고 모델 선택"))

    st.warning("**회귀 예측은 현재 데이터로 신뢰 어렵습니다.** 확장창 홀드아웃(과거로 학습 → 여러 미래 구간 테스트) "
               "R² 가 0.05 이하면 미래 예측력이 평균 찍기 수준(`generalizes=false`). "
               "이 회귀식 기반 자동 최적화(Step 5)는 하지 않으며, 대신 대시보드에 **조기 경보(분류)** 를 둡니다.")

    tabs = st.tabs([t.replace("_평균", "") for t in models["targets"]])
    for tab, (tgt, tr) in zip(tabs, models["targets"].items()):
        with tab:
            if "skipped" in tr:
                st.warning(tr["skipped"])
                continue
            st.markdown(f"**{tr.get('label', tgt)}** · n_train = {tr['n_train']} · "
                        f"학습기간 {tr.get('date_range', ['—', '—'])[0][:10]} ~ {tr.get('date_range', ['—', '—'])[1][:10]}")

            gen = tr.get("generalizes")
            if gen is False:
                st.error("⚠ `generalizes=false` — 미래 시점 예측력 없음 (확장창 홀드아웃 R² ≤ 0.05)")
            elif gen is True:
                st.success("`generalizes=true` — 확장창 홀드아웃 R² > 0.05 (약하게 양수, 제한적 참고)")

            cv, ho = tr["cv"], (tr.get("holdout") or {})
            exp_r2 = ho.get("holdout_expanding_R2", ho.get("R2"))
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("CV R²", f"{cv['R2']:.3f}", help=f"±{cv.get('R2_std', float('nan')):.3f}")
            c2.metric("CV MAE", f"{cv['MAE']:.3g}")
            c3.metric("CV RMSE", f"{cv['RMSE']:.3g}")
            c4.metric("확장창 홀드아웃 R²", f"{exp_r2:.3f}" if exp_r2 is not None else "—",
                      help=f"폴드별 {ho.get('holdout_expanding_folds')}" if ho.get("holdout_expanding_folds") else
                           "단일 20% 분할 R²")
            c5.metric("단일20% 홀드 R²", f"{ho.get('R2', float('nan')):.3f}" if ho.get("R2") is not None else "—",
                      help=f"n_test {ho.get('n_test', '—')} — 시점 우연에 좌우, 참고용")

            st.markdown("모델 비교 (CV ↔ 확장창 홀드아웃)")
            mc = pd.DataFrame(tr["model_comparison"])
            ren = {"model": "모델", "R2": "CV R²", "R2_std": "CV R²(std)",
                   "CV_R2": "CV R²", "CV_MAE": "CV MAE", "CV_R2_std": "CV R²(std)",
                   "홀드아웃_R2": "확장창 홀드 R²", "홀드아웃_MAE": "확장창 홀드 MAE"}
            st.dataframe(mc.rename(columns=ren).round(4), hide_index=True, use_container_width=True)
            st.caption(f"선택 모델: **{tr['best_model']}** ({tr.get('best_select_by', 'CV R² 최고')})  ·  "
                       f"입력 변수 {len(tr['features_numeric'])}개 + 범주형 {tr.get('features_categorical', [])}")

            ic1, ic2 = st.columns(2)
            with ic1:
                st.markdown("변수 중요도 (permutation)")
                st.caption(MAT_PROXY_NOTE)
                imp = pd.DataFrame(tr["feature_importance"], columns=["변수", "중요도", "std"])
                imp["변수"] = imp["변수"].str.replace("_평균", "").str.replace("_종합", "")
                st.altair_chart(
                    alt.Chart(imp).mark_bar().encode(
                        x=alt.X("중요도:Q"),
                        y=alt.Y("변수:N", title=None, sort="-x",
                                axis=alt.Axis(labelLimit=0, labelOverlap=False)),
                        tooltip=["변수", alt.Tooltip("중요도:Q", format=".4f")],
                    ).properties(height=max(200, 26 * len(imp))), use_container_width=True)
            with ic2:
                st.markdown("측정값 vs 예측값 (OOF)")
                pdf = pd.DataFrame(tr["predictions"],
                                   columns=["로트번호", "shape", "측정값", "예측값", "오차", "구간하한", "구간상한"])
                base = alt.Chart(pdf).encode(
                    x=alt.X("측정값:Q", scale=alt.Scale(zero=False)),
                    y=alt.Y("예측값:Q", scale=alt.Scale(zero=False)))
                diag = alt.Chart(pd.DataFrame({"측정값": [pdf["측정값"].min(), pdf["측정값"].max()]})).transform_calculate(
                    예측값="datum.측정값").mark_line(color="#888", strokeDash=[4, 4]).encode(x="측정값:Q", y="예측값:Q")
                st.altair_chart((base.mark_circle(opacity=0.5) + diag).properties(height=260),
                                use_container_width=True)
                st.altair_chart(
                    alt.Chart(pdf).mark_bar().encode(
                        x=alt.X("오차:Q", bin=alt.Bin(maxbins=30), title="오차 (측정−예측)"),
                        y=alt.Y("count()", title="건수")).properties(height=140),
                    use_container_width=True)

    st.divider()
    st.markdown("#### 모델 검증 결과")
    if models.get("verification"):
        st.dataframe(pd.DataFrame(models["verification"],
                                  columns=models.get("verification_headers", ["검증항목", "결과", "상세"])),
                     hide_index=True, use_container_width=True)
    if models.get("notes"):
        st.caption("모델 노트: " + " / ".join(models["notes"]))


# ================================================================ 시스템 관리
def render_system():
    st.title("시스템 관리")
    paths = run_paths()
    cfg = manifest.get("config", {})

    a, b, c = st.columns(3)
    a.metric("파이프라인 실행", str(manifest.get("run_at", "—"))[:16])
    b.metric("Python", manifest.get("python", "—"))
    steps = manifest.get("steps", [])
    npass = sum(1 for s in steps if s.get("status") in ("PASS", "OK"))
    c.metric("검증 단계", f"{npass} / {len(steps)} PASS")

    st.caption(f"플랫폼: {manifest.get('platform', '—')}  ·  설정 파일: {manifest.get('config_path', '—')}")

    st.divider()
    st.markdown("#### 원본 파일 해시 상태")
    hr = manifest.get("sources", {}).get("hash_report", {})
    hs1, hs2, hs3, hs4 = st.columns(4)
    hs1.metric("일치", len(hr.get("matched", [])))
    hs2.metric("변경", len(hr.get("changed", [])))
    hs3.metric("신규", len(hr.get("new", [])))
    hs4.metric("누락", len(hr.get("missing", [])))
    if hr.get("changed") or hr.get("missing"):
        st.error(f"변경: {hr.get('changed')}  ·  누락: {hr.get('missing')} "
                 "— CLAUDE.md 규칙상 원본이 바뀌면 분석을 중단하고 확인이 필요합니다.")
    hashes = read_source_hashes()
    if hashes:
        matched = set(hr.get("matched", []))
        rows = [{"파일": h["file"],
                 "상태": "일치" if h["file"] in matched else "확인",
                 "SHA-256 (앞 16자)": h["sha256"][:16] + "…"} for h in hashes]
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("SOURCE_HASHES.sha256 (기준 해시) 와 실행 시점 원본을 비교한 결과입니다. 원본 파일 자체는 열지 않습니다.")

    st.divider()
    st.markdown("#### 파이프라인 단계")
    srows = []
    for s in steps:
        detail = str(s.get("detail", ""))
        srows.append({"단계": s.get("name"), "상태": s.get("status"),
                      "요약": detail[:160] + ("…" if len(detail) > 160 else "")})
    st.dataframe(pd.DataFrame(srows), hide_index=True, use_container_width=True, height=420)
    if manifest.get("warnings"):
        st.markdown("**경고**")
        for w in manifest["warnings"]:
            st.write("- ", w)

    st.divider()
    st.markdown("#### 설정 (config.json)")
    cc1, cc2 = st.columns(2)
    cc1.json({"period": cfg.get("period"), "product_filter": cfg.get("product_filter"),
              "dataset_grain": cfg.get("dataset_grain"), "weather_station": cfg.get("weather_station")})
    cc2.json(cfg.get("sources", {}))

    st.markdown("#### 산출물 경로")
    st.dataframe(pd.DataFrame([{"항목": k, "경로": v or "—"} for k, v in paths.items()]),
                 hide_index=True, use_container_width=True)
    st.caption("모든 산출물은 프로젝트 폴더 안에만 저장됩니다. 외부 전송·Git 커밋 없음. "
               "원본 갱신 시: `rebaseline_hashes.py` → `run_pipeline.py --allow-source-change`.")

    st.divider()
    st.markdown("#### 접속 기록 &nbsp; <small>(2026-11-23 부터)</small>", unsafe_allow_html=True)
    alog = access_log.load_log() if CURRENT_USER.get("관리자") else access_log.load_log().iloc[0:0]
    if not CURRENT_USER.get("관리자"):
        st.caption("접속 기록은 관리자만 볼 수 있습니다(관리자 메뉴).")
    elif alog.empty:
        st.caption("아직 기록이 없습니다.")
    else:
        by_ip, by_menu = access_log.summarize(alog)
        m1, m2, m3 = st.columns(3)
        m1.metric("접속 IP", f"{by_ip['IP'].nunique():,}")
        m2.metric("방문(세션)", f"{alog['세션'].nunique():,}")
        m3.metric("메뉴 조회", f"{len(alog):,}")
        l1, l2 = st.columns([3, 2])
        l1.markdown("**IP 별**")
        l1.dataframe(by_ip, hide_index=True, use_container_width=True)
        l2.markdown("**메뉴별 조회수**")
        l2.dataframe(by_menu, hide_index=True, use_container_width=True)
        with st.expander("최근 기록 200건"):
            st.dataframe(alog.iloc[::-1].head(200), hide_index=True, use_container_width=True)
    st.caption(f"기록 파일: `{access_log.LOG_PATH}` (Git 커밋 제외). 방문 = 브라우저 세션 1개 "
               "(새로고침하면 새 세션). 이 PC 에서 연 접속은 `localhost` 로 적힌다.")


# ================================================================ 공통 검증 블록
def _verification_block():
    sc = meta["scope"]
    cc1, cc2, cc3 = st.columns(3)
    cc1.metric("전체 로트+shape", sc.get("universe_keys"))
    cc2.metric("소지비중 있는 행", sc.get("소지비중_있음"))
    cc3.metric("최종품질 있는 행", sc.get("최종품질_있음"))
    st.write("**연결상태**", sc.get("연결상태"))
    st.write("**온·습도 출처**", sc.get("온습도출처"),
             "— 기상청_성형시각: 성형 시각 기상청 포항 값, 기상청_G3채취: 성형검사 채취 시각 값, MISSING: 둘 다 없음")
    if meta["verification"]:
        st.markdown("**통합 Dataset 검증**")
        st.dataframe(pd.DataFrame(meta["verification"], columns=meta["verification_headers"]),
                     hide_index=True, use_container_width=True)
    if models.get("verification"):
        st.markdown("**예측 모델 검증**")
        st.dataframe(pd.DataFrame(models["verification"],
                                  columns=models.get("verification_headers", ["검증항목", "결과", "상세"])),
                     hide_index=True, use_container_width=True)
        st.caption("모델 노트: " + " / ".join(models.get("notes", [])))
    st.markdown("**통합 Dataset 집계 기준**")
    st.dataframe(pd.DataFrame(meta["rules"], columns=meta["rule_headers"]),
                 hide_index=True, use_container_width=True)


# ================================================================ 불량 원인 분석
#
# 최종 합격/불합격 = G4 후공정(제품) 검사만. 그 이전 규격(소지비중=G3 성형검사,
# 혼련물 입도, 원료 CFMG)은 최종 제품이 규격을 맞추도록 관리하는 "중간 관문"이며
# 그 자체는 불량 정의가 아니다 — 중간 관문 이탈은 최종 불량의 원인·예보 변수로만 쓴다.
# 규격 3계층 상수(CORE_FINAL_SPECS / AUX_FINAL_SPECS / GATE_SPECS)는 파일 상단 정의.

CAUSE_VARS = {
    "중간 검수 결과 (관문)": [
        "소지비중_평균", "소지비중_규격이탈",
        "입도_2.80mm_규격이탈", "입도_1.00mm_규격이탈", "입도_0.300mm_규격이탈",
    ],
    "혼련 (G1)": [
        "혼련물온도_평균", "총혼련시간_평균초", "Mixer모터전류_평균", "바인더온도_평균",
        "바인더온도2_평균", "바인더온도12_평균",
        "원료투입_소요시간_평균", "액상투입_소요시간_평균",
    ],
    "성형 (G2)": [
        "고압측정_평균", "진공도_평균", "성형치수_평균", "충진깊이_평균", "충진비율",
        "성형시간_평균", "NG구분기록률", "전체0행수", "소지부피_평균",
    ],
    "혼련물 입도 (PSD)": [
        "혼련입도_3.35mm이상_평균", "혼련입도_2.80mm이상_평균", "혼련입도_1.00mm이상_평균",
        "혼련입도_0.300mm이하_평균", "혼련입도_0.075mm이하_평균",
    ],
    # 원료는 시간창 추정 연결이라 화학성분은 시기와 강하게 교락한다
    # (Fe2O3 ↔ 시간 r=-0.80, 통제 후 소멸). 물성만 남긴다 — 통제 후에도 효과가 남는다.
    "원료 (CFMG · BOM 가중 · 추정 연결)": [
        "원료_부피비중_가중", "원료_기공율_가중", "원료_흡수율_가중",
    ],
    "건조로": [
        "건조로_TI01_평균", "건조로_TI02_평균", "건조로_TI03_평균", "건조로_TI04_평균",
        "건조로_TI05_평균", "건조로_TI06_평균", "건조로_피크_평균", "건조로_전체_평균",
    ],
    "공장 환경 / 기상": [
        "공장온도_종합", "공장습도_종합", "성형_기온_평균", "성형_습도_평균",
        "성형_이슬점_평균", "혼련_기온_평균", "혼련_습도_평균",
    ],
}
ALL_CAUSE_VARS = [c for group in CAUSE_VARS.values() for c in group]


def _short(c):
    if c in BINDER_LABELS:
        return BINDER_LABELS[c]
    return (str(c).replace("_평균", "").replace("혼련입도_", "입도 ")
            .replace("_종합", "").replace("_가중", "(원료)"))


def _col0(frame, name):
    """수치 컬럼을 0 결측으로 가져온다 (없으면 전부 0)."""
    if name in frame.columns:
        return pd.to_numeric(frame[name], errors="coerce").fillna(0)
    return pd.Series(0.0, index=frame.index)


def _g4_eval_masks(frame):
    """① 원본 G4 후공정 검사 평가 기준 (판정가능, 불합격) 마스크. G3 평가는 최종 아님."""
    judged = _col0(frame, "G4검사행수") > 0
    defect = (_col0(frame, "G4불합격건수") > 0) & judged
    return judged, defect


def _spec_group_masks(frame, fields):
    """지정한 규격 묶음의 ② 재계산 (판정가능, 이탈, 판정표) 반환.

    물성 3개는 최악값으로 판정한다(MES 표본 2개·불량허용 0). 평균으로 판정하면
    2개 중 하나만 벗어난 로트를 놓친다.
    """
    cols = spec_fields(frame, fields)
    if not cols:
        empty = pd.Series(False, index=frame.index)
        return empty, empty, pd.DataFrame(index=frame.index)
    verd = pd.DataFrame({c: lot_verdict(frame, c) for c in cols}, index=frame.index)
    judged = (verd != "미상").any(axis=1)
    defect = (verd == "이탈").any(axis=1) & judged
    return judged, defect, verd


def _gate_flag(frame, field):
    """중간 관문 규격 이탈 여부 → 1.0(이탈) / 0.0(적합) / NaN(값없음)."""
    if field not in spec_fields(frame, [field]):
        return pd.Series(float("nan"), index=frame.index)
    return lot_verdict(frame, field).map({"이탈": 1.0, "적합": 0.0})


def _smd_table(frame, ok_mask, bad_mask, cols, min_n=5):
    """적합·불량 두 그룹의 변수별 요약 + 표준화 평균차 d (|d| 내림차순)."""
    a, b = frame[ok_mask], frame[bad_mask]
    rows = []
    for c in cols:
        if c not in frame.columns:
            continue
        av, bv = a[c].dropna(), b[c].dropna()
        if len(av) < min_n or len(bv) < min_n:
            continue
        na, nb = len(av), len(bv)
        va, vb = av.var(ddof=1), bv.var(ddof=1)
        pooled = (((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)) ** 0.5
        d = (bv.mean() - av.mean()) / pooled if pooled and pooled == pooled and pooled > 0 else float("nan")
        rows.append({
            "변수": c, "적합 n": na, "적합 평균": av.mean(), "적합 중앙값": av.median(),
            "불량 n": nb, "불량 평균": bv.mean(), "불량 중앙값": bv.median(),
            "표준화 평균차 d": d,
        })
    t = pd.DataFrame(rows)
    if not t.empty:
        t = (t.assign(_abs=t["표준화 평균차 d"].abs())
             .sort_values("_abs", ascending=False).drop(columns="_abs"))
    return t


def _spec_break_rows(frame, fields, tier):
    rows = []
    for field_ in spec_fields(frame, fields):
        vd = lot_verdict(frame, field_)
        judged = vd != "미상"
        n = int(judged.sum())
        if not n:
            continue
        dev = int((vd == "이탈").sum())
        lo, hi, _src = lot_spec(frame.loc[judged], field_)
        u_m, o_m = _out_of_spec(frame.loc[judged, field_], lo, hi)
        under, over = int(u_m.sum()), int(o_m.sum())
        rows.append({"계층": tier, "지표": _short(field_), "규격": spec_text(frame.loc[judged], field_, with_unit=False),
                     "판정대상": n, "이탈": dev, "이탈률(%)": round(dev / n * 100, 1),
                     "하한미달": under, "상한초과": over})
    return rows


SPEC_MARGIN_ORDER = ["안정", "경계 주의", "이탈"]
SPEC_MARGIN_COLOR = {"안정": "#2f9e44", "경계 주의": "#f08c00", "이탈": "#e03131"}


def _spec_margin_class(values, sp, tau):
    """규격 여유 3분류. 반환 (분류 Series, 정규화여유 Series, 참조폭).

    양측 규격: 가까운 쪽 한계까지 거리 / 규격폭.
    편측 규격: (중앙값 − 한계) 를 참조폭으로 사용.
    정규화여유 < τ → '경계 주의', 규격 밖 → '이탈', 그 외 '안정'.
    """
    v = pd.to_numeric(values, errors="coerce").dropna()
    lo, hi = sp.get("min"), sp.get("max")
    med = float(v.median()) if len(v) else float("nan")
    if len(v) == 0:
        return pd.Series(dtype=object), pd.Series(dtype=float), None
    if lo is not None and hi is not None:
        ref = hi - lo
        m = (pd.concat([v - lo, hi - v], axis=1).min(axis=1) / ref
             if ref > 0 else pd.Series(float("nan"), index=v.index))
    elif lo is not None:
        ref = med - lo
        m = (v - lo) / ref if ref and ref > 0 else pd.Series(float("nan"), index=v.index)
    elif hi is not None:
        ref = hi - med
        m = (hi - v) / ref if ref and ref > 0 else pd.Series(float("nan"), index=v.index)
    else:
        return pd.Series("미상", index=v.index), pd.Series(float("nan"), index=v.index), None
    dev = pd.Series(False, index=v.index)
    if lo is not None:
        dev = dev | (v < lo)
    if hi is not None:
        dev = dev | (v > hi)
    cls = pd.Series("안정", index=v.index)
    cls[m < tau] = "경계 주의"
    cls[dev] = "이탈"
    return cls, m, ref


def _spec_nonconform_detail():
    """규격 부적합 상세(로트 판정 · 3계층) — 12-17 사용자 결정으로 「품질분석」에서 관리자 「규격 적합 분석」 맨 위로 옮김."""
    cj, cd, cverd = _spec_group_masks(f, CORE_FINAL_SPECS)
    st.markdown("#### 규격 부적합 상세 &nbsp; <small>(로트 판정 · 3계층)</small>",
                unsafe_allow_html=True)
    _rows = _spec_conformance_rows(f)
    if not _rows:
        st.caption("규격 판정할 데이터가 없습니다 (필터 확인).")
    else:
        ct = pd.DataFrame(_rows)
        ct["계층"] = pd.Categorical(ct["계층"], SPEC_TIER_ORDER, ordered=True)
        tier_scope = st.radio("계층", ["전체"] + SPEC_TIER_ORDER, horizontal=True, index=1,   # 기본 = 핵심 최종(12-17 — 관문 막대 오해 줄임)
                              key="spec_tier_scope", label_visibility="collapsed")
        scoped = ct if tier_scope == "전체" else ct[ct["계층"] == tier_scope]
        if scoped.empty:
            st.caption(f"'{tier_scope}' 계층에 판정 데이터가 없습니다.")
        else:
            view = scoped.sort_values("부적합률(%)", ascending=False).reset_index(drop=True)
            view = view.assign(
                표본군=view["판정대상"].map(lambda x: "저표본" if x < LOW_N else "표본충분"),
                라벨=view.apply(lambda r: f"{r['부적합률(%)']:.1f}% · n={int(r['판정대상']):,}", axis=1),
            )
            yenc = alt.Y("지표:N", title=None, sort=view["지표"].tolist(),
                        axis=alt.Axis(labelLimit=0, labelFontSize=11))
            xenc = alt.X("부적합률(%):Q", title="부적합률(%)", scale=alt.Scale(domain=[0, 112]),
                        axis=alt.Axis(values=[0, 20, 40, 60, 80, 100]))
            bars = alt.Chart(view).mark_bar().encode(
                x=xenc, y=yenc,
                color=alt.Color("계층:N", scale=alt.Scale(domain=SPEC_TIER_ORDER,
                                range=SPEC_TIER_COLOR), title=None),
                opacity=alt.Opacity("표본군:N", scale=alt.Scale(domain=["표본충분", "저표본"],
                                    range=[1.0, 0.4]), legend=alt.Legend(title=None)),
                tooltip=["계층", "지표", "규격", "부적합률(%)", "부적합 건수",
                         "판정대상", "커버리지(%)", "적합률 하한(%)"])
            labels = alt.Chart(view).mark_text(align="left", baseline="middle", dx=4, fontSize=11,
                                               color="#444").encode(x=xenc, y=yenc, text="라벨:N")
            st.altair_chart((bars + labels).properties(height=max(160, 30 * len(view))),
                            use_container_width=True)
            st.caption(f"막대 = 부적합률(%), 값이 큰 순 정렬 · 막대 끝 라벨 = 부적합률 · 판정대상(n) · "
                       f"흐린 막대 = 판정대상 {LOW_N}건 미만(저표본, 참고용) · "
                       "**중간 관문 이탈은 불량이 아니라 관문 이탈.**")

            disp = (scoped.sort_values(["계층", "_순서"])
                    [["계층", "지표", "규격", "중앙값", "부적합률(%)", "부적합 건수",
                      "하한미달", "상한초과", "판정대상", "판정제외", "커버리지(%)",
                      "적합률 하한(%)", "저표본"]])
            st.dataframe(disp, hide_index=True, use_container_width=True,
                         column_config={
                             "적합률 하한(%)": st.column_config.NumberColumn(
                                 "적합률 하한(%)", help="Wilson 95% 하한 (근사) — 표본이 적을수록 낮아짐"),
                             "저표본": st.column_config.CheckboxColumn(
                                 "저표본", help=f"판정대상 < {LOW_N}")})

            g4j, g4d = _g4_eval_masks(f)
            both = g4j & cj
            if bool(both.any()):
                disagree = int((both & (g4d != cd)).sum())
                st.caption(f"**'부적합' 기준** = 로트 판정(Dataset 판정 열 — 로트에 적용된 규격 · 물성 3개 최악값) 이탈. 원본 G4 평가와 "
                           f"엇갈리는 로트 **{disagree:,}** 개 (양쪽 판정 가능 {int(both.sum()):,} 중) "
                           "— 상세는 **불량 원인 분석** 화면.")
        if SPEC_DOC.get("pending"):
            st.caption("규격 미확정(pending) — 판정 제외: " + _md_safe(" / ".join(SPEC_DOC["pending"])))
        st.caption("**핵심 최종** = G4 물성(전수) · **보조 최종** = 열간곡강도·제품화학(커버리지 낮음) · "
                   "**중간 관문** = 소지비중·입도(최종 판정 아님).")


def render_spec_analysis():
    st.title("규격 적합 분석")
    st.caption("로트 판정(Dataset 판정 열 — 로트마다 적용된 규격) 기준. 맨 위 '규격 부적합 상세'(지표별 부적합률 · 커버리지) 다음에 "
               "규격 경계 여유·분포·그룹 분해·시간 추세를 다룬다. 기술통계이며 관리도(SPC)가 아니다.")
    _spec_nonconform_detail()   # 12-17 사용자 결정 — 품질분석 첫 화면에서 옮겨 옴
    st.divider()

    all_specs = [c for c in spec_fields(f) if f[c].notna().sum() > 0]
    if not all_specs:
        if multi_product:
            st.warning(f"**제품 {len(sel_products)}개를 동시에 선택해** 적합 분석을 하지 않습니다.\n\n"
                       "제품별 규격이 서로 달라 한 판정선에 섞으면 적합률이 뜻을 잃습니다. "
                       "사이드바에서 제품을 하나만 선택해 주세요.", icon="⚠️")
        elif pending_note:
            st.warning(f"**{sel_product} 규격이 확정되지 않아** 적합 분석을 하지 않습니다.\n\n"
                       f"{pending_note}", icon="⚠️")
        else:
            st.info("규격 판정할 데이터가 없습니다 (필터 확인).")
        return

    # ── 1. 규격 경계 여유 (안정 / 경계 주의 / 이탈)
    st.markdown("#### 규격 경계 여유 &nbsp; <small>(안정 · 경계 주의 · 이탈)</small>",
                unsafe_allow_html=True)
    cc1, cc2 = st.columns([3, 2])
    tier_pick = cc1.multiselect("계층", SPEC_TIER_ORDER, default=SPEC_TIER_ORDER, key="sa_tier")
    tau = cc2.slider("경계 주의 임계값 τ", 0.05, 0.40, 0.15, 0.05,
                     help="양측 규격: 규격폭의 τ 이내 → 경계 주의. "
                          "편측 규격: (중앙값−한계)의 τ 이내 → 경계 주의. "
                          "표시용 파라미터이며 확정 판정이 아니다.")
    fields = sorted((c for c in all_specs if SPEC_TIER.get(c) in tier_pick),
                    key=lambda c: SPEC_ORDER.get(c, 99))

    mrows, stack = [], []
    multi_spec = []
    for c in fields:
        sp = spec_mode(f, c)
        if sp and sp["n_kinds"] > 1:
            multi_spec.append(f"{_short(c)}({spec_text(f, c, with_unit=False)})")
        cls, marg, ref = _spec_margin_class(f[c], sp or {}, tau)
        n = len(cls)
        if n == 0:
            continue
        cnt = cls.value_counts()
        mgood = marg[cls != "이탈"].dropna()  # 여유 통계는 규격 내(안정+경계) 로트만
        for k in SPEC_MARGIN_ORDER:
            stack.append({"지표": _short(c), "_순서": SPEC_ORDER.get(c, 99), "분류": k,
                          "건수": int(cnt.get(k, 0)), "비율(%)": round(cnt.get(k, 0) / n * 100, 1)})
        mrows.append({
            "계층": SPEC_TIER.get(c, "기타"), "지표": _short(c), "규격": spec_label(sp),
            "안정(%)": round(cnt.get("안정", 0) / n * 100, 1),
            "경계 주의(%)": round(cnt.get("경계 주의", 0) / n * 100, 1),
            "이탈(%)": round(cnt.get("이탈", 0) / n * 100, 1),
            "평균 여유": round(float(mgood.mean()), 3) if len(mgood) else None,
            "최소 여유": round(float(mgood.min()), 3) if len(mgood) else None,
            "n": n,
            "비고": "참조폭 ≤ 0 — 경계 분류 불가" if (ref is not None and ref <= 0) else "",
        })
    if stack:
        sdf = pd.DataFrame(stack).sort_values("_순서")
        order = sdf["지표"].drop_duplicates().tolist()
        st.altair_chart(
            alt.Chart(sdf).mark_bar().encode(
                x=alt.X("비율(%):Q", stack="normalize", title="비율"),
                y=alt.Y("지표:N", sort=order, title=None,
                        axis=alt.Axis(labelLimit=0, labelFontSize=11)),
                color=alt.Color("분류:N", sort=SPEC_MARGIN_ORDER, title=None,
                                scale=alt.Scale(domain=SPEC_MARGIN_ORDER,
                                                range=[SPEC_MARGIN_COLOR[k] for k in SPEC_MARGIN_ORDER])),
                order=alt.Order("분류:N", sort="ascending"),
                tooltip=["지표", "분류", "건수", "비율(%)"],
            ).properties(height=max(160, 34 * len(order))), use_container_width=True)
        st.dataframe(pd.DataFrame(mrows), hide_index=True, use_container_width=True)
        st.caption(f"τ={tau:.2f} · **여유** = 규격 경계까지의 정규화 거리(0 = 경계, 1 = 참조폭만큼 이격), "
                   "규격 내(안정+경계) 로트만 집계. "
                   "양측 규격은 가까운 쪽 한계, 편측 규격은 (중앙값−한계) 기준. "
                   "**표시용 파라미터이며 확정 판정이 아니다.** 압축강도 단위 미확정(kgf/cm² 추정).")
        if multi_spec:
            st.caption("⚠ 필터 안 로트에 규격이 여러 가지인 지표는 **가장 많이 적용된 규격**으로 여유를 계산했습니다: "
                       + " / ".join(multi_spec) + ". 이탈 판정 자체는 아래 분포 · 그룹 · 추세 모두 로트별 규격 기준입니다.")
    else:
        st.caption("선택한 계층에 판정 데이터가 없습니다.")

    st.divider()

    # ── 2. 선택 지표 분포 + 규격선
    st.markdown("#### 지표 분포 · 규격선", unsafe_allow_html=True)
    di1, di2 = st.columns([2, 3])
    field = di1.selectbox("지표", all_specs, format_func=_short, key="sa_dist_field")
    grp = di2.selectbox("그룹별 분포 (박스플롯)", ["없음", "제품", "배합", "표준shape", "생산월"],
                        key="sa_dist_grp")
    sp = spec_mode(f, field) or {}
    lo, hi = sp.get("min"), sp.get("max")
    vmask = pd.to_numeric(f[field], errors="coerce").notna()
    keep_cols = [c for c in ["로트번호", "제품", "표준shape", "배합", "_월"] if c in f.columns]
    dd = f.loc[vmask, keep_cols].copy()
    dd["값"] = pd.to_numeric(f.loc[vmask, field], errors="coerce").values
    dd["판정"] = lot_verdict(f.loc[vmask], field).values
    n = len(dd)
    if n == 0:
        st.caption("선택 지표에 데이터가 없습니다.")
    else:
        dev = int((dd["판정"] == "이탈").sum())
        hist = alt.Chart(dd).mark_bar(opacity=0.85).encode(
            x=alt.X("값:Q", bin=alt.Bin(maxbins=40), title=_short(field)),
            y=alt.Y("count():Q", title="로트 수"),
            color=alt.Color("판정:N", title=None, scale=alt.Scale(
                domain=["적합", "이탈", "미상"], range=["#4c78a8", "#e03131", "#adb5bd"])),
            tooltip=[alt.Tooltip("count():Q", title="로트 수"), "판정"],
        )
        layers = [hist]
        spec_pts = [(x, lab) for x, lab in [(lo, "하한"), (hi, "상한")] if x is not None]
        if spec_pts:
            layers.append(alt.Chart(pd.DataFrame([{"값": x, "종류": lab} for x, lab in spec_pts]))
                          .mark_rule(color="#e03131", strokeDash=[6, 3], size=2)
                          .encode(x=alt.X("값:Q", title=_short(field)),
                                  tooltip=["종류", alt.Tooltip("값:Q", format=".4g")]))
        layers.append(alt.Chart(pd.DataFrame(
            [{"값": float(dd["값"].mean()), "종류": "평균"},
             {"값": float(dd["값"].median()), "종류": "중앙값"}]))
            .mark_rule(strokeDash=[2, 2], size=1.5).encode(
                x=alt.X("값:Q", title=_short(field)),
                tooltip=["종류", alt.Tooltip("값:Q", format=".4g")],
                color=alt.Color("종류:N", title=None, scale=alt.Scale(
                    domain=["평균", "중앙값"], range=["#2f9e44", "#f08c00"]))))
        st.altair_chart(alt.layer(*layers).resolve_scale(color="independent")
                        .properties(height=300), use_container_width=True)
        st.caption(f"n={n:,} · 이탈 {dev:,} ({dev / n * 100:.1f} %) · "
                   f"평균 {dd['값'].mean():.4g} · 중앙값 {dd['값'].median():.4g} · "
                   f"표준편차 {dd['값'].std():.3g} · 범위 [{dd['값'].min():.4g}, {dd['값'].max():.4g}] · "
                   f"규격 {spec_text(f.loc[vmask], field)}"
                   + (" · 빨간 점선 = 가장 많이 적용된 규격(색 = 로트별 규격으로 판정)" if sp.get("n_kinds", 1) > 1 else ""))

        if grp != "없음":
            gcol = {"제품": "제품", "배합": "배합", "표준shape": "표준shape", "생산월": "_월"}[grp]
            if gcol not in dd.columns:
                st.caption(f"'{grp}' 컬럼이 없습니다.")
            else:
                gd = dd.dropna(subset=[gcol]).copy()
                gd[gcol] = gd[gcol].astype(str)
                cnt = gd.groupby(gcol)["값"].count()
                keep = cnt[cnt >= 10].sort_values(ascending=False).head(12).index.tolist()
                gd = gd[gd[gcol].isin(keep)]
                if gd.empty:
                    st.caption("표본 10 이상인 그룹이 없습니다.")
                else:
                    box = alt.Chart(gd).mark_boxplot(extent="min-max").encode(
                        x=alt.X("값:Q", title=_short(field), scale=alt.Scale(zero=False)),
                        y=alt.Y(f"{gcol}:N", title=None, sort=keep), tooltip=[gcol])
                    blayers = [box]
                    if spec_pts:
                        blayers.append(alt.Chart(pd.DataFrame([{"v": x} for x, _ in spec_pts]))
                                       .mark_rule(color="#e03131", strokeDash=[6, 3]).encode(x="v:Q"))
                    st.altair_chart(alt.layer(*blayers)
                                    .properties(height=max(150, 26 * len(keep))),
                                    use_container_width=True)
                    st.caption(f"표본 10 이상 상위 {len(keep)} 개 {grp}. "
                               "박스 = IQR, 수염 = 최소~최대, 빨간 점선 = 규격. "
                               "그룹별 세부 비교는 **통계 분석** 화면.")

    st.divider()

    # ── 3. 그룹별 부적합률
    st.markdown("#### 그룹별 부적합률 &nbsp; <small>(배합 · shape · 월)</small>",
                unsafe_allow_html=True)
    gc1, gc2, gc3 = st.columns([2, 2, 1])
    gfield = gc1.selectbox("지표", all_specs, format_func=_short, key="sa_grp_field")
    gaxis = gc2.selectbox("그룹 축", ["제품", "배합", "표준shape", "생산월", "배합 × shape (히트맵)"],
                          key="sa_grp_axis")
    gmin = int(gc3.number_input("최소 표본", 5, 100, 10, step=5, key="sa_grp_minn"))
    gvd = lot_verdict(f, gfield)
    gvmask = gvd != "미상"
    gkeep = [c for c in ["제품", "배합", "표준shape", "_월"] if c in f.columns]
    gdd = f.loc[gvmask, gkeep].copy()
    gdd["값"] = pd.to_numeric(f.loc[gvmask, gfield], errors="coerce").values
    gdd["이탈"] = (gvd[gvmask] == "이탈").astype(int).values
    overall = gdd["이탈"].mean() * 100 if len(gdd) else 0.0

    def _grp_rows(col):
        g = gdd.dropna(subset=[col])
        out = g.groupby(col)["이탈"].agg(["size", "sum"]).reset_index()
        out.columns = [col, "판정대상", "부적합 건수"]
        out = out[out["판정대상"] >= gmin].copy()
        out["부적합률(%)"] = (out["부적합 건수"] / out["판정대상"] * 100).round(1)
        # 표본 기준을 넘는 그룹이 없으면 apply 가 DataFrame 을 돌려줘 열 대입이 실패한다(12-01 MY-H52) — 빈 표는 건너뛴다
        out["적합률 하한(%)"] = [round((_wilson_lower(int(n - k), int(n)) or 0) * 100, 1)
                               for n, k in zip(out["판정대상"], out["부적합 건수"])]
        return out.sort_values("부적합률(%)", ascending=False)

    if len(gdd) == 0:
        st.caption("선택 지표에 데이터가 없습니다.")
    elif gaxis == "배합 × shape (히트맵)":
        g = gdd.dropna(subset=["배합", "표준shape"])
        piv = g.groupby(["배합", "표준shape"])["이탈"].agg(["size", "mean"]).reset_index()
        piv = piv[piv["size"] >= gmin].copy()
        if piv.empty:
            st.caption(f"표본 {gmin} 이상인 배합 × shape 조합이 없습니다.")
        else:
            piv["부적합률(%)"] = (piv["mean"] * 100).round(1)
            rb = piv.groupby("배합")["size"].sum().sort_values(ascending=False).head(12).index
            cb = piv.groupby("표준shape")["size"].sum().sort_values(ascending=False).head(12).index
            piv = piv[piv["배합"].isin(rb) & piv["표준shape"].isin(cb)]
            st.altair_chart(
                alt.Chart(piv).mark_rect().encode(
                    x=alt.X("표준shape:N", title=None,
                            axis=alt.Axis(labelLimit=0, labelOverlap=False)),
                    y=alt.Y("배합:N", title=None,
                            axis=alt.Axis(labelLimit=0, labelOverlap=False)),
                    color=alt.Color("부적합률(%):Q", scale=alt.Scale(scheme="reds", domainMin=0),
                                    title="부적합률(%)"),
                    tooltip=["배합", "표준shape", alt.Tooltip("size:Q", title="판정대상"),
                             "부적합률(%)"],
                ).properties(height=max(160, 28 * piv["배합"].nunique())),
                use_container_width=True)
            st.caption(f"표본 {gmin} 이상 조합만 · 상위 배합·shape 각 12개 · "
                       f"전체 부적합률 {overall:.1f} % · 빈칸 = 표본 부족.")
    else:
        # 선택지에 있는 축은 모두 매핑에 둔다. '제품'이 빠져 있어 선택 시
        # KeyError 로 화면이 죽던 결함을 고친다(2026-10-28).
        col = {"제품": "제품", "배합": "배합", "표준shape": "표준shape", "생산월": "_월"}[gaxis]
        if col not in gdd.columns:
            st.caption(f"'{gaxis}' 컬럼이 없습니다.")
        else:
            gr = _grp_rows(col)
            if gr.empty:
                st.caption(f"표본 {gmin} 이상인 그룹이 없습니다.")
            else:
                show = gr.head(20) if gaxis != "생산월" else gr.sort_values(col)
                show = show.assign(**{col: show[col].astype(str)})
                order = show[col].tolist()
                bars = alt.Chart(show).mark_bar(color="#c92a2a").encode(
                    x=alt.X("부적합률(%):Q", scale=alt.Scale(domain=[0, 100])),
                    y=alt.Y(f"{col}:N", sort=order, title=None,
                            axis=alt.Axis(labelLimit=0, labelFontSize=11)),
                    tooltip=[col, "판정대상", "부적합 건수", "부적합률(%)", "적합률 하한(%)"])
                rule = alt.Chart(pd.DataFrame({"부적합률(%)": [overall]})).mark_rule(
                    color="#868e96", strokeDash=[4, 3], size=1.5).encode(x="부적합률(%):Q")
                st.altair_chart((bars + rule).properties(height=max(160, 26 * len(show))),
                                use_container_width=True)
                st.dataframe(show.rename(columns={col: gaxis}), hide_index=True,
                             use_container_width=True)
                st.caption(f"표본 {gmin} 이상 · {'상위 20개' if gaxis != '생산월' else '월별'} · "
                           f"점선 = 전체 부적합률 {overall:.1f} % · "
                           "적합률 하한 = Wilson 95% 근사(표본 적을수록 낮아짐). "
                           "그룹 간 차이는 배합·shape 자체 외에 시기·설비 등과 교락될 수 있다.")

    st.divider()

    # ── 4. 월별 적합률 추세
    st.markdown("#### 월별 적합률 추세", unsafe_allow_html=True)
    tc1, tc2 = st.columns([2, 2])
    tfield = tc1.selectbox("지표", all_specs, format_func=_short, key="sa_tr_field")
    target = tc2.slider("적합률 목표 (%)", 50, 100, 95, 1, key="sa_tr_target")
    if "_월" not in f.columns:
        st.caption("생산월 정보가 없습니다.")
    else:
        tvd = lot_verdict(f, tfield)
        td = f.loc[tvd != "미상", ["_월"]].copy()
        td["적합"] = (tvd[tvd != "미상"] == "적합").astype(int).values
        td = td.dropna(subset=["_월"])
        if td.empty:
            st.caption("선택 지표에 월별 데이터가 없습니다.")
        else:
            mg = td.groupby("_월")["적합"].agg(["size", "sum"]).reset_index()
            mg.columns = ["월", "판정대상", "적합"]
            mg["적합률(%)"] = (mg["적합"] / mg["판정대상"] * 100).round(1)
            mg["목표달성"] = mg["적합률(%)"] >= target
            mg["표본"] = mg["판정대상"].map(lambda x: "n≥10" if x >= 10 else "n<10")
            mg = mg.sort_values("월").reset_index(drop=True)
            overall = td["적합"].mean() * 100

            xenc = alt.X("월:N", title=None, sort=mg["월"].tolist(),
                         axis=alt.Axis(labelAngle=-45))
            line = alt.Chart(mg).mark_line(color="#4c78a8").encode(
                x=xenc, y=alt.Y("적합률(%):Q", scale=alt.Scale(domain=[0, 100])))
            pts = alt.Chart(mg).mark_point(filled=True, color="#4c78a8").encode(
                x=xenc, y="적합률(%):Q",
                opacity=alt.Opacity("표본:N", scale=alt.Scale(
                    domain=["n≥10", "n<10"], range=[1.0, 0.3]), legend=None),
                size=alt.Size("표본:N", scale=alt.Scale(
                    domain=["n≥10", "n<10"], range=[60, 18]), legend=None),
                tooltip=["월", "판정대상", "적합", "적합률(%)"])
            tgt = alt.Chart(pd.DataFrame({"적합률(%)": [float(target)]})).mark_rule(
                color="#2f9e44", strokeDash=[6, 3]).encode(y="적합률(%):Q")
            avg = alt.Chart(pd.DataFrame({"적합률(%)": [overall]})).mark_rule(
                color="#868e96", strokeDash=[2, 2]).encode(y="적합률(%):Q")
            st.altair_chart((line + pts + tgt + avg).properties(height=300),
                            use_container_width=True)

            recent = mg.tail(3)
            r_ratio = (recent["적합"].sum() / recent["판정대상"].sum() * 100
                       if recent["판정대상"].sum() else float("nan"))
            delta = (mg["적합률(%)"].iloc[-1] - mg["적합률(%)"].iloc[-2]) if len(mg) >= 2 else None
            miss = 0
            for ok in reversed(mg["목표달성"].tolist()):
                if ok:
                    break
                miss += 1
            k1, k2, k3 = st.columns(3)
            k1.metric("최근 3개월 적합률", f"{r_ratio:.1f} %" if r_ratio == r_ratio else "—")
            k2.metric("전월 대비", f"{delta:+.1f} p" if delta is not None else "—")
            k3.metric("최근 연속 목표 미달", f"{miss} 개월")
            st.dataframe(mg[["월", "판정대상", "적합", "적합률(%)", "목표달성"]]
                         .sort_values("월", ascending=False),
                         hide_index=True, use_container_width=True, height=240)
            st.caption(f"초록 점선 = 목표 {target} % · 회색 점선 = 전체 평균 {overall:.1f} % · "
                       "표본 n<10 인 달은 작고 흐린 점. 적합률 = 규격 내 로트 / 값 있는 로트. "
                       "관리도(SPC)가 아니며 목표선은 사용자 설정값.")


def render_defect():
    st.title("불량 원인 분석")
    st.caption("**최종 불량 = G4 후공정(제품) 검사 기준**(핵심: 부피비중·기공률·압축강도). "
               "소지비중·혼련물 입도 등 이전 공정 규격은 최종 판정이 아니라 **중간 관문**이며, "
               "여기서는 최종 불량의 원인·예보 변수로만 다룬다. "
               "기술통계 비교이며 인과관계 추정이 아니다.")

    g4_judged, g4_defect = _g4_eval_masks(f)
    core_judged, core_defect, core_verd = _spec_group_masks(f, CORE_FINAL_SPECS)
    aux_judged, aux_defect, aux_verd = _spec_group_masks(f, AUX_FINAL_SPECS)
    n_no_g4 = int((~g4_judged).sum())

    # ---- Panel 1: 최종 불량 개요
    st.markdown("#### 최종 불량 개요 &nbsp; <small>(G4 후공정 검사)</small>", unsafe_allow_html=True)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("최종검사 대상 Lot·shape", f"{int(g4_judged.sum()):,}",
              help=f"필터 결과 {len(f):,} 중 G4 검사 기록 있는 로트. "
                   f"G4 미검사 {n_no_g4:,} 개는 최종 판정 불가로 제외.")
    ej, ed = int(g4_judged.sum()), int(g4_defect.sum())
    k2.metric("① 원본 G4 평가 불합격", f"{ed:,} / {ej:,}",
              help=f"{ed / ej * 100:.1f} %" if ej else "판정 대상 없음")
    sj, sd = int(core_judged.sum()), int(core_defect.sum())
    k3.metric("② 규격 재계산 불량 (물성 3축)", f"{sd:,} / {sj:,}",
              help=f"{sd / sj * 100:.1f} % · 부피비중·기공률·압축강도" if sj else "판정 대상 없음")
    both = g4_judged & core_judged
    union_defect = (g4_defect | core_defect) & (g4_judged | core_judged)
    uj = int((g4_judged | core_judged).sum())
    ud = int(union_defect.sum())
    k4.metric("① 또는 ② 불량", f"{ud:,} / {uj:,}",
              help=f"{ud / uj * 100:.1f} %" if uj else "판정 대상 없음")

    if both.any():
        disagree = both & (g4_defect != core_defect)
        st.caption(f"① · ② 모두 판정 가능한 로트 {int(both.sum()):,} 개 중 "
                   f"**두 기준이 엇갈리는 로트 {int(disagree.sum()):,} 개**(한쪽만 불량) — 아래 4번 패널.")

    aux_rows = _spec_break_rows(f, AUX_FINAL_SPECS, "보조 최종")
    if aux_rows:
        st.markdown("<small>보조 최종 규격 (커버리지 낮음 · 패널 3에서 개별 대상 선택 가능)</small>",
                    unsafe_allow_html=True)
        at = pd.DataFrame(aux_rows)[["지표", "규격", "판정대상", "이탈", "이탈률(%)"]]
        st.dataframe(at, hide_index=True, use_container_width=True)
    st.divider()

    # ---- Panel 2: 규격 이탈 분해 (3계층)
    st.markdown("#### 규격 이탈 분해 &nbsp; <small>(핵심 최종 · 보조 최종 · 중간 관문)</small>",
                unsafe_allow_html=True)
    rows = (_spec_break_rows(f, CORE_FINAL_SPECS, "핵심 최종(물성)")
            + _spec_break_rows(f, AUX_FINAL_SPECS, "보조 최종")
            + _spec_break_rows(f, GATE_SPECS, "중간 관문"))
    if rows:
        dt = pd.DataFrame(rows)
        tier_order = ["핵심 최종(물성)", "보조 최종", "중간 관문"]
        dt["계층"] = pd.Categorical(dt["계층"], tier_order, ordered=True)
        dt = dt.sort_values(["계층", "이탈률(%)"], ascending=[True, False])
        st.altair_chart(
            alt.Chart(dt).mark_bar().encode(
                x=alt.X("이탈률(%):Q", scale=alt.Scale(domain=[0, 100])),
                y=alt.Y("지표:N", title=None, sort=None),
                color=alt.Color("계층:N", scale=alt.Scale(
                    domain=tier_order, range=["#d1495b", "#edae49", "#66a182"]), title=None),
                tooltip=["계층", "지표", "규격", "판정대상", "이탈", "이탈률(%)", "하한미달", "상한초과"],
            ).properties(height=max(140, 26 * len(dt))), use_container_width=True)
        st.dataframe(dt, hide_index=True, use_container_width=True)
        st.caption("이탈률 = 규격 밖 로트 / 값이 있는 로트. 판정대상 n 이 계층·지표마다 다르다 "
                   "(물성 3축은 G4 전수, 보조·중간은 부분 커버). "
                   "**중간 관문 이탈은 불량이 아니라 관문 이탈**이다.")
    else:
        st.caption("규격 판정할 데이터가 없습니다 (필터 확인).")
    st.divider()

    # ---- Panel 3: 적합 vs 불량 변수 비교
    st.markdown("#### 적합 vs 불량 로트의 변수 비교")

    # 중간 관문 이탈 플래그를 원인 후보 변수로 편입
    fx = f.copy()
    fx["소지비중_규격이탈"] = _gate_flag(f, "소지비중_평균")
    fx["입도_2.80mm_규격이탈"] = _gate_flag(f, "혼련입도_2.80mm이상_평균")
    fx["입도_1.00mm_규격이탈"] = _gate_flag(f, "혼련입도_1.00mm이상_평균")
    fx["입도_0.300mm_규격이탈"] = _gate_flag(f, "혼련입도_0.300mm이하_평균")

    aux_present = [(s, int(fx[s].notna().sum())) for s in AUX_FINAL_SPECS if s in fx.columns]
    core_opts = ["최종 불량 (물성 3축 통합)", "부피비중", "기공률", "압축강도"]
    aux_opts = [f"{_short(s)} (n={n})" for s, n in aux_present]
    aux_field_by_label = {f"{_short(s)} (n={n})": s for s, n in aux_present}

    c1, c2, c3 = st.columns([2, 2, 1])
    basis = c1.selectbox("최종 불량 기준", ["② 규격 재계산 (물성 3축)", "① 원본 G4 평가", "① 또는 ② (통합)"],
                         key="dfx_basis")
    scope = c2.selectbox("분석 대상", core_opts + aux_opts, key="dfx_scope",
                         help="'최종 불량 (물성 3축 통합)' 은 위 기준을 따르고, 개별 항목은 ② 규격 재계산 기준")
    min_n = int(c3.number_input("그룹 최소 n", 3, 50, 5, key="dfx_minn"))
    include_aux = st.checkbox("보조 규격(열간곡강도·제품화학) 이탈도 '최종 불량 통합'에 포함", value=False,
                              key="dfx_incaux")

    if scope == "최종 불량 (물성 3축 통합)":
        if basis == "① 원본 G4 평가":
            base_judged, bad_mask = g4_judged, g4_defect
        elif basis == "② 규격 재계산 (물성 3축)":
            base_judged, bad_mask = core_judged, core_defect
        else:
            base_judged = g4_judged | core_judged
            bad_mask = (g4_defect | core_defect) & base_judged
        if include_aux:
            base_judged = base_judged | aux_judged
            bad_mask = (bad_mask | aux_defect) & base_judged
        ok_mask = base_judged & ~bad_mask
        bad_label = "불량"
        st.caption("적합 = 최종검사 판정 가능하면서 불량 아님. "
                   + ("보조 규격 이탈도 불량에 포함됨." if include_aux else ""))
    elif scope in ("부피비중", "기공률", "압축강도"):
        field_ = scope + "_평균"
        vd = lot_verdict(f, field_)
        ok_mask, bad_mask = vd == "적합", vd == "이탈"
        bad_label = f"{scope} 이탈"
        st.caption(f"규격 {spec_text(f, field_)} · ② 로트 판정(물성 최악값) 기준.")
    else:
        field_ = aux_field_by_label[scope]
        vd = lot_verdict(f, field_)
        ok_mask, bad_mask = vd == "적합", vd == "이탈"
        bad_label = f"{_short(field_)} 이탈"
        st.caption(f"**보조 최종 규격** {spec_text(f, field_)} · "
                   f"커버리지 {int(f[field_].notna().sum()):,} / {int(g4_judged.sum()):,} — 소표본 주의.")

    n_ok, n_bad = int(ok_mask.sum()), int(bad_mask.sum())
    st.write(f"적합 **{n_ok:,}** · {bad_label} **{n_bad:,}**")
    if n_ok >= min_n and n_bad >= min_n:
        smd = _smd_table(fx, ok_mask, bad_mask, ALL_CAUSE_VARS, min_n=min_n)
        if "충진깊이_평균" in fx.columns:
            st.caption("충진깊이·충진비율은 형상을 고정해도 불량 로트가 평균보다 낮습니다"
                       "(같은 공장·shape 안에서 깊이 편차 불량 −6.6 vs 적합 +0.6). "
                       "혼련 대기시간은 최종 불량과의 관계가 확인되지 않아 이 비교에 넣지 않았습니다"
                       "(대기 구간별 불량률 2.6~3.4% 로 평탄).")
        if not smd.empty:
            chart = smd.head(15).copy()
            chart["변수라벨"] = chart["변수"].map(_short)
            st.altair_chart(
                alt.Chart(chart).mark_bar().encode(
                    x=alt.X("표준화 평균차 d:Q", title="표준화 평균차 d = (불량 − 적합) / 합동표준편차"),
                    y=alt.Y("변수라벨:N", title=None, sort="-x"),
                    color=alt.Color("표준화 평균차 d:Q",
                                    scale=alt.Scale(scheme="blueorange", domain=[-1.5, 1.5]), legend=None),
                    tooltip=["변수", "적합 n", alt.Tooltip("적합 평균:Q", format=".3g"),
                             "불량 n", alt.Tooltip("불량 평균:Q", format=".3g"),
                             alt.Tooltip("표준화 평균차 d:Q", format=".2f")],
                ).properties(height=max(150, 24 * len(chart))), use_container_width=True)
            show = smd.copy()
            for cc in ["적합 평균", "적합 중앙값", "불량 평균", "불량 중앙값", "표준화 평균차 d"]:
                show[cc] = show[cc].map(lambda x: round(x, 4) if pd.notna(x) else x)
            st.dataframe(show, hide_index=True, use_container_width=True)
            st.caption("표준화 평균차 d = (불량 평균 − 적합 평균) / 합동표준편차. |d| 큰 순. "
                       "d>0 이면 불량 로트에서 그 변수가 더 높다. `_규격이탈` 은 0/1 플래그(1=관문 이탈). "
                       "**p값·가설검정 없음** — 효과크기 기술통계. 변수마다 값이 있는 로트만 비교. 소표본 주의.")

            pick = st.selectbox("분포 비교할 변수", smd["변수"].tolist(), key="dfx_dist")
            dd = pd.concat([
                pd.DataFrame({"값": fx.loc[ok_mask, pick].dropna(), "그룹": "적합"}),
                pd.DataFrame({"값": fx.loc[bad_mask, pick].dropna(), "그룹": bad_label}),
            ])
            if not dd.empty:
                st.altair_chart(
                    alt.Chart(dd).mark_bar(opacity=0.55).encode(
                        x=alt.X("값:Q", bin=alt.Bin(maxbins=30), title=pick),
                        y=alt.Y("count()", stack=None, title="건수"),
                        color=alt.Color("그룹:N", title=None),
                    ).properties(height=240), use_container_width=True)
                st.caption("겹친 히스토그램(반투명). 표본 수가 다르므로 높이보다 분포 위치·폭을 본다.")
        else:
            st.caption("두 그룹 모두에서 최소 n 이상인 비교 변수가 없습니다.")
    else:
        st.warning(f"그룹 표본이 부족합니다 (적합 {n_ok}, {bad_label} {n_bad}; 각 {min_n} 이상 필요). "
                   "필터를 넓히거나 다른 대상을 선택하세요.")
    st.divider()

    # ---- Panel 4: 중간 관문 ↔ 최종 판정 교차 분석
    st.markdown("#### 중간 관문 ↔ 최종 판정 교차 분석")

    final_ok = core_judged & ~core_defect  # 최종 합격 (물성 3축)
    st.markdown("**(a) 중간 관문 상태별 최종 불량률** &nbsp; <small>(최종 = 물성 3축 ② 재계산)</small>",
                unsafe_allow_html=True)
    gate_rows = []
    for field_ in spec_fields(f, GATE_SPECS):
        gv = lot_verdict(f, field_)
        for state, gm in [("관문 적합", gv == "적합"), ("관문 이탈", gv == "이탈")]:
            sel = gm & core_judged
            n = int(sel.sum())
            if not n:
                continue
            bad = int((sel & core_defect).sum())
            gate_rows.append({"중간 관문": _short(field_), "관문 상태": state, "로트수": n,
                              "최종 불량": bad, "최종 불량률(%)": round(bad / n * 100, 1)})
    if gate_rows:
        gt = pd.DataFrame(gate_rows)
        st.altair_chart(
            alt.Chart(gt).mark_bar().encode(
                x=alt.X("중간 관문:N", title=None),
                xOffset="관문 상태:N",
                y=alt.Y("최종 불량률(%):Q"),
                color=alt.Color("관문 상태:N", scale=alt.Scale(
                    domain=["관문 적합", "관문 이탈"], range=["#66a182", "#d1495b"]), title=None),
                tooltip=["중간 관문", "관문 상태", "로트수", "최종 불량", "최종 불량률(%)"],
            ).properties(height=240), use_container_width=True)
        st.dataframe(gt, hide_index=True, use_container_width=True)
        st.caption("관문 이탈 로트의 최종 불량률이 관문 적합 로트보다 높으면, 그 관문이 최종 품질을 "
                   "예보하는 신호. 카이제곱·p값은 쓰지 않음(건수·조건부 비율만).")
    else:
        st.caption("중간 관문 × 최종 판정 교차표를 만들 데이터가 없습니다.")

    if "바인더유형" in f.columns:
        st.markdown("**(a2) 바인더유형별 최종 불량률** &nbsp; <small>(최종 = 물성 3축 ② 재계산)</small>",
                    unsafe_allow_html=True)
        b_rows = []
        for bt_ in ["일액형", "이액형", "혼재", "미상"]:
            sel = (f["바인더유형"] == bt_) & core_judged
            n = int(sel.sum())
            if not n:
                continue
            bad = int((sel & core_defect).sum())
            g4bad = int((sel & g4_defect).sum())
            b_rows.append({"바인더유형": bt_, "최종검사 로트": n,
                           "② 물성3축 불량": bad, "② 불량률(%)": round(bad / n * 100, 1),
                           "① 원본 G4 불합격": g4bad, "① 불합격률(%)": round(g4bad / n * 100, 1)})
        if b_rows:
            bdf = pd.DataFrame(b_rows)
            st.altair_chart(
                alt.Chart(bdf).mark_bar().encode(
                    x=alt.X("바인더유형:N", title=None),
                    y=alt.Y("② 불량률(%):Q"),
                    color=alt.Color("바인더유형:N", legend=None),
                    tooltip=list(bdf.columns),
                ).properties(height=200), use_container_width=True)
            st.dataframe(bdf, hide_index=True, use_container_width=True)
            st.caption("이액형(액상+파우더)은 로트 수가 적어 방향성만. 인과인지 특정 shape·용도군 교락인지는 불명 — "
                       "통계분석 화면에서 바인더유형별 공정·품질 분포를 함께 볼 것.")

    st.markdown("**(b) 원본 G4 평가 ↔ 물성 3축 규격 재계산 불일치 로트**")
    disagree = both & (g4_defect != core_defect)
    if disagree.any():
        sub = f[disagree].copy()
        ev_d, sp_d = g4_defect[disagree], core_defect[disagree]

        def _dev_items(idx):
            if idx not in core_verd.index:
                return "—"
            r = core_verd.loc[idx]
            hit = [_short(c) for c in r.index if r[c] == "이탈"]
            return ", ".join(hit) if hit else "—"

        out = pd.DataFrame({
            "로트번호": sub["로트번호"], "shape": sub["표준shape"], "배합": sub["배합"],
            "연결상태": sub["연결상태"], "G4불합격": sub["G4불합격건수"],
            "① 원본 G4평가": ev_d.map({True: "불합격 기록", False: "합격"}),
            "② 물성 3축": sp_d.map({True: "이탈", False: "적합"}),
            "이탈 항목": [_dev_items(i) for i in sub.index],
        })
        m1 = out["① 원본 G4평가"].eq("합격") & out["② 물성 3축"].eq("이탈")
        m2 = out["① 원본 G4평가"].eq("불합격 기록") & out["② 물성 3축"].eq("적합")
        cc1, cc2 = st.columns(2)
        cc1.metric("원본 합격 · 물성 규격 이탈", int(m1.sum()))
        cc2.metric("원본 불합격 기록 · 물성 규격 적합", int(m2.sum()))
        st.dataframe(out.sort_values(["① 원본 G4평가", "로트번호"]), hide_index=True, use_container_width=True)
        st.caption("① 은 G4 원본 `평가` 불합격 기록 유무(NG·재검사 아님), ② 는 물성 3축 규격 재계산. "
                   "엇갈림은 규격 항목 범위·측정 편차에서 올 수 있다. 원본 값은 그대로 두고 재계산을 병기.")
    else:
        st.caption("두 기준이 모두 판정 가능하면서 엇갈리는 로트가 없습니다 (또는 판정 대상 부족).")

    if aux_judged.any() and core_judged.any():
        st.markdown("**(c) 보조 규격 이탈 ↔ 물성 3축 최종 불량 겹침**")
        ov_rows = []
        for field_ in spec_fields(f, AUX_FINAL_SPECS):
            av = lot_verdict(f, field_)
            sel = (av == "이탈") & core_judged
            n = int(sel.sum())
            if not n:
                continue
            ov_rows.append({"보조 규격": _short(field_), "이탈 로트(최종검사됨)": n,
                            "그중 물성 3축도 불량": int((sel & core_defect).sum())})
        if ov_rows:
            st.dataframe(pd.DataFrame(ov_rows), hide_index=True, use_container_width=True)

    st.divider()
    with st.expander("정의 · 한계"):
        st.markdown(
            "- **최종 불량 = G4 후공정(제품) 검사만.** 핵심 축은 부피비중·기공률·압축강도(G4 로트 전수). "
            "① 원본 = G4 `평가` 불합격 건수 ≥ 1, ② 규격 재계산 = 물성 3축 중 하나라도 규격 밖. "
            "G4 미검사 로트는 최종 판정 불가로 제외.\n"
            "- **보조 최종 규격**(열간곡강도·제품화학)은 커버리지가 낮아(각 1/3 수준) 별도 대상으로만 분석하며, "
            "기본 불량 정의에는 넣지 않는다(체크박스로 포함 가능).\n"
            "- **중간 관문**(소지비중·혼련물 입도)은 최종 판정이 아니다. 관문 이탈이 최종 합격일 수도, "
            "관문 적합이 최종 불량일 수도 있다. 여기서는 원인·예보 변수(`_규격이탈` 0/1 포함)로만 쓴다.\n"
            "- **비교 방법**: 적합·불량 두 그룹의 변수별 평균·중앙값과 표준화 평균차(d). "
            "가설검정·p값·다중비교 보정은 하지 않는다(POC 기술통계). 분포 차이지 인과가 아니다.\n"
            "- 각 변수는 결측을 채우지 않고 값이 있는 로트만 비교하므로 변수마다 그룹 n 이 다르다.\n"
            "- 전체 공정 수치 0 행·반복값·빈칸이 원본대로 보존된 통합 Dataset 을 그대로 사용한다.\n"
            "- 사이드바 공통 필터(기간·shape·배합·연결상태·품질점수)가 그대로 적용된다."
        )


# ================================================================ 품질 예측 (대화형)
#
# 정방향 what-if. 저장된 joblib Pipeline(전체 학습데이터 적합)에 사용자 입력 1행을 넣어
# 예측한다. 역방향(최적 조건 역산)은 Step 5 이며 여기서 하지 않는다.
PREDICT_TARGETS = ["소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균"]

KNOB_FEATURES = {
    "성형 조건": ["고압측정_평균", "진공도_평균", "성형치수_평균", "충진깊이_평균", "성형시간_평균"],
    "혼련 조건": ["바인더온도_평균", "원료투입_소요시간_평균", "액상투입_소요시간_평균"],
    "건조로 (Model B)": ["건조로_피크_평균", "건조로_전체_평균"],
}
ADV_FEATURES = {
    "환경 / 기상 시나리오": ["공장온도_종합", "공장습도_종합", "성형_기온_범위", "성형_습도_범위"],
    "원료 (CFMG BOM 가중 · 추정 연결)": ["원료_부피비중_가중", "원료_기공율_가중", "원료_흡수율_가중"],
    "혼련물 입도": ["혼련입도_1.00mm이상_평균", "혼련입도_0.075mm이하_평균"],
}
READONLY_STATE = ["NG구분기록률", "전체0행수"]
READONLY_RESPONSE = ["혼련물온도_평균", "총혼련시간_평균초", "Mixer모터전류_평균"]
SHAPE_DERIVED = ["소지부피_평균"]

_PREDICT_LABEL = {
    "고압측정_평균": "고압측정(성형압력)", "진공도_평균": "진공도", "성형치수_평균": "성형치수",
    "충진깊이_평균": "충진깊이", "성형시간_평균": "성형시간",
    "바인더온도_평균": "바인더온도(1)", "원료투입_소요시간_평균": "원료투입 소요시간(s)",
    "액상투입_소요시간_평균": "액상투입 소요시간(s)",
    "건조로_피크_평균": "건조로 피크온도", "건조로_전체_평균": "건조로 전체평균온도",
    "공장온도_종합": "공장온도", "공장습도_종합": "공장습도",
    "성형_기온_범위": "성형시점 기온 범위", "성형_습도_범위": "성형시점 습도 범위",
    "원료_부피비중_가중": "원료 부피비중(추정)", "원료_기공율_가중": "원료 기공율(추정)",
    "원료_흡수율_가중": "원료 흡수율(추정)",
    "원료_MgO_가중": "원료 MgO(가중)", "원료_SiO2_가중": "원료 SiO2(가중)",
    "원료_Fe2O3_가중": "원료 Fe2O3(가중)", "소지비중_평균": "소지비중",
    "혼련입도_1.00mm이상_평균": "입도 1.00mm↑", "혼련입도_0.075mm이하_평균": "입도 0.075mm↓(미분)",
}


def _plbl(c):
    return _PREDICT_LABEL.get(c, _short(c))


MODEL_REFERENCE_NOTE = (
    "**참고용 — 신뢰도 낮음.** 품질 예측 모델은 M-25FR · MY-H53 로트만 학습했고, 시간 순서로 미래 기간을 맞혀 본 "
    "확장창 R² 가 0.2대이며 4개 지표 중 2개만 일반화됩니다. 정확한 값 예측이 아니라 **방향성(어느 쪽으로 움직이나) 참고**로만 쓰세요. "
    "학습 과정의 실수(정답 누출 · 행 수 · 시간 분할 · 재현)는 파이프라인이 매번 검증합니다(2026-12-01 사용자 결정 — 관리자 메뉴 전용)."
)


def render_predict():
    st.title("품질 예측 (대화형)")
    st.warning(MODEL_REFERENCE_NOTE, icon="⚠️")
    st.caption("조절 조건을 바꿔 가며 품질 지표를 예측한다. 저장된 학습 모델(joblib)에 입력 1행을 "
               "넣는 **정방향 what-if** 이며, 최적 조건 역산(Step 5)은 하지 않는다.")

    arts = _artifacts()
    mt = models.get("targets", {})
    if not arts:
        st.info("예측 모델 아티팩트(joblib)가 없습니다. `run_pipeline.py` 를 codex-runtime python 으로 "
                "재실행하세요 (scikit-learn 필요).")
        return
    if f.empty or not f["배합"].dropna().any():
        st.warning("필터 결과에 배합·shape 데이터가 없습니다. 사이드바 필터를 넓혀 주세요.")
        return

    trained_on = models.get("trained_products") or [BASE_PRODUCT]
    untrained = [p for p in sel_products if p not in trained_on]
    if untrained:
        st.warning(
            f"**저장된 모델은 {', '.join(trained_on)} 데이터로 학습되었습니다.** "
            f"{', '.join(untrained)} 예측에는 적용할 수 없습니다 — 아래 결과를 "
            f"{', '.join(untrained)} 의 예측으로 해석하지 마세요. "
            "제품을 포함해 재학습이 필요합니다.", icon="⚠️")
    elif not sel_products and len(trained_on) < df["제품"].nunique():
        st.caption(f"모델 학습 대상: {', '.join(trained_on)}. 다른 제품은 예측 범위를 벗어납니다.")

    a_art = arts.get("소지비중_평균")

    c0, c1, c2 = st.columns(3)
    avail = [t for t in PREDICT_TARGETS if t in arts and "error" not in arts[t]]
    if not avail:
        st.error("사용 가능한 예측 모델이 없습니다: "
                 + ", ".join(f"{k}={v.get('error')}" for k, v in arts.items() if "error" in v))
        return
    target = c0.selectbox("예측 지표", avail, format_func=_short, key="pp_target")
    art = arts[target]
    numeric = art["numeric"]
    is_model_b = "소지비중_평균" in numeric

    recipes = sorted(x for x in f["배합"].dropna().unique() if x)
    shapes_all = sorted(f["표준shape"].dropna().unique())
    recipe = c1.selectbox("배합", recipes, key="pp_recipe")
    shape = c2.selectbox("표준 shape", shapes_all, key="pp_shape")

    grp = f[(f["배합"] == recipe) & (f["표준shape"] == shape)]
    grp_n = len(grp)
    med_from_grp = grp_n >= 10

    if "바인더유형" in f.columns:
        _bt = f.loc[f["배합"] == recipe, "바인더유형"].dropna()
        st.caption(f"바인더유형: **{_bt.mode().iloc[0] if not _bt.empty else '미상'}** "
                   "(선택 배합에서 자동 결정 · 모델 범주형 입력)")
    rng_from_grp = grp_n >= 20

    def base_val(col):
        if med_from_grp and col in grp and grp[col].notna().any():
            return float(grp[col].median())
        if col in f and f[col].notna().any():
            return float(f[col].median())
        return 0.0

    def rng(col):
        s = grp[col].dropna() if (rng_from_grp and col in grp) else pd.Series(dtype=float)
        used_grp = len(s) >= 20
        if not used_grp:
            s = f[col].dropna() if col in f else pd.Series(dtype=float)
        if s.empty:
            b = base_val(col)
            return b - 1.0, b + 1.0
        lo, hi = float(s.quantile(0.01)), float(s.quantile(0.99))
        if hi <= lo:
            hi = lo + max(abs(lo) * 0.05, 1e-6)
        return lo, hi

    st.caption(
        f"비노브 기준값: **{'배합·shape 그룹 중앙값 (표본 ' + str(grp_n) + '개)' if med_from_grp else '전체 중앙값 (그룹 표본 ' + str(grp_n) + ' < 10)'}** · "
        f"슬라이더 범위: {'그룹 P1~P99 (표본 ≥ 20)' if rng_from_grp else '전체 P1~P99 (그룹 표본 < 20)'}, "
        "표본 부족 항목은 자동으로 전체 기준."
    )

    vals = {c: base_val(c) for c in numeric}

    def _slider(col, key_prefix, container):
        lo, hi = rng(col)
        b = min(max(base_val(col), lo), hi)
        step = (hi - lo) / 100 or 0.001
        return container.slider(_plbl(col), lo, hi, b, step=step, key=f"{key_prefix}_{col}")

    st.markdown("#### 조절 노브")
    for gname, cols in KNOB_FEATURES.items():
        cols = [c for c in cols if c in numeric]
        if not cols:
            continue
        st.markdown(f"**{gname}**")
        cc = st.columns(min(3, len(cols)))
        for i, col in enumerate(cols):
            vals[col] = _slider(col, "pp_k", cc[i % len(cc)])

    chained = False
    if is_model_b:
        st.markdown("**소지비중 입력**")
        mode = st.radio("소지비중", ["Model A 예측 연쇄", "측정값 직접 입력"],
                        horizontal=True, label_visibility="collapsed", key="pp_gd_mode")
        if mode == "측정값 직접 입력":
            vals["소지비중_평균"] = _slider("소지비중_평균", "pp_gd", st)
        else:
            chained = True

    with st.expander("고급 시나리오 (환경 · 원료 · 입도) — 기본 고정"):
        st.caption("기본은 기준값 고정. 필요할 때만 조정한다. 원료·입도는 조업 중 직접 제어가 제한적이다.")
        st.warning(MAT_PROXY_NOTE + " 조절 결과를 그대로 신뢰하지 마세요.", icon="⚠️")
        for gname, cols in ADV_FEATURES.items():
            cols = [c for c in cols if c in numeric]
            if not cols:
                continue
            st.markdown(f"**{gname}**")
            cc = st.columns(min(3, len(cols)))
            for i, col in enumerate(cols):
                vals[col] = _slider(col, "pp_a", cc[i % len(cc)])

    ro = ([(c, "데이터 상태 지표") for c in READONLY_STATE if c in numeric]
          + [(c, "공정 응답 (조절 노브 아님)") for c in READONLY_RESPONSE if c in numeric]
          + [(c, "shape 기하 (선택 shape 파생)") for c in SHAPE_DERIVED if c in numeric])
    if ro:
        st.markdown("#### 읽기 전용 (모델 입력에 포함 · 조절 대상 아님)")
        st.dataframe(pd.DataFrame([{"변수": _short(c), "기준값": round(base_val(c), 4), "성격": k}
                                  for c, k in ro]), hide_index=True, use_container_width=True)
        st.caption("NG구분기록률·전체0행수는 로트의 데이터 상태 지표다 — 값을 낮춰 예측을 좋게 만드는 것은 "
                   "'불량 기록을 지우면 품질이 좋아진다'는 잘못된 해석이므로 조절하지 않는다. "
                   "혼련물온도·총혼련시간·Mixer전류는 계절·바인더 점도에 좌우되는 공정 응답이다.")

    # ---- 예측
    def _cat_value(name):
        """범주형 feature 값 — 배합은 선택값, 나머지는 그 배합의 최빈값(없으면 전체 최빈값)."""
        if name == "배합":
            return recipe
        sub = f.loc[f["배합"] == recipe, name].dropna() if name in f.columns else pd.Series(dtype=object)
        if sub.empty and name in f.columns:
            sub = f[name].dropna()
        return sub.mode().iloc[0] if not sub.empty else "미상"

    def predict_with(art_, value_map):
        cats = art_["categorical"]
        cols = art_["numeric"] + cats
        row = {c: value_map.get(c, base_val(c)) for c in art_["numeric"]}
        for cc in cats:
            row[cc] = _cat_value(cc)
        X = pd.DataFrame([row], columns=cols)
        for cc in cats:
            X[cc] = X[cc].astype("object")
        return float(art_["pipeline"].predict(X)[0])

    base_vals = {c: base_val(c) for c in numeric}
    if is_model_b and chained and a_art and "error" not in a_art:
        gd = predict_with(a_art, {c: base_val(c) for c in a_art["numeric"]})
        vals["소지비중_평균"] = predict_with(a_art, vals)
        base_vals["소지비중_평균"] = gd
        st.info(f"Model A 예측 소지비중 = **{vals['소지비중_평균']:.4f}** (Model B 입력으로 사용). "
                f"기준 조건에서는 {gd:.4f}.")
    elif is_model_b and chained:
        st.warning("Model A 아티팩트가 없어 소지비중을 기준값으로 대체합니다.")

    pred = predict_with(art, vals)
    base_pred = predict_with(art, base_vals)
    tr = mt.get(target, {})
    band = float(tr.get("interval_halfwidth") or 0.0)
    ho = tr.get("holdout") or {}
    ho_r2 = ho.get("R2")
    sp = spec_mode(f, target) if target in spec_fields(f, [target]) else None

    st.divider()
    st.markdown("#### 예측 결과")
    m1, m2, m3 = st.columns(3)
    delta = pred - base_pred
    m1.metric(f"{_short(target)} 예측", f"{pred:.4g}",
              delta=(f"{delta:+.3g} vs 기준 조건" if abs(delta) > 1e-9 else "기준과 동일"))
    m2.metric("CV 오차 기반 참고 범위", f"{pred - band:.4g} ~ {pred + band:.4g}",
              help="예측 ± 1.96·CV RMSE. 통계적으로 보장된 95% 예측구간이 아니라 CV 오차 폭 참고치.")
    if sp:
        m3.metric("규격 대비 위치", _spec_position(pred, sp.get("min"), sp.get("max"), band),
                  help=f"규격 {spec_label(sp)} {sp.get('unit', '')} (필터 로트에 가장 많이 적용된 규격"
                       + (f" · 필터 안 규격 {sp['n_kinds']}종" if sp.get("n_kinds", 1) > 1 else "") + ") · 3단계 표시(확정 판정 아님)")
    else:
        m3.metric("규격 대비 위치", "규격 미확정")

    if ho_r2 is not None and ho_r2 <= 0.1:
        st.warning(f"이 지표의 **홀드아웃(미래 시점) R² = {ho_r2:.2f}** — 시간 일반화가 약하다. "
                   "예측은 방향성 참고용이고, 규격 위치도 확정 판정이 아니다.")

    oob = []
    for col in numeric:
        if col in (READONLY_STATE + READONLY_RESPONSE + SHAPE_DERIVED):
            continue
        s = f[col].dropna()
        if s.empty:
            continue
        if vals[col] < s.quantile(0.01) or vals[col] > s.quantile(0.99):
            oob.append(_plbl(col))
    if oob:
        st.warning("관측 범위(P1~P99) 밖 입력: " + ", ".join(oob) + " — 외삽이므로 신뢰도 낮음.")

    # ---- 민감도
    st.divider()
    st.markdown("#### 민감도 (노브 1개 스윕)")
    knobs = [c for cs in KNOB_FEATURES.values() for c in cs if c in numeric]
    if is_model_b and not chained:
        knobs.append("소지비중_평균")
    if knobs:
        sk = st.selectbox("스윕할 노브", knobs, format_func=_plbl, key="pp_sweep")
        lo, hi = rng(sk)
        gs = grp[sk].dropna() if sk in grp else pd.Series(dtype=float)
        g_lo = float(gs.quantile(0.05)) if len(gs) >= 10 else None
        g_hi = float(gs.quantile(0.95)) if len(gs) >= 10 else None
        curve = []
        for i in range(41):
            x = lo + (hi - lo) * i / 40
            vv = dict(vals)
            vv[sk] = x
            if is_model_b and chained and a_art and "error" not in a_art and sk in a_art["numeric"]:
                vv["소지비중_평균"] = predict_with(a_art, vv)
            curve.append({"x": x, "예측": predict_with(art, vv),
                          "구간": "그룹 관측범위(P5~P95)" if (g_lo is not None and g_lo <= x <= g_hi)
                          else "외삽/희소"})
        cdf = pd.DataFrame(curve)
        layers = [
            alt.Chart(cdf).mark_line(color="#888").encode(
                x=alt.X("x:Q", title=_plbl(sk)), y=alt.Y("예측:Q", scale=alt.Scale(zero=False))),
            alt.Chart(cdf).mark_point(size=28, filled=True).encode(
                x="x:Q", y="예측:Q",
                color=alt.Color("구간:N", scale=alt.Scale(
                    domain=["그룹 관측범위(P5~P95)", "외삽/희소"], range=["#4c78a8", "#ccc"]), title=None),
                tooltip=[alt.Tooltip("x:Q", format=".4g"), alt.Tooltip("예측:Q", format=".4g"), "구간"]),
            alt.Chart(pd.DataFrame([{"x": vals[sk], "예측": pred}])).mark_point(
                size=140, shape="diamond", color="#d1495b", filled=True).encode(x="x:Q", y="예측:Q"),
        ]
        if sp:
            seg = [{"y": v} for v in (sp.get("min"), sp.get("max")) if v is not None]
            if seg:
                layers.append(alt.Chart(pd.DataFrame(seg)).mark_rule(
                    strokeDash=[4, 4], color="#999").encode(y="y:Q"))
        st.altair_chart(alt.layer(*layers).properties(height=280), use_container_width=True)
        st.caption("다른 입력은 현재값 고정, 선택 노브만 P1~P99 스윕. 빨간 ◆ = 현재 예측. "
                   "회색 점 = 이 배합·shape 에서 실제 관측된 적 없는 구간(외삽). 점선 = 규격 경계.")

    st.divider()
    with st.expander("정의 · 한계"):
        st.markdown(
            "- **정방향 what-if 만**: 입력 → 예측. '이 값을 올리면 좋아진다' 식 추천·역산은 하지 않는다(Step 5).\n"
            "- 예측 = 저장된 joblib Pipeline(전체 학습데이터 적합, `best_pipe.fit(X, y)`)의 `predict()` 결과. "
            "UI 예측값과 동일 입력 벡터의 직접 `predict()` 는 정확히 일치한다.\n"
            "- **CV 오차 기반 참고 범위** = 예측 ± 1.96·CV RMSE (`model_results.json`). 모델 편향·분포 이동을 "
            "반영하지 않으므로 통계적 95% 예측구간이 아니다.\n"
            "- **규격 대비 위치**는 3단계(규격 범위 내 예측 / 판정 불확실 / 규격 이탈 가능성)로만 표시한다. "
            "홀드아웃 R² 가 낮은 지표(부피비중·기공률·압축강도)는 확정 합격/불합격 판정이 아니다.\n"
            "- 비노브 feature 는 배합·shape 그룹 중앙값(표본 ≥ 10, 아니면 전체), 슬라이더 범위는 "
            "그룹 P1~P99(표본 ≥ 20, 아니면 전체).\n"
            "- **읽기 전용**: NG구분기록률·전체0행수(데이터 상태), 혼련물온도·총혼련시간·Mixer전류(공정 응답), "
            "소지부피(shape 기하). 모델 입력에는 들어가지만 조절 대상이 아니다.\n"
            "- Model B 소지비중은 Model A 예측 연쇄(기본) 또는 측정값 직접 입력.\n"
            "- 사이드바 공통 필터가 배합·shape 후보와 기준값 계산에 반영된다."
        )



def render_process_ranges():
    """조건 관리범위 감시 — 조업을 바꾸지 않고 '권고범위를 벗어난 로트'를 센다.

    규격 적합 분석과 다르다. 규격은 '제품이 만족해야 하는 기준' 이고, 여기는
    '잘 나온 로트의 조건을 역추적한 후보' 다. 인과 검증 전이라 설정 지시가
    아니라 감시 기준이다 — 걸린 로트의 품질이 실제로 나쁜지 확인하는 화면.
    """
    st.title("조건 관리범위 감시")
    _pr_fp = Path(__file__).resolve().parents[1] / "analysis_pipeline" / "process_ranges.json"
    pr = _process_ranges(_pr_fp.stat().st_mtime if _pr_fp.exists() else 0.0)
    if not pr:
        st.info("analysis_pipeline/process_ranges.json 이 없습니다.")
        return

    knobs = pr.get("knobs", {})
    targets = pr.get("targets", {})
    base_product = pr.get("product", "M-25FR")

    st.caption(
        f"**{base_product} 관측 데이터에서 역추적한 조건 범위**입니다 (기준 {pr.get('updated','')}). "
        "규격이 아니라 **감시 기준**입니다 — 조업을 바꾸기 전에 '벗어난 로트의 품질이 "
        "실제로 나쁜지' 확인하는 단계입니다."
    )
    for k, w in pr.get("withdrawn", {}).items():
        with st.expander(f"철회한 권고 — {k} {w.get('was', '')} ({w.get('withdrawn', '')} 철회)"):
            st.markdown(f"**철회 사유** — {_md_safe(w.get('reason', ''))}")
            if w.get("review_30_35"):
                st.markdown(f"**이론 권고 30~35℃ 검토** — {_md_safe(w['review_30_35'])}")
            if w.get("standard"):
                st.markdown(f"**사내 기술기준서 대조** — {_md_safe(w['standard'])}")
            if w.get("sensor1_hypothesis"):
                st.markdown(f"**#4 센서 (1) 가설** — {_md_safe(w['sensor1_hypothesis'])}")
            if w.get("next"):
                st.caption(f"다음 — {_md_safe(w['next'])}")

    # ── 적용 가능 여부
    if base_product not in sel_products and sel_products:
        st.warning(
            f"이 범위는 **{base_product}** 에서 도출했습니다. 현재 선택: "
            f"{', '.join(sel_products)} — 다른 제품에는 그대로 적용할 수 없습니다.",
            icon="⚠️")

    avail = [k for k in knobs if k in f.columns]
    if not avail:
        st.info("선택한 필터에 조건 열이 없습니다.")
        return

    # ── 1. 권고 범위와 현재 분포
    st.markdown("#### 1. 권고 범위 · 현재 분포")
    rows = []
    for k in avail:
        spec = knobs[k]
        v = pd.to_numeric(f[k], errors="coerce").dropna()
        lo, hi = spec.get("min"), spec.get("max")
        if v.empty:
            rows.append([k, _range_label(lo, hi), spec.get("kind", ""), 0, None, None, None, None, None])
            continue
        viol = _violations(v, lo, hi)
        rows.append([
            k, _range_label(lo, hi), spec.get("kind", ""), int(len(v)),
            round(float(v.median()), 2), round(float(v.quantile(0.05)), 2),
            round(float(v.quantile(0.95)), 2),
            int(viol.sum()), round(float(viol.mean()) * 100, 1),
        ])
    rdf = pd.DataFrame(rows, columns=[
        "조건", "권고범위", "성격", "판정가능", "중앙", "P5", "P95", "벗어남", "벗어남%"])
    st.dataframe(rdf, hide_index=True, width="stretch")

    for k in avail:
        ev = knobs[k].get("evidence")
        if ev:
            st.caption(f"**{k}** — {_md_safe(ev)}")

    # ── 2. 범위 안 vs 밖 품질 비교
    st.divider()
    st.markdown("#### 2. 범위 안 · 밖 품질 비교 &nbsp; <small>(선택한 조건 전부 만족 기준)</small>",
                unsafe_allow_html=True)
    pick = st.multiselect("감시할 조건", avail, default=avail, key="pr_pick")
    if not pick:
        st.info("조건을 하나 이상 선택하세요.")
        return

    inside, judged = _range_mask(f, pick, knobs)
    n_in, n_out = int(inside.sum()), int((judged & ~inside).sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("판정 가능 로트", f"{int(judged.sum()):,}")
    c2.metric("범위 안", f"{n_in:,}")
    c3.metric("범위 밖", f"{n_out:,}")
    if int(judged.sum()) < len(f):
        st.caption(f"조건값이 없어 판정 못한 로트 {len(f) - int(judged.sum()):,}건은 제외했습니다 "
                   "(성형 모니터링은 B7 전용이라 성형압이 B7 에만 있습니다).")
    if n_in < 30 or n_out < 30:
        st.warning(f"비교 표본이 적습니다(안 {n_in} · 밖 {n_out}). 조건 수를 줄이면 표본이 늘어납니다.",
                   icon="⚠️")

    comp = []
    for field in spec_fields(f):
        spec = spec_mode(f, field) or {}
        lo, hi = spec.get("min"), spec.get("max")
        vd_all = lot_verdict(f, field)
        for label, mask in (("안", inside), ("밖", judged & ~inside)):
            m_ = mask & (vd_all != "미상")
            v = pd.to_numeric(f.loc[m_, field], errors="coerce").dropna()
            if len(v) < 25:
                continue
            dev = float((vd_all[m_] == "이탈").mean()) * 100
            comp.append([field, label, len(v), round(float(v.median()), 3),
                         round(float(v.std(ddof=1)), 3),
                         round(dev, 1), _cpk(v, lo, hi)])
    if not comp:
        st.info("비교할 품질 지표가 없습니다.")
    else:
        cdf = pd.DataFrame(comp, columns=["지표", "군", "n", "중앙", "표준편차", "이탈%", "Cpk"])
        st.dataframe(cdf, hide_index=True, width="stretch")
        st.caption("**이탈%** = 로트 판정(Dataset 판정 열) 이탈 비율 · **Cpk** = 규격 여유 / 3σ(가장 많이 적용된 규격 기준). 통상 **1.33 이상**을 목표로 본다. "
                   "표준편차가 줄고 Cpk 가 오르면 '산포가 줄었다'는 뜻이다.")

    # ── 3. 지표별 권고 조합 (분석 결과)
    st.divider()
    st.markdown("#### 3. 지표별 권고 조합 &nbsp; <small>(B안 분석 결과)</small>",
                unsafe_allow_html=True)
    trows = []
    for t, info in targets.items():
        base = info.get("baseline", {})
        eff = info.get("effect", {})
        rec = info.get("recommend") or []
        trows.append([
            t, " + ".join(rec) if rec else "(없음)",
            base.get("n"), base.get("sd"), base.get("cpk"),
            eff.get("n"), eff.get("sd"), eff.get("cpk"),
        ])
    st.dataframe(pd.DataFrame(trows, columns=[
        "지표", "권고 조건", "전체 n", "전체 SD", "전체 Cpk",
        "범위안 n", "범위안 SD", "범위안 Cpk"]), hide_index=True, width="stretch")
    for t, info in targets.items():
        if info.get("note"):
            st.caption(f"**{t}** — {_md_safe(info['note'])}")

    # ── 4. 벗어난 로트 목록
    st.divider()
    st.markdown("#### 4. 범위를 벗어난 로트")
    out_mask = judged & ~inside
    if not out_mask.any():
        st.success("선택한 조건을 벗어난 로트가 없습니다.")
    else:
        cols = ["로트번호", "제품", "공장", "배합", "생산시작"]
        cols = [c for c in cols if c in f.columns]
        show = f.loc[out_mask, cols + pick + spec_fields(f)].copy()
        reasons = []
        for _, row in f.loc[out_mask].iterrows():
            why = []
            for k in pick:
                v = pd.to_numeric(pd.Series([row.get(k)]), errors="coerce").iloc[0]
                if pd.isna(v):
                    continue
                lo, hi = knobs[k].get("min"), knobs[k].get("max")
                if lo is not None and v < lo:
                    why.append(f"{k} {v:.1f}<{lo}")
                elif hi is not None and v > hi:
                    why.append(f"{k} {v:.1f}>{hi}")
            reasons.append(" · ".join(why))
        show.insert(len(cols), "벗어난 조건", reasons)
        st.dataframe(show.sort_values(cols[-1] if cols else show.columns[0], ascending=False),
                     hide_index=True, width="stretch", height=420)
        st.download_button(
            "범위 이탈 로트 CSV", show.to_csv(index=False).encode("utf-8-sig"),
            file_name="조건범위_이탈로트.csv", mime="text/csv", key="pr_dl")

    # ── 읽는 법 / 한계
    st.divider()
    with st.expander("이 화면을 읽는 법 · 한계", expanded=False):
        st.markdown(
            "**규격이 아니라 감시 기준입니다.**\n"
            "- 규격(`quality_specs`)은 제품이 만족해야 하는 기준이고, 이 범위는 "
            "**잘 나온 로트의 조건을 역추적한 후보**입니다.\n"
            "- 설정 변경 지시로 쓰기 전에, 벗어난 로트의 품질이 실제로 나쁜지 "
            "이 화면으로 확인하는 것이 1단계입니다.\n\n"
            "**도출 방법**\n"
            + "".join(f"- {_md_safe(m)}\n" for m in pr.get("method", []))
            + "\n**한계 — 반드시 읽어 주세요**\n"
            + "".join(f"- {_md_safe(c)}\n" for c in pr.get("caveats", []))
        )


def _range_label(lo, hi):
    if lo is not None and hi is not None:
        return f"{lo} ~ {hi}"
    if lo is not None:
        return f"≥ {lo}"
    if hi is not None:
        return f"≤ {hi}"
    return "—"


def _violations(v, lo, hi):
    """Series → 범위를 벗어났는지 bool Series."""
    bad = pd.Series(False, index=v.index)
    if lo is not None:
        bad |= v < lo
    if hi is not None:
        bad |= v > hi
    return bad


def _range_mask(frame, picks, knobs):
    """선택 조건 전부 만족? → (inside, judged). 값이 없는 조건이 있으면 판정 제외."""
    judged = pd.Series(True, index=frame.index)
    inside = pd.Series(True, index=frame.index)
    for k in picks:
        v = pd.to_numeric(frame.get(k), errors="coerce")
        judged &= v.notna()
        lo, hi = knobs[k].get("min"), knobs[k].get("max")
        ok = pd.Series(True, index=frame.index)
        if lo is not None:
            ok &= v >= lo
        if hi is not None:
            ok &= v <= hi
        inside &= ok.fillna(False)
    return inside & judged, judged


def _cpk(v, lo, hi):
    """공정능력지수. 한쪽 규격만 있으면 그쪽만 본다."""
    sd = float(v.std(ddof=1))
    if sd == 0 or pd.isna(sd):
        return None
    m = float(v.mean())
    if lo is not None and hi is not None:
        return round(min(hi - m, m - lo) / (3 * sd), 2)
    if lo is not None:
        return round((m - lo) / (3 * sd), 2)
    if hi is not None:
        return round((hi - m) / (3 * sd), 2)
    return None


# ================================================================ 관리자 (2026-11-25)
def render_admin():
    if not CURRENT_USER.get("관리자"):
        st.error("관리자만 볼 수 있습니다.")
        return
    me = CURRENT_USER["사번"]
    st.title("관리자")
    users = auth.load_users()
    rows = [{"사번": k, "이름": v.get("이름", ""), "부서": v.get("부서", ""), "상태": v.get("상태", ""),
             "관리자": "Y" if v.get("관리자") else "", "처음": v.get("처음", ""), "마지막": v.get("마지막", ""),
             "승인자": v.get("승인자", ""), "승인시각": v.get("승인시각", "")} for k, v in users.items()]
    udf = pd.DataFrame(rows)

    st.markdown("#### 최근 처음 접속한 사람 &nbsp; <small>(최근 14일 · EP 로그인하면 바로 열람 — 승인 절차 없음)</small>",
                unsafe_allow_html=True)
    recent_cut = (pd.Timestamp.now() - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    fresh = (udf[(udf["처음"].astype(str) >= recent_cut) & (udf["상태"] != auth.STATUS_BLOCK)]
             .sort_values("처음", ascending=False) if not udf.empty else udf)
    if fresh.empty:
        st.caption("최근 14일 안에 처음 접속한 사람이 없습니다.")
    for _, r in fresh.iterrows():
        c1, c2 = st.columns([5, 1])
        c1.write(f"**{r['이름'] or r['사번']}** · {r['부서']} · 사번 {r['사번']} · 처음 {r['처음']} · 마지막 {r['마지막']}")
        if r["사번"] not in auth.INITIAL_ADMINS and c2.button("차단", key=f"no_{r['사번']}"):
            auth.set_status(r["사번"], auth.STATUS_BLOCK, me); st.rerun()
    blocked = udf[udf["상태"] == auth.STATUS_BLOCK] if not udf.empty else udf
    if not blocked.empty:
        st.caption("차단된 사람: " + ", ".join(f"{r['이름'] or r['사번']}({r['사번']})" for _, r in blocked.iterrows())
                   + " — 아래 「작업」 에서 「열람 승인」 으로 풀 수 있습니다.")

    st.markdown("#### 사용자")
    if not udf.empty:
        st.dataframe(udf.sort_values(["상태", "마지막"], ascending=[True, False]), hide_index=True,
                     use_container_width=True)
    a1, a2, a3 = st.columns([2, 2, 2])
    emp = a1.text_input("사번", key="adm_emp", placeholder="예: 123456")
    act = a2.selectbox("작업", ["열람 해제(차단)", "열람 승인(차단 풀기)", "관리자 지정", "관리자 해제"], key="adm_act")
    if a3.button("적용", key="adm_apply") and emp.strip():
        e = emp.strip()
        if e in auth.INITIAL_ADMINS:
            st.warning("시작 관리자는 바꿀 수 없습니다.")
        elif act == "열람 승인(차단 풀기)":
            (auth.set_status(e, auth.STATUS_OK, me) if e in users else auth.add_user(e, me)); st.rerun()
        elif act == "열람 해제(차단)":
            (None if e in users else auth.add_user(e, me)); auth.set_status(e, auth.STATUS_BLOCK, me); st.rerun()
        elif act == "관리자 지정":
            (None if e in users else auth.add_user(e, me)); auth.set_admin(e, True, me); st.rerun()
        else:
            auth.set_admin(e, False, me); st.rerun()
    st.caption("EP 로그인하면 누구나 바로 열람합니다. 「차단」 한 사번만 못 봅니다(로그인한 적 없는 사번도 미리 차단할 수 있습니다 — 이름·부서는 첫 로그인 때 채워집니다). "
               f"시작 관리자 {', '.join(auth.INITIAL_ADMINS)} 는 바꿀 수 없습니다.")

    st.markdown("#### 접속 통계 &nbsp; <small>(주간 = 월요일 시작 · 월별)</small>", unsafe_allow_html=True)
    alog = access_log.load_log()
    n_test = access_log.test_log_rows()
    if alog.empty:
        st.caption("기록이 없습니다.")
        return
    s1, s2, s3 = st.columns([1.2, 1.6, 3])
    unit = s1.radio("단위", ["주", "월"], horizontal=True, key="adm_stat_unit")
    inc_local = s2.checkbox("이 PC(로그인 없음) 방문 포함", value=True, key="adm_stat_local",
                            help="이 PC 에서 localhost 로 연 방문은 사번이 없다. 끄면 방문 · 메뉴 조회 수에서 뺀다(접속자 수는 원래 사번만 센다).")
    ps = access_log.period_stats(alog, unit, inc_local)
    sm = ps.get("요약", pd.DataFrame())
    named = alog[alog["사번"] != ""]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("접속자(전체 기간)", f"{named['사번'].nunique():,}")
    m2.metric("로그인", f"{int((alog['이벤트'] == '로그인').sum()):,}",
              help="EP 로그인 성공 횟수 — 2026-12-01 부터 기록(그 전 로그인은 세지 않는다)")
    m3.metric("방문(세션)", f"{alog.loc[alog['세션'] != '', '세션'].nunique():,}")
    m4.metric("메뉴 조회", f"{int(alog['이벤트'].isin(['접속', '메뉴']).sum()):,}")
    if not sm.empty:
        long = sm.melt(id_vars="기간", value_vars=["접속자(사번)", "방문(세션)"], var_name="지표", value_name="수")
        st.altair_chart(
            alt.Chart(long).mark_bar().encode(
                x=alt.X("기간:N", title=None, sort=sm["기간"].tolist(), axis=alt.Axis(labelAngle=-45)),
                xOffset="지표:N",
                y=alt.Y("수:Q", title=None),
                color=alt.Color("지표:N", title=None, scale=alt.Scale(range=[SERIES_COLORS[0], SERIES_COLORS[1]])),
                tooltip=["기간", "지표", "수"]).properties(height=240),
            use_container_width=True)
        st.dataframe(sm.sort_values("기간", ascending=False), hide_index=True, use_container_width=True)
        st.download_button(f"{unit}별 요약 CSV", sm.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"접속통계_{unit}별.csv", mime="text/csv", key="adm_stat_csv")
    st.caption("**접속자** = 고유 사번(EP 로그인한 사람) · **처음 접속자** = 그 기간에 처음 나타난 사번 · "
               "**로그인** = EP 로그인 성공 횟수(2026-12-01 부터) · **방문** = 브라우저 세션(새로고침하면 새 세션) · "
               "**메뉴 조회** = 화면을 연 횟수(로그인 · 대기 화면 제외). "
               + (f"화면 시험 기록 {n_test:,}행은 별도 파일(`{access_log.TEST_LOG_PATH.name}`)로 옮겨 통계에서 뺐습니다." if n_test else ""))
    t1, t2, t3 = st.tabs(["사람별", "부서별", "메뉴별"])
    with t1:
        st.dataframe(ps.get("사람", pd.DataFrame()), hide_index=True, use_container_width=True)
    with t2:
        st.dataframe(ps.get("부서", pd.DataFrame()), hide_index=True, use_container_width=True)
    with t3:
        st.dataframe(ps.get("메뉴", pd.DataFrame()), hide_index=True, use_container_width=True)
        st.caption("메뉴 × 기간 조회 수(최근 기간이 왼쪽).")
    with st.expander("최근 기록 300건"):
        st.dataframe(alog.iloc[::-1].head(300), hide_index=True, use_container_width=True)


# ================================================================ 라우터
PLACEHOLDER = {}

RENDERERS = {
    "품질분석": render_dashboard,
    "Lot 조회": render_lot_query,
    "제품검사 조회": render_inspection_query,
    "데이터 관리": render_data_mgmt,
    "통계 분석": render_stats,
    "품질 예측": render_predict,
    "불량 원인 분석": render_defect,
    "규격 적합 분석": render_spec_analysis,
    "조건 관리범위": render_process_ranges,
    "모델 성능": render_model_perf,
    "시스템 관리": render_system,
    "관리자": lambda: render_admin(),
}

access_log.log_visit(menu, CURRENT_USER if CURRENT_USER.get("사번") else None)

if menu in RENDERERS and menu in _menus:
    RENDERERS[menu]()
else:
    st.title(menu)
    st.info(PLACEHOLDER.get(menu, "준비 중입니다."))
