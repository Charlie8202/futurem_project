"""재생원료 수불(파연와 · 폐배토) 화면 — 1단계: 정적 JSON(outputs/recycle_ledger/recycle_ledger.json)만 읽는다.
SAP 자동 수집은 2단계(별도 승인). 2026-12-16 사용자 승인. 관리자 메뉴에만 둔다(원가 숫자를 붙일 자리).
12-16 사용자 요청: 연도 · 보기(연간 · 월별) · 원료 · 공장 모두 여러 개 고르기 · 월별은 여러 해를 점 + 선으로 겹쳐 본다.
데이터는 2023-01 ~ 2026-12 월별(기간 = YYYYMM) — 연간 값은 월 합으로 셈한다."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT = Path(__file__).resolve().parent.parent
DATA = PROJECT / "outputs" / "recycle_ledger" / "recycle_ledger.json"
ITEMS = ["생산입고", "혼련 출고"]
PLANTS = ["B6", "B7", "B6 TANK (B6 · B7 공용)", "용도 미확인"]
COLOR = {"생산입고": "#2563eb", "혼련 출고": "#f59e0b"}


@st.cache_data(show_spinner=False)
def _load(path: str, mtime: float):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    d = pd.DataFrame(doc["rows"], columns=doc["headers"])
    d["기간"] = d["기간"].astype(str)
    d = d[d["기간"].str.len() == 6].copy()   # 월별만(연간 값은 여기서 셈)
    d["연도"] = d["기간"].str[:4]
    d["월"] = d["기간"].str[4:].astype(int)
    return doc, d


def _year_label(y: str, last_year: str, as_of: str) -> str:
    return f"{y} 누적(~{as_of[5:]})" if y == last_year else y


def _yearly_table(main: pd.DataFrame, years, ylab):
    t = main.pivot_table(index=["원료", "항목", "공장"], columns="연도", values="t", aggfunc="sum")
    t = t.reindex(columns=years).fillna(0.0)
    bal = main.assign(s=main["t"].where(main["항목"] == "생산입고", -main["t"])) \
              .pivot_table(index="원료", columns="연도", values="s", aggfunc="sum").reindex(columns=years).fillna(0.0)
    bal.index = pd.MultiIndex.from_tuples([(m, "입고 − 출고", "고른 공장 합") for m in bal.index])
    t = pd.concat([t, bal]).sort_index(level=0, sort_remaining=False)
    t.columns = [ylab[y] for y in t.columns]
    t.index.names = ["원료", "항목", "공장"]   # 표 머리칸 이름(12-16 사용자 지적: 빈칸)
    return t.round(1) + 0.0


def _monthly_table(main: pd.DataFrame, years):
    """행 = 원료 · 연도 · 항목 · 공장, 열 = 1 ~ 12월 + 누적 합계(반올림 전 값 합)."""
    idx = ["원료", "연도", "항목", "공장"]
    t = main.pivot_table(index=idx, columns="월", values="t", aggfunc="sum").reindex(columns=range(1, 13)).fillna(0.0)
    s = main.assign(s=main["t"].where(main["항목"] == "생산입고", -main["t"]))
    bal = s.pivot_table(index=["원료", "연도"], columns="월", values="s", aggfunc="sum").reindex(columns=range(1, 13)).fillna(0.0)
    bal.index = pd.MultiIndex.from_tuples([(m, y, "입고 − 출고", "고른 공장 합") for m, y in bal.index])
    sb = s.groupby(["원료", "연도"]).s.sum()
    sb.index = pd.MultiIndex.from_tuples([(m, y, "입고 − 출고", "고른 공장 합") for m, y in sb.index])
    tot = pd.concat([main.groupby(idx).t.sum(), sb])
    t = pd.concat([t, bal]).sort_index(level=[0, 1], sort_remaining=False)
    t.columns = [f"{m}월" for m in t.columns]
    t["누적 합계"] = tot.reindex(t.index).values
    t.index.names = ["원료", "연도", "항목", "공장"]
    return t.round(1) + 0.0


def _bar_yearly(main: pd.DataFrame, years, ylab):
    """연간 막대 — 고른 원료 · 항목마다 한 막대 · 막대 위 숫자. 확대 · 이동 없음(휠 · 끌기로 축이 안 바뀐다)."""
    import altair as alt
    g = main.groupby(["연도", "원료", "항목"]).t.sum().reset_index()
    g["기간"] = g["연도"].map(ylab)
    g["구분"] = g["원료"] + " · " + g["항목"]
    order = [f"{m} · {i}" for m in sorted(g["원료"].unique()) for i in ITEMS if f"{m} · {i}" in set(g["구분"])]
    labels = [ylab[y] for y in years]
    top = float(g["t"].max() or 1) * 1.2
    pal = ["#2563eb", "#f59e0b", "#0d9488", "#dc2626"]
    base = alt.Chart(g).encode(
        x=alt.X("기간:N", sort=labels, title=None, axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("구분:N", sort=order),
        y=alt.Y("t:Q", title="t", scale=alt.Scale(domain=[0, top], nice=True, clamp=True)),
        tooltip=["기간", "구분", alt.Tooltip("t:Q", format=",.1f")])
    bars = base.mark_bar().encode(color=alt.Color("구분:N", sort=order, scale=alt.Scale(domain=order, range=pal[:len(order)]),
                                                  legend=alt.Legend(orient="top", title=None)))
    text = base.mark_text(dy=-6, fontSize=11 if len(labels) * len(order) <= 12 else 9, color="#333").encode(
        text=alt.condition("datum.t > 0", alt.Text("t:Q", format=",.1f"), alt.value("")))
    st.altair_chart(alt.layer(bars, text).properties(height=300), width="stretch")


def _line_monthly(main: pd.DataFrame, years):
    """월별 점 + 선 — 원료 × 항목마다 작은 그래프 하나(가로로 나란히) · 한 그래프 안 선 = 연도.
    16 줄이 한 판에 겹쳐 읽기 어려워 나눴다(12-16 미리보기). 세로축은 그래프마다 0 부터 · 확대 · 이동 없음."""
    import altair as alt
    g = main.groupby(["연도", "원료", "항목", "월"]).t.sum().reset_index()
    have = main.groupby(["연도", "원료", "항목"]).size().index
    full = pd.MultiIndex.from_product([sorted(g["연도"].unique()), sorted(g["원료"].unique()), ITEMS, range(1, 13)],
                                      names=["연도", "원료", "항목", "월"])
    g = g.set_index(["연도", "원료", "항목", "월"]).reindex(full).reset_index()
    g = g[g.set_index(["연도", "원료", "항목"]).index.isin(have)]
    g["t"] = g["t"].fillna(0.0)
    last = max(years)
    g = g[~((g["연도"] == last) & (g["월"] > int(main.loc[main["연도"] == last, "월"].max() or 12)))]   # 아직 안 온 달은 안 그림
    yrs = sorted(g["연도"].unique())
    ypal = ["#94a3b8", "#0d9488", "#7c3aed", "#dc2626", "#2563eb", "#f59e0b"]
    panels = [(m, i) for m in ["파연와", "폐배토"] for i in ITEMS if ((g["원료"] == m) & (g["항목"] == i)).any()]
    cols = st.columns(min(len(panels), 2))
    for k, (m, i) in enumerate(panels):
        x = g[(g["원료"] == m) & (g["항목"] == i)]
        top = float(x["t"].max() or 1) * 1.15
        enc = dict(x=alt.X("월:O", title=None, axis=alt.Axis(labelExpr="datum.value + '월'", labelAngle=0)),
                   y=alt.Y("t:Q", title="t", scale=alt.Scale(domain=[0, top], nice=True, clamp=True)),
                   color=alt.Color("연도:N", sort=yrs, scale=alt.Scale(domain=yrs, range=ypal[-len(yrs):]),
                                   legend=alt.Legend(orient="top", title=None)),
                   tooltip=["연도", alt.Tooltip("월:O", title="월"), alt.Tooltip("t:Q", format=",.1f")])
        ch = alt.layer(alt.Chart(x).mark_line(strokeWidth=2).encode(**enc),
                       alt.Chart(x).mark_point(filled=True, size=45).encode(**enc)) \
                .properties(height=240, title=f"{m} · {i}")
        cols[k % len(cols)].altair_chart(ch, width="stretch")


def render(embedded: bool = False):
    """embedded = 품질분석 화면 맨 끝 칸(12-16 사용자 결정 · 안 A) — 큰 제목 대신 칸 제목."""
    if embedded:
        st.markdown("#### 재생원료 수불 — 파연와 · 폐배토 &nbsp; <small>(SAP 기준 · 사이드바 필터와 무관)</small>",
                    unsafe_allow_html=True)
    else:
        st.title("재생원료 수불 — 파연와 · 폐배토")
    if not DATA.exists():
        st.warning(f"데이터 파일이 없습니다: `{DATA.relative_to(PROJECT)}`. "
                   "`outputs/analysis_20261210_recycle_volume/export_dashboard_data.py` 로 만듭니다.")
        return
    doc, d = _load(str(DATA), DATA.stat().st_mtime)
    st.caption(f"{doc['source']} · SAP 기준일 {doc['as_of']} · 자동 갱신 없음 · 소성 B1 제외 · 단위 t")
    st.caption("사이드바 필터(제품 · 공장 · 기간)와 따로 — 이 화면 위의 연도 · 보기 · 원료 · 공장 선택만 따릅니다.")

    all_years = sorted(d["연도"].unique())
    last = all_years[-1]
    ylab = {y: _year_label(y, last, doc["as_of"]) for y in all_years}
    c1, c2, c3, c4 = st.columns([1.6, 1.1, 1.1, 2.2])
    years = sorted(c1.multiselect("연도", all_years, default=all_years, format_func=lambda y: ylab[y], key="rl_years"))
    views = c2.multiselect("보기", ["연간", "월별"], default=["연간"], key="rl_views")
    mats = c3.multiselect("원료", ["파연와", "폐배토"], default=["파연와"], key="rl_mats")
    base = d[d["원료"].isin(mats) & d["연도"].isin(years)]
    plants = [p for p in PLANTS if p in set(base["공장"])]
    # 공장 = 지금 원료 · 연도에 있는 공장 가운데 사람이 직접 빼지 않은 것 전부.
    # 사람이 뺀 공장만 기억한다(12-16 버그: 「본 적 있는 공장」을 기억해, 폐배토를 뺐다 다시 넣으면 B6 TANK 가 안 돌아왔음).
    prev_opts = st.session_state.get("_rl_plant_opts", [])
    prev_pick = st.session_state.get("rl_plants")
    removed = set(st.session_state.get("_rl_removed", []))
    if prev_pick is not None:
        removed |= {p for p in prev_opts if p not in prev_pick}      # 지난번 보기에 있었는데 고르지 않은 공장
        removed -= set(prev_pick)                                    # 다시 고른 공장은 풀어 준다
    st.session_state["_rl_removed"] = sorted(removed)
    st.session_state["rl_plants"] = [p for p in plants if p not in removed]
    st.session_state["_rl_plant_opts"] = plants
    pick = c4.multiselect("공장", plants, key="rl_plants")
    if not (years and views and mats and pick):
        st.info("연도 · 보기 · 원료 · 공장을 하나 이상 고르세요.")
        return
    sub = base[base["공장"].isin(pick)]
    main = sub[sub["항목"].isin(ITEMS)]
    if main.empty:
        st.info("고른 조건의 데이터가 없습니다.")
        return
    note_tank = "폐배토" in mats and "B6 TANK (B6 · B7 공용)" in pick and not {"B6", "B7"} <= set(pick)
    if "폐배토" in mats and "B6 TANK (B6 · B7 공용)" not in pick:
        st.warning("공장에서 「B6 TANK (B6 · B7 공용)」을 뺐습니다 — 폐배토 생산입고는 이 공장으로만 잡혀 그래프 · 표에서 빠집니다.")

    # 그래프 먼저 — 연간 · 월별을 함께 고르면 두 그래프가 바로 위아래로 나온다(12-16 사용자 지적: 표가 길어 월별 그래프가 안 보였음)
    st.markdown("##### 그래프")
    if "연간" in views:
        st.markdown("**연간** — 고른 공장 합 · 막대 위 숫자 = t")
        _bar_yearly(main, years, ylab)
        if last in years:
            st.caption(f"{ylab[last]} = 그해 1월부터 기준일까지 — 다른 해(1 년치)보다 작게 보입니다.")
    if "월별" in views:
        st.markdown("**월별** — 원료 · 항목마다 그래프 하나 · 색 = 연도 · 고른 공장 합 · 그래프마다 세로축이 다릅니다")
        _line_monthly(main, years)

    st.markdown("##### 표")
    if "연간" in views:
        st.markdown("**연간 — 공장별 생산입고 · 혼련 출고**")
        st.dataframe(_yearly_table(main, years, ylab), width="stretch")
    if "월별" in views:
        st.markdown("**월별 — 공장별 생산입고 · 혼련 출고**")
        st.dataframe(_monthly_table(main, years), width="stretch")
        st.markdown("**월별 — 제품별 혼련 출고**")
        pr = sub[(sub["항목"] == "혼련 출고") & (sub["공장"].isin(["B6", "B7"]))]
        if pr.empty:
            st.caption("B6 · B7 을 고르면 제품별 혼련 출고가 나옵니다.")
        else:
            idx = ["원료", "연도", "공장", "제품"]
            tp = pr.pivot_table(index=idx, columns="월", values="t", aggfunc="sum").reindex(columns=range(1, 13)).fillna(0.0)
            tp.columns = [f"{m}월" for m in tp.columns]
            tp["누적 합계"] = pr.groupby(idx).t.sum().reindex(tp.index).values
            tp = (tp.round(1) + 0.0).sort_values("누적 합계", ascending=False).sort_index(level=[0, 1, 2], sort_remaining=False)
            tp.index.names = idx
            st.dataframe(tp, width="stretch")
    if note_tank:
        st.caption("폐배토 생산입고는 B6 TANK 한 곳으로만 잡혀, 공장 B6 · B7 을 함께 골라야 입고 − 출고가 맞습니다.")

    with st.expander("참고 — 파연와 원물 입고 (공장 · 소성 구분 없음)"):
        raw = d[(d["항목"] == "원물 입고(참고)") & d["연도"].isin(years)]
        if not raw.empty:
            r = raw.pivot_table(index="항목", columns="연도", values="t", aggfunc="sum").reindex(columns=years).fillna(0.0)
            r.columns = [ylab[y] for y in r.columns]
            st.dataframe(r.round(1), width="stretch")
    with st.expander("주석", expanded=True):
        for n in doc["notes"]:
            st.markdown(f"- {n}")
