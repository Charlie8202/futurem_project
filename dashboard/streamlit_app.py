"""MgO-C AI 품질분석 시스템 — POC 대시보드.

통합 Dataset(analysis_dataset.json) + 예측 모델 결과(model_results.json) +
실행 매니페스트(manifest.json) 만 읽어 화면을 렌더한다. 원본 재접근·외부 전송 없음.

구현된 메뉴: 대시보드 · Lot 조회 · 데이터 관리 · 통계 분석 · 모델 성능 · 시스템 관리
준비 중  : 품질 예측(대화형) · 불량 원인 분석 · 최적 조건 추천

실행:  streamlit run dashboard/streamlit_app.py   (또는 run_dashboard.ps1, 포트 8502)
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from data_access import (
    load_dataset,
    load_manifest,
    load_model_results,
    load_quality_specs,
    read_source_hashes,
    run_paths,
)

st.set_page_config(page_title="MgO-C AI 품질분석", layout="wide", page_icon="🧱")

QUALITY_VARS = [
    "혼련물온도_평균", "총혼련시간_평균초", "Mixer모터전류_평균",
    "고압측정_평균", "진공도_평균", "성형시간_평균",
    "공장온도_종합", "공장습도_종합",
    "소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균",
]
STATE_LABELS = ["COMPLETE", "PARTIAL", "MINIMAL"]

# Lot 상세 화면의 컬럼 그룹 (헤더 이름 그대로)
LOT_GROUPS = {
    "혼련 (G1)": [
        "혼련최초시작", "혼련최종배출", "혼련물온도_평균", "총혼련시간_평균초",
        "Mixer모터전류_평균", "혼련전용수량합계", "G1혼련설비수", "G1원본행수",
    ],
    "성형 (G2)": [
        "생산시작", "생산종료", "고압측정_평균", "진공도_평균", "성형치수_평균",
        "충진깊이_평균", "성형시간_평균", "NG구분기록수", "NG구분기록률",
        "전체0행수", "G2전체행수", "G2통계사용행수", "G2설비코드",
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
        "원료연결", "원료_창내등급수", "원료_MgO_가중", "원료_SiO2_가중", "원료_Fe2O3_가중",
        "원료_부피비중_가중", "건조로연결", "건조로_투입기준", "건조로_창시간수",
        "건조로_피크_평균", "건조로_전체_평균",
    ],
    "공장 환경 / 기상": [
        "온습도_출처", "공장온도_종합", "공장습도_종합", "공장온도_측정_평균",
        "공장습도_측정_평균", "공장온도_측정행수", "성형_기온_평균", "성형_기온_범위",
        "성형_습도_평균", "성형_습도_범위", "성형_강수_평균", "성형_이슬점_평균",
        "혼련_기온_평균", "혼련_습도_평균",
    ],
    "데이터 품질 점수": [
        "데이터품질점수", "품질_Traceability", "품질_Completeness",
        "품질_Consistency", "품질_Timeliness",
    ],
}


@st.cache_data(show_spinner="데이터 불러오는 중…")
def _load():
    return load_dataset()


@st.cache_data
def _manifest():
    return load_manifest()


@st.cache_data
def _models():
    return load_model_results()


@st.cache_data
def _specs():
    return load_quality_specs()


df, meta = _load()
manifest = _manifest()
models = _models()
SPEC_DOC = _specs()
SPECS = SPEC_DOC.get("specs", {})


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


def spec_label(spec):
    lo, hi = spec.get("min"), spec.get("max")
    if lo is not None and hi is not None:
        return f"{lo:g} ~ {hi:g}"
    if lo is not None:
        return f"≥ {lo:g}"
    if hi is not None:
        return f"≤ {hi:g}"
    return "—"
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
    st.markdown("### MgO-C\n#### AI 품질분석 시스템")
    st.caption("POC v1.0")
    menu = st.radio(
        "메뉴",
        ["대시보드", "Lot 조회", "데이터 관리", "통계 분석", "품질 예측",
         "불량 원인 분석", "최적 조건 추천", "모델 성능", "시스템 관리"],
        label_visibility="collapsed",
    )
    st.divider()
    st.markdown("**필터 (공통)**")

    valid_dates = df["_생산시각"].dropna()
    dmin = valid_dates.min().date() if not valid_dates.empty else None
    dmax = valid_dates.max().date() if not valid_dates.empty else None
    date_range = st.date_input("기간 선택", value=(dmin, dmax), min_value=dmin, max_value=dmax) if dmin else None

    shapes = sorted(df["표준shape"].dropna().unique().tolist())
    sel_shapes = st.multiselect("Shape (형상)", shapes, default=[])
    recipes = sorted(x for x in df["배합"].dropna().unique().tolist() if x)
    sel_recipes = st.multiselect("Recipe (배합)", recipes, default=[])

    sel_states = st.multiselect("Lot 상태", STATE_LABELS, default=STATE_LABELS)
    min_quality = st.slider("데이터 품질 점수 (최소)", 0, 100, 0, step=5)

    with st.expander(f"품질 규격 ({len(SPECS)}개 확정 · quality_specs.json)"):
        for field, sp in SPECS.items():
            st.caption(f"**{field.replace('_평균', '')}** {spec_label(sp)} {sp.get('unit', '')}  ·  {sp.get('kind', '')}")
        if SPEC_DOC.get("pending"):
            st.caption("_미확정:_ " + " / ".join(SPEC_DOC["pending"]))

    st.divider()
    steps = manifest.get("steps", [])
    ok = bool(steps) and all(s.get("status") in ("PASS", "OK", "SKIP") for s in steps)
    st.markdown(f"**파이프라인 검증** &nbsp; {'✅ 전부 PASS' if ok else '⚠️ 확인 필요'}")
    st.caption(f"최종 실행: {manifest.get('run_at', '—')}")
    st.caption(f"Dataset: {meta['path'].split('outputs')[-1]}")

# ---------------------------------------------------------------- 필터 적용
f = df.copy()
if date_range and isinstance(date_range, (list, tuple)) and len(date_range) == 2 and date_range[0]:
    lo, hi = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
    f = f[(f["_생산시각"].isna()) | ((f["_생산시각"] >= lo) & (f["_생산시각"] < hi))]
if sel_shapes:
    f = f[f["표준shape"].isin(sel_shapes)]
if sel_recipes:
    f = f[f["배합"].isin(sel_recipes)]
if sel_states:
    f = f[f["연결상태"].isin(sel_states)]
f = f[f["데이터품질점수"].fillna(0) >= min_quality]


def _mean(col):
    return f[col].dropna().mean() if col in f else None


def _spec_pass_ratio(frame):
    """규격이 있는 지표를 모두 만족하는 로트 비율 (값이 있는 지표만 대상)."""
    cols = [c for c in SPECS if c in frame.columns]
    if not cols:
        return None, 0
    judged = frame[frame[cols].notna().any(axis=1)]
    if judged.empty:
        return None, 0
    def all_ok(r):
        vs = [spec_verdict(r[c], SPECS[c]) for c in cols if pd.notna(r[c])]
        return vs and all(v == "적합" for v in vs)
    ok = judged.apply(all_ok, axis=1).sum()
    return ok / len(judged) * 100, len(judged)


def kpi_row():
    k1, k2, k3, k4, k5 = st.columns(5)
    n = len(f)
    complete_ratio = (f["연결상태"] == "COMPLETE").mean() * 100 if n else 0
    k1.metric("분석 데이터 건수", f"{n:,} Lot·shape")
    k2.metric("COMPLETE 비율", f"{complete_ratio:.1f} %")
    k3.metric("평균 데이터 품질 점수", f"{_fmt(f['데이터품질점수'].mean(), 1)} / 100")
    sr, sn = _spec_pass_ratio(f)
    k4.metric("규격 전항목 적합 비율", f"{sr:.1f} %" if sr is not None else "—",
              help=f"규격 지표 모두 만족 / 판정 대상 {sn:,} Lot·shape")
    k5.metric("모델 버전", models.get("model_version", "미구축"))


# ================================================================ 대시보드
def render_dashboard():
    st.title("대시보드")
    st.caption("Overview")
    kpi_row()
    st.divider()

    c_left, c_right = st.columns([3, 2])
    with c_left:
        st.markdown("#### 주요 품질 지표 &nbsp; <small>(기간 평균)</small>", unsafe_allow_html=True)
        m1, m2, m3, m4 = st.columns(4)
        for col, label, field in [(m1, "부피비중", "부피비중_평균"), (m2, "기공률", "기공률_평균"),
                                  (m3, "압축강도", "압축강도_평균"), (m4, "소지비중", "소지비중_평균")]:
            sp = SPECS.get(field, {})
            col.metric(label, f"{_fmt(_mean(field))}",
                       help=f"규격 {spec_label(sp)} {sp.get('unit', '')}" if sp else "규격 미확정")
        trend = (f.dropna(subset=["_월"])
                 .groupby("_월")[["부피비중_평균", "기공률_평균", "소지비중_평균"]].mean()
                 .reset_index().melt("_월", var_name="지표", value_name="값").dropna())
        if not trend.empty:
            st.altair_chart(
                alt.Chart(trend).mark_line(point=True).encode(
                    x=alt.X("_월:N", title=None),
                    y=alt.Y("값:Q", title=None, scale=alt.Scale(zero=False)),
                    color=alt.Color("지표:N", title=None),
                ).properties(height=170),
                use_container_width=True,
            )

    with c_right:
        st.markdown("#### 규격 대비 판정 &nbsp; <small>(로트별 값 → 적합률)</small>", unsafe_allow_html=True)
        rows = []
        for field, sp in SPECS.items():
            if field not in f.columns:
                continue
            vals = f[field].dropna()
            if vals.empty:
                continue
            verdicts = vals.map(lambda v: spec_verdict(v, sp))
            n = len(verdicts)
            ok = int((verdicts == "적합").sum())
            rows.append({"지표": field.replace("_평균", "").replace("혼련입도_", "입도 "),
                         "규격": spec_label(sp), "평균": round(vals.mean(), 2),
                         "판정대상": n, "적합": ok, "적합률(%)": round(ok / n * 100, 1)})
        if rows:
            bt = pd.DataFrame(rows).sort_values("적합률(%)")
            bars = alt.Chart(bt).mark_bar().encode(
                x=alt.X("적합률(%):Q", scale=alt.Scale(domain=[0, 100])),
                y=alt.Y("지표:N", title=None, sort="-x"),
                color=alt.Color("적합률(%):Q", scale=alt.Scale(scheme="redyellowgreen", domain=[0, 100]), legend=None),
                tooltip=["지표", "규격", "평균", "판정대상", "적합", "적합률(%)"],
            )
            st.altair_chart(bars.properties(height=max(120, 20 * len(bt))), use_container_width=True)
            st.dataframe(bt[["지표", "규격", "평균", "적합률(%)", "판정대상"]],
                        hide_index=True, use_container_width=True)
            st.caption("적합률 = (규격 내 로트 수 / 값이 있는 로트 수). 규격 미확정 지표는 제외.")
        else:
            st.caption("규격 대비 판정할 데이터가 없습니다 (필터 확인).")

    st.divider()
    t_col, h_col, i_col = st.columns([3, 3, 2])

    with t_col:
        st.markdown("#### 품질 Trend &nbsp; <small>(기간 전체)</small>", unsafe_allow_html=True)
        trend_all = ["부피비중_평균", "기공률_평균", "압축강도_평균", "소지비중_평균"]
        labels = {m: m.replace("_평균", "") for m in trend_all}
        tc1, tc2 = st.columns([3, 2])
        picked = tc1.multiselect("표시 지표", list(labels.values()),
                                 default=list(labels.values()), key="trend_pick",
                                 label_visibility="collapsed")
        norm = tc2.checkbox("정규화(0~1)", value=False, key="trend_norm",
                            help="지표별 최소~최대를 0~1로 스케일. 단위가 다른 지표의 추세를 같이 보려면 사용")
        use = [m for m in trend_all if labels[m] in picked] or trend_all
        g = f.dropna(subset=["_월"]).groupby("_월")[use].mean().reset_index()
        if norm:
            for c in use:
                lo, hi = g[c].min(), g[c].max()
                if pd.notna(lo) and pd.notna(hi) and hi > lo:
                    g[c] = (g[c] - lo) / (hi - lo)
        tr = g.melt("_월", var_name="지표", value_name="값").dropna()
        tr["지표"] = tr["지표"].map(labels)
        if not tr.empty:
            st.altair_chart(
                alt.Chart(tr).mark_line(point=True).encode(
                    x=alt.X("_월:N", title=None),
                    y=alt.Y("값:Q", title="정규화 값 (0~1)" if norm else None,
                            scale=alt.Scale(zero=False)),
                    color=alt.Color("지표:N", title=None),
                    tooltip=["_월", "지표", alt.Tooltip("값:Q", format=".3g")],
                ).properties(height=300),
                use_container_width=True,
            )
            if not norm and len(use) > 1:
                st.caption("단위가 다른 지표(압축강도 ↔ 나머지)를 함께 보려면 '정규화(0~1)' 를 켜세요.")
        else:
            st.caption("월별 데이터가 없습니다.")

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
            st.altair_chart(
                alt.Chart(cm).mark_rect().encode(
                    x=alt.X("var1:N", title=None, sort=list(short.values())),
                    y=alt.Y("var2:N", title=None, sort=list(short.values())),
                    color=alt.Color("corr:Q", scale=alt.Scale(scheme="redblue", domain=[-1, 1])),
                    tooltip=["var1", "var2", alt.Tooltip("corr:Q", format=".2f")],
                ).properties(height=300),
                use_container_width=True,
            )
            st.caption("Pearson 상관. 값이 5개 미만인 변수는 제외.")
        else:
            st.caption("상관 분석에 필요한 변수 데이터가 부족합니다 (필터 확인).")

    with i_col:
        st.markdown("#### 변수 중요도")
        st.caption("Permutation Importance (R² 감소분)")
        mt = models.get("targets", {})
        if mt:
            tsel = st.selectbox("Target", list(mt.keys()), key="imp_target", label_visibility="collapsed")
            tr = mt[tsel]
            if "skipped" in tr:
                st.warning(tr["skipped"])
            else:
                imp = pd.DataFrame(tr["feature_importance"], columns=["변수", "중요도", "std"]).head(8)
                imp["변수"] = imp["변수"].str.replace("_평균", "").str.replace("_종합", "")
                st.altair_chart(
                    alt.Chart(imp).mark_bar().encode(
                        x=alt.X("중요도:Q"), y=alt.Y("변수:N", title=None, sort="-x"),
                        tooltip=["변수", alt.Tooltip("중요도:Q", format=".3f")],
                    ).properties(height=230), use_container_width=True)
                st.caption(f"{tr['best_model']} · n={tr['n_train']} · CV R²={tr['cv']['R2']:.2f} "
                           f"(±{tr['cv']['R2_std']:.2f})")
        else:
            st.info("모델 결과 없음 — `run_pipeline.py` 재실행 (scikit-learn 필요).")

    st.divider()
    r_col, p_col, o_col = st.columns([3, 2, 2])

    with r_col:
        st.markdown("#### 최근 Lot 요약")
        recent = (f.sort_values("_생산시각", ascending=False, na_position="last")
                  .head(15)
                  [["로트번호", "표준shape", "배합", "연결상태", "데이터품질점수",
                    "소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균"]]
                  .rename(columns={"로트번호": "Lot ID", "표준shape": "Shape", "배합": "Recipe",
                                   "연결상태": "상태", "데이터품질점수": "품질점수"}))
        st.dataframe(recent, hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.2f")
                                    for c in ["소지비중_평균", "부피비중_평균", "기공률_평균", "압축강도_평균", "품질점수"]})
        st.caption("데이터 품질 점수 = Traceability · Completeness · Consistency · Timeliness 종합")

    with p_col:
        st.markdown("#### Lot별 품질 예측")
        mt = models.get("targets", {})
        if mt:
            psel = st.selectbox("예측 항목", list(mt.keys()), key="pred_target", label_visibility="collapsed")
            pr = mt[psel]
            if "skipped" in pr:
                st.warning(pr["skipped"])
            else:
                pdf = pd.DataFrame(pr["predictions"],
                                   columns=["로트번호", "shape", "측정값", "예측값", "오차", "구간하한", "구간상한"])
                mc1, mc2, mc3 = st.columns(3)
                mc1.metric("CV R²", f"{pr['cv']['R2']:.2f}")
                mc2.metric("CV MAE", f"{pr['cv']['MAE']:.3g}")
                ho = pr.get("holdout") or {}
                mc3.metric("홀드아웃 R²", f"{ho.get('R2', float('nan')):.2f}" if ho else "—")
                base = alt.Chart(pdf).encode(
                    x=alt.X("측정값:Q", scale=alt.Scale(zero=False)),
                    y=alt.Y("예측값:Q", scale=alt.Scale(zero=False)))
                diag = alt.Chart(pd.DataFrame({"측정값": [pdf["측정값"].min(), pdf["측정값"].max()]})).transform_calculate(
                    예측값="datum.측정값").mark_line(color="#888", strokeDash=[4, 4]).encode(x="측정값:Q", y="예측값:Q")
                st.altair_chart((base.mark_circle(opacity=0.5) + diag).properties(height=210),
                                use_container_width=True)
                st.dataframe(pdf.round(3), hide_index=True, use_container_width=True, height=170)
                st.caption("OOF 예측(교차검증). 구간 = 예측 ± 1.96·RMSE (경험적). "
                           "홀드아웃 R²<0 이면 시간 일반화 약함.")
        else:
            st.info("예측 모델 결과 없음.")

    with o_col:
        st.markdown("#### AI 권장 조건")
        st.info("최적화 미구축 — **Step 5**.\n\n목표 품질을 입력하면 학습 데이터 범위 내에서 "
                "Control 변수(혼련시간·성형압력 등) 권장 범위를 제시합니다. "
                "현재 모델(Step 4)의 CV R²가 0.3~0.5 수준이라, 최적화는 데이터·변수 보강 후 신뢰도를 확인하고 진행합니다.")

    st.divider()
    with st.expander("데이터 · 검증 정보"):
        _verification_block()


# ================================================================ Lot 조회
def render_lot_query():
    st.title("Lot 조회")
    st.caption(f"필터 적용 대상 {len(f):,} 건 · 로트번호(문자열, 앞자리 0 보존)로 검색")

    c1, c2 = st.columns([2, 1])
    q = c1.text_input("로트번호 검색 (부분일치)", "").strip()
    shape_pick = c2.selectbox("Shape", ["(전체)"] + sorted(f["표준shape"].dropna().unique().tolist()))

    cand = f
    if q:
        cand = cand[cand["로트번호"].astype(str).str.contains(q, case=False, na=False)]
    if shape_pick != "(전체)":
        cand = cand[cand["표준shape"] == shape_pick]
    cand = cand.sort_values("_생산시각", ascending=False, na_position="last")

    st.markdown(f"**검색 결과 {len(cand):,} 건**")
    if cand.empty:
        st.info("조건에 맞는 Lot·shape 이 없습니다.")
        return

    view = cand[["로트번호", "표준shape", "배합", "연결상태", "데이터품질점수", "_생산시각"]].head(300).rename(
        columns={"표준shape": "Shape", "배합": "Recipe", "연결상태": "상태",
                 "데이터품질점수": "품질점수", "_생산시각": "생산시각"})
    st.dataframe(view, hide_index=True, use_container_width=True, height=240,
                 column_config={"품질점수": st.column_config.NumberColumn(format="%.1f")})
    if len(cand) > 300:
        st.caption("상위 300건만 표시. 검색어로 좁혀 주세요.")

    labels = [f"{r.로트번호}  ·  {r.표준shape}  ·  {r.연결상태}" for r in cand.head(300).itertuples()]
    pick = st.selectbox("상세 볼 Lot·shape 선택", labels)
    row = cand.head(300).iloc[labels.index(pick)]

    st.divider()
    h1, h2, h3, h4, h5 = st.columns(5)
    h1.metric("로트번호", str(row["로트번호"]))
    h2.metric("Shape", str(row["표준shape"]))
    h3.metric("배합", str(row["배합"]) or "—")
    h4.metric("연결상태", str(row["연결상태"]))
    h5.metric("데이터 품질 점수", _fmt(row["데이터품질점수"], 1))

    g1, g2, g3, g4 = (str(row[c]) for c in ["G1연결", "G2연결", "G3연결", "G4연결"])
    st.caption(f"그룹 연결 — G1 {g1} · G2 {g2} · G3 {g3} · G4 {g4}  |  "
               f"온·습도 출처: {row['온습도_출처']}  ·  미수집 변수: {row['미수집변수']}")

    # 규격 판정
    sv = []
    for field, sp in SPECS.items():
        if field not in df.columns:
            continue
        v = row.get(field)
        sv.append({"지표": field.replace("_평균", ""), "규격": spec_label(sp),
                   "실측": _fmt_cell(field, v), "판정": spec_verdict(v, sp)})
    if sv:
        st.markdown("#### 규격 판정")
        svd = pd.DataFrame(sv)
        n_iss = int((svd["판정"] == "이탈").sum())
        st.caption(f"이탈 {n_iss}건 / 판정 {int((svd['판정'] != '미상').sum())}건 (규격 {len(sv)}개 대조)")
        st.dataframe(svd, hide_index=True, use_container_width=True)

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
def render_data_mgmt():
    st.title("데이터 관리")
    sc = meta["scope"]
    st.caption(f"통합 Dataset · {len(df):,} 행 × {len(meta['headers'])} 열 · grain = 로트+표준shape")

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
        st.caption("MEASURED = G3 기록값 · ESTIMATED = 기상청 포항(138) · MISSING = 둘 다 없음")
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
def render_stats():
    st.title("통계 분석")
    st.caption("기술 통계(분포·요약·상관·그룹 비교)만 제공합니다. "
               "상관 Heatmap 은 대시보드와 동일한 이미 검증된 계산입니다.")

    num_cols = [c for c in meta["numeric_cols"] if c in f.columns and f[c].notna().sum() >= 3]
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
        cv = st.selectbox("색 구분", ["(없음)", "연결상태", "표준shape", "배합"], key="sc")
        sub = f[[xv, yv] + ([] if cv == "(없음)" else [cv])].dropna()
        if not sub.empty:
            enc = dict(x=alt.X(f"{xv}:Q", scale=alt.Scale(zero=False)),
                       y=alt.Y(f"{yv}:Q", scale=alt.Scale(zero=False)))
            if cv != "(없음)":
                enc["color"] = alt.Color(f"{cv}:N", title=cv)
            st.altair_chart(alt.Chart(sub).mark_circle(opacity=0.5).encode(**enc).properties(height=260),
                            use_container_width=True)
            if len(sub) >= 3:
                st.caption(f"Pearson r = {sub[xv].corr(sub[yv]):.3f} · n={len(sub)}")

    st.divider()
    st.markdown("#### 변수 상관관계 Heatmap")
    present = [c for c in QUALITY_VARS if c in num_cols and f[c].notna().sum() >= 5]
    corr_sel = st.multiselect("상관 변수", num_cols, default=present)
    present = [c for c in corr_sel if f[c].notna().sum() >= 5]
    if len(present) >= 3:
        corr = f[present].corr(numeric_only=True)
        cm = corr.reset_index().melt("index", var_name="var2", value_name="corr")
        cm.columns = ["var1", "var2", "corr"]
        short = {c: c.replace("_평균", "").replace("_종합", "") for c in present}
        cm["var1"] = cm["var1"].map(short)
        cm["var2"] = cm["var2"].map(short)
        st.altair_chart(
            alt.Chart(cm).mark_rect().encode(
                x=alt.X("var1:N", title=None, sort=list(short.values())),
                y=alt.Y("var2:N", title=None, sort=list(short.values())),
                color=alt.Color("corr:Q", scale=alt.Scale(scheme="redblue", domain=[-1, 1])),
                tooltip=["var1", "var2", alt.Tooltip("corr:Q", format=".2f")],
            ).properties(height=340), use_container_width=True)
        st.caption("Pearson 상관. 값이 5개 미만인 변수는 제외.")
    else:
        st.caption("상관 분석에 필요한 변수 데이터가 부족합니다.")

    st.divider()
    st.markdown("#### 그룹별 비교")
    g1, g2 = st.columns(2)
    by = g1.selectbox("그룹 기준", ["배합", "표준shape", "연결상태", "_월", "온습도_출처"], key="gb_by")
    metric = g2.selectbox("지표", [c for c in num_cols], key="gb_metric",
                          index=num_cols.index("소지비중_평균") if "소지비중_평균" in num_cols else 0)
    grp = (f.dropna(subset=[metric]).groupby(by)[metric]
           .agg(["count", "mean", "std", "min", "median", "max"]).reset_index()
           .rename(columns={"count": "건수", "mean": "평균", "std": "표준편차",
                            "min": "최소", "median": "중앙값", "max": "최대"}))
    grp = grp[grp["건수"] >= 1].sort_values("평균", ascending=False)
    if not grp.empty:
        st.altair_chart(
            alt.Chart(grp).mark_bar().encode(
                x=alt.X("평균:Q", title=f"{metric} 평균"),
                y=alt.Y(f"{by}:N", title=None, sort="-x"),
                tooltip=[by, "건수", alt.Tooltip("평균:Q", format=".3g"),
                         alt.Tooltip("표준편차:Q", format=".3g")],
            ).properties(height=min(400, 24 * len(grp) + 40)), use_container_width=True)
        st.dataframe(grp.round(3), hide_index=True, use_container_width=True)


# ================================================================ 모델 성능
def render_model_perf():
    st.title("모델 성능")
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
    st.caption("알고리즘 후보: " + ", ".join(models.get("algorithm_pool", [])) +
               " · 각 target 별 CV R² 최고 모델 선택")

    st.warning("홀드아웃(시간 순서 마지막 20%) R² 가 음수인 target 은 **미래 시점 일반화가 약함**을 뜻합니다. "
               "POC 단계 소표본·분포 변화의 정직한 결과이며, 최적 조건 추천(Step 5)은 이 지표가 "
               "실무 수준에 도달한 뒤 진행합니다.")

    tabs = st.tabs([t.replace("_평균", "") for t in models["targets"]])
    for tab, (tgt, tr) in zip(tabs, models["targets"].items()):
        with tab:
            if "skipped" in tr:
                st.warning(tr["skipped"])
                continue
            st.markdown(f"**{tr.get('label', tgt)}** · n_train = {tr['n_train']} · "
                        f"학습기간 {tr.get('date_range', ['—', '—'])[0][:10]} ~ {tr.get('date_range', ['—', '—'])[1][:10]}")

            cv, ho = tr["cv"], (tr.get("holdout") or {})
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("CV R²", f"{cv['R2']:.3f}", help=f"±{cv.get('R2_std', float('nan')):.3f}")
            c2.metric("CV MAE", f"{cv['MAE']:.3g}")
            c3.metric("CV RMSE", f"{cv['RMSE']:.3g}")
            c4.metric("홀드아웃 R²", f"{ho.get('R2', float('nan')):.3f}" if ho else "—")
            c5.metric("홀드아웃 n", ho.get("n_test", "—"))

            st.markdown("모델 비교 (CV)")
            st.dataframe(pd.DataFrame(tr["model_comparison"]).rename(columns={
                "model": "모델", "R2": "R²", "R2_std": "R²(표준편차)"}).round(4),
                hide_index=True, use_container_width=True)
            st.caption(f"선택 모델: **{tr['best_model']}**  ·  "
                       f"입력 변수 {len(tr['features_numeric'])}개 + 범주형 {tr.get('features_categorical', [])}")

            ic1, ic2 = st.columns(2)
            with ic1:
                st.markdown("변수 중요도 (permutation)")
                imp = pd.DataFrame(tr["feature_importance"], columns=["변수", "중요도", "std"])
                imp["변수"] = imp["변수"].str.replace("_평균", "").str.replace("_종합", "")
                st.altair_chart(
                    alt.Chart(imp).mark_bar().encode(
                        x=alt.X("중요도:Q"), y=alt.Y("변수:N", title=None, sort="-x"),
                        tooltip=["변수", alt.Tooltip("중요도:Q", format=".4f")],
                    ).properties(height=max(200, 22 * len(imp))), use_container_width=True)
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


# ================================================================ 공통 검증 블록
def _verification_block():
    sc = meta["scope"]
    cc1, cc2, cc3 = st.columns(3)
    cc1.metric("전체 로트+shape", sc.get("universe_keys"))
    cc2.metric("소지비중 있는 행", sc.get("소지비중_있음"))
    cc3.metric("최종품질 있는 행", sc.get("최종품질_있음"))
    st.write("**연결상태**", sc.get("연결상태"))
    st.write("**온·습도 출처**", sc.get("온습도출처"),
             "— MEASURED: G3 기록값, ESTIMATED: 기상청 포항, MISSING: 둘 다 없음")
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


# ================================================================ 라우터
PLACEHOLDER = {
    "품질 예측": "대화형 품질 예측 화면입니다. 입력 조건을 바꿔 가며 예측하는 기능은 "
                "모델 입력 변수(건조온도·원료 품질 등) 보강 후 구현 예정입니다. "
                "현재 예측 결과는 **대시보드 · 모델 성능 · Lot 조회** 에서 볼 수 있습니다.",
    "불량 원인 분석": "불량(합격·불합격 기록) 대비 공정 조건 차이를 분석하는 화면입니다. "
                   "건조·원료 변수가 들어온 뒤 원인 후보를 확정해 구현합니다.",
    "최적 조건 추천": "목표 품질에 대한 Control 변수 권장 범위를 제시하는 화면입니다(**Step 5**). "
                   "현재 모델의 시간 일반화(홀드아웃 R²)가 약해, 데이터·변수 보강 후 진행합니다.",
}

RENDERERS = {
    "대시보드": render_dashboard,
    "Lot 조회": render_lot_query,
    "데이터 관리": render_data_mgmt,
    "통계 분석": render_stats,
    "모델 성능": render_model_perf,
    "시스템 관리": render_system,
}

if menu in RENDERERS:
    RENDERERS[menu]()
else:
    st.title(menu)
    st.info(PLACEHOLDER.get(menu, "준비 중입니다."))
