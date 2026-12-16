"""통합 Dataset 로드 (Streamlit 대시보드 전용, 읽기 전용)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent

NUMERIC_HINT = (
    "평균", "최소", "최대", "표준편차", "범위", "건수", "행수", "비율",
    "점수", "합계", "그룹수", "설비수", "0행수", "P95", "중앙값", "종합",
    "총혼련시간_평균초", "실제소요시간_평균초",
)
DATETIME_COLS = ["혼련최초시작", "혼련최종배출", "생산시작", "생산종료", "G3최초채취", "G4최초채취"]
_DT_SET = set(DATETIME_COLS)


def _current_run() -> Path | None:
    pointer = PROJECT / "outputs" / "current.txt"
    if pointer.exists():
        p = Path(pointer.read_text(encoding="utf-8").strip())
        if p.exists():
            return p
    runs = sorted((PROJECT / "outputs").glob("run_*"))
    return runs[-1] if runs else None


def find_dataset() -> Path | None:
    run = _current_run()
    if run:
        cand = run / "dataset" / "analysis_dataset.json"
        if cand.exists():
            return cand
    hits = sorted((PROJECT / "outputs").glob("run_*/dataset/analysis_dataset.json"))
    return hits[-1] if hits else None


def load_manifest() -> dict:
    run = _current_run()
    if run and (run / "manifest.json").exists():
        return json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    return {}


def load_knead_wait() -> dict:
    """혼련물 대기시간 타 단위 산출물 (별도 산출물, Dataset 미포함).

    대기시간 변동의 35% 가 로트 안에서 생기고 충진깊이와의 관계도 로트 내에서만
    나타나므로 통합 Dataset 에 넣지 않고 따로 낸다. 없으면 {}.
    """
    run = _current_run()
    if run:
        fp = run / "knead_wait" / "shot_wait.json"
        if fp.exists():
            return json.loads(fp.read_text(encoding="utf-8"))
    hits = sorted((PROJECT / "outputs").glob("run_*/knead_wait/shot_wait.json"))
    return json.loads(hits[-1].read_text(encoding="utf-8")) if hits else {}


def _run_json(*parts) -> dict:
    run = _current_run()
    fp = run.joinpath(*parts) if run else None
    return json.loads(fp.read_text(encoding="utf-8")) if fp and fp.exists() else {}


# 혼련 배치(원본 행) 점 그래프용 지표 — 혼련 원본 열 이름 → 화면 이름
BATCH_COLS = {
    "바인더온도__1": "바인더온도(1)", "바인더온도__2": "바인더온도(2)",
    "혼련물 온도": "혼련물온도", "열풍로 온도": "열풍로온도",
    "Mixer모터 전류값": "Mixer모터전류", "총 혼련시간 (초)": "총혼련시간(초)",
    "원료투입(초)__소요시간": "원료투입 소요(초)", "액상투입(초)__소요시간": "액상투입 소요(초)",
    "미분투입(초)__소요시간": "미분투입 소요(초)", "총중량": "총중량",
}
# 벽돌 1매(샘플 연계) 점 그래프용 지표
SAMPLE_COLS = {
    "소지비중": "소지비중", "성형_온도": "성형 온도", "성형_혼련물온도": "성형 혼련물온도",
    "성형_습도": "성형 습도", "부피비중": "부피비중", "기공률": "기공률",
    "압축강도": "압축강도", "열간곡강도": "열간곡강도",
    "제품_MgO": "제품 MgO", "제품_TC": "제품 T.C",
}


# 충진비율 이상치(그래프에서만 숨김) — 같은 제품·형상 중앙값 대비 이 배수 밖 (2026-11-09 사용자 지시)
FILL_REL_CAP = 1.3
FILL_REL_MIN_LOTS = 3  # 로트 단위 상대충진의 형상 기준 — 같은 제품·형상 로트 3개 이상일 때만 (LOG 41절 ⑧)

# 성형 1타(shot_fill 산출물) 점 그래프용 지표 — 산출물 열 이름 → 화면 이름
SHOT_COLS = {"충진비율": "충진비율(타)", "충진깊이": "충진깊이(타)", "성형치수": "성형치수(타)",
             "고압측정": "고압측정(타)"}


# 혼련 배치 계측실패·상한 초과 (화면 이름 기준). 파이프라인 INVALID_RULES 와 같은 규칙.
BATCH_INVALID_RULES = {
    "혼련물온도": lambda s: s <= 0,          # 음수(11-04) + 0℃(11-09)
    "바인더온도(1)": lambda s: s > 150,      # 상한 150℃ (11-09)
    "바인더온도(2)": lambda s: s == 0,       # 0℃ (11-05)
    "Mixer모터전류": lambda s: s == 0,       # 0A (11-09)
    "총혼련시간(초)": lambda s: s == 0,       # 0초 (11-09)
}
BATCH_INVALID_NOTE = {
    "혼련물온도": "0℃ 이하", "바인더온도(1)": "150℃ 초과", "바인더온도(2)": "0℃", "Mixer모터전류": "0A", "총혼련시간(초)": "0초",
    "충진비율(타)": "형상 대비 ×1.3 밖", "상대충진(타)": "형상 대비 ×1.3 밖",
}

WORKDAY_START_H = 8  # 작업일 경계 (성형 Pallet 작업일과 같은 오전 8시, 2026-11-05 사용자 지시)
DAILY_WEATHER_COLS = ("기상청 일평균기온", "기상청 일최고기온", "기상청 일최저기온")


def load_daily_weather() -> pd.DataFrame:
    """기상청 포항(138) 시간자료 → 작업일(08:00~다음날 08:00) 일평균·일최고·일최저 기온.

    출처는 파이프라인이 읽은 weather/weather_hourly.json(원본 CSV 그대로의 시간값).
    작업일 24시간이 다 있는 날만 낸다 — 시간이 빠진 날은 평균·최고·최저가 하루를
    대표하지 못하므로 값을 비운다(메우지 않는다). '시간수' 열로 남긴다.
    """
    w = _run_json("weather", "weather_hourly.json")
    if not w:
        return pd.DataFrame()
    h = pd.DataFrame(w["hourly"], columns=w["hourly_headers"])
    t = pd.to_datetime(h["일시"], errors="coerce")
    temp = pd.to_numeric(h["기온(°C)"], errors="coerce")
    day = (t - pd.Timedelta(hours=WORKDAY_START_H)).dt.normalize()
    g = (pd.DataFrame({"작업일": day, "기온": temp}).dropna(subset=["작업일"])
         .groupby("작업일")["기온"].agg(시간수="count", 평균="mean", 최고="max", 최저="min"))
    full = g["시간수"] >= 24
    out = pd.DataFrame({
        "작업일": g.index, "시간수": g["시간수"].values,
        DAILY_WEATHER_COLS[0]: g["평균"].where(full).round(2).values,
        DAILY_WEATHER_COLS[1]: g["최고"].where(full).values,
        DAILY_WEATHER_COLS[2]: g["최저"].where(full).values,
    })
    return out


def load_batch_points() -> pd.DataFrame:
    """혼련 배치(원본 행) 단위 — 혼련기 센서값을 평균하지 않고 그대로.

    한 배치가 여러 로트를 공유하면(성형 Lot No 가 '…,…') 로트마다 한 행으로 펼친다 —
    로트 필터가 어느 쪽에도 걸리게 하려는 것이고, '공유' 열로 표시한다.
    계측실패·상한 초과 값은 지우지 않고 `_무효_<열>` 로 표시한다 — 그래프에서 숨기거나 볼 수 있게.
    """
    g1 = _run_json("group1", "group1_lot_features.json")
    if not g1:
        return pd.DataFrame()
    raw = pd.DataFrame(g1["details"], columns=g1["detail_headers"])
    keep = [c for c in BATCH_COLS if c in raw.columns]
    out = pd.DataFrame({
        "원본파일": raw["원본파일"], "엑셀행": raw["Excel행"],
        "로트번호": raw["성형 Lot No"].astype(str),
        "혼련기": raw["설비명"].astype(str).str.extract(r"#\s*(\d)")[0].radd("#"),
        "_날짜": pd.to_datetime(raw["혼련시작시각"], errors="coerce"),
    })
    for c in keep:
        out[BATCH_COLS[c]] = pd.to_numeric(raw[c], errors="coerce")
    # 계측실패·상한 초과 표시 — 값은 지우지 않는다. 그래프 '이상치 숨기기' 가 이 표시로 거른다.
    # 파이프라인 group1_feature_pipeline.INVALID_RULES 와 같은 규칙(2026-11-04·05·09 사용자 확정).
    for col, rule in BATCH_INVALID_RULES.items():
        if col in out:
            out[f"_무효_{col}"] = rule(out[col]).fillna(False)
    # 바인더온도 (1)·(2) 평균 — 둘 다 있고 계측실패·상한 초과가 아닌 배치만(결측을 메우지 않는다).
    if {"바인더온도(1)", "바인더온도(2)"} <= set(out.columns):
        both = (out["바인더온도(1)"].notna() & out["바인더온도(2)"].notna()
                & ~out["_무효_바인더온도(1)"] & ~out["_무효_바인더온도(2)"])
        out["바인더온도(평균)"] = ((out["바인더온도(1)"] + out["바인더온도(2)"]) / 2).where(both)
    # 작업일 — 오전 8시 경계(08:00 ~ 다음날 08:00 = 그 날). 기상청 일기온과 이 날로 잇는다.
    out["작업일"] = (out["_날짜"] - pd.Timedelta(hours=WORKDAY_START_H)).dt.normalize()
    wx = load_daily_weather()
    if not wx.empty:
        out = out.merge(wx[["작업일"] + list(DAILY_WEATHER_COLS)], on="작업일", how="left")
    out["공유"] = out["로트번호"].str.contains(",")
    out["로트번호"] = out["로트번호"].str.split(",")
    out = out.explode("로트번호")
    out["로트번호"] = out["로트번호"].str.strip()
    return out.reset_index(drop=True)


def load_sample_points() -> pd.DataFrame:
    """벽돌 1매(성형검사 ↔ 후공정 같은 샘플) 단위 — 로트 평균에 가려진 벽돌별 값."""
    sl = _run_json("sample_link", "sample_link.json")
    if not sl:
        return pd.DataFrame()
    raw = pd.DataFrame(sl["samples"], columns=sl["headers"])
    out = pd.DataFrame({
        "로트번호": raw["로트번호"].astype(str), "제품": raw["제품"],
        "의뢰번호": raw.get("제품검사의뢰번호"), "차수": raw.get("차수"),
        "원본파일": raw.get("G3_파일"), "엑셀행": raw.get("G3_엑셀행"),
        "_날짜": pd.to_datetime(raw["채취일시"], errors="coerce"),
    })
    for c, lab in SAMPLE_COLS.items():
        if c in raw.columns:
            out[lab] = pd.to_numeric(raw[c], errors="coerce")
    return out


def load_shot_points() -> pd.DataFrame:
    """성형 1타 단위 — 성형 원본의 유효 타 전부(비가동 0행·조정품 제외). 충진깊이·성형치수·충진비율.

    대기시간 산출물(대기시간을 추정한 67% 만)과 달리 성형 원본 전 타를 담는다.
    원본파일·설비명은 산출물에 번호로 저장돼 있어(용량) 목록으로 되돌린다.
    """
    sf = _run_json("shot_fill", "shot_fill.json")
    if not sf:
        return pd.DataFrame()
    raw = pd.DataFrame(sf["shots"], columns=sf["shot_headers"])
    return _shot_frame(raw, sf.get("files", []), sf.get("equipment_names", []))


def _shot_frame(raw: pd.DataFrame, files, names, pre: pd.DataFrame | None = None) -> pd.DataFrame:
    """성형 1타 원 표 → 화면 표. pre = 조회용 DB 가 미리 계산한 상대충진(타) · _무효_충진비율(타)(전체 타 기준)."""
    out = pd.DataFrame({
        "로트번호": raw["로트번호"].astype(str), "제품": raw["제품"],
        "표준shape": raw["표준shape"], "설비코드": raw["설비코드"].astype(str),
        "성형기": raw["설비명"].map(lambda i: names[i] if isinstance(i, (int, float)) and names else i),
        "원본파일": raw["원본파일"].map(lambda i: files[i] if isinstance(i, (int, float)) and files else i),
        "엑셀행": raw["엑셀행"],
        "_날짜": pd.to_datetime(raw["성형시각"], errors="coerce"),
        "로트전환후_순번": raw["로트전환후_순번"],
    })
    for c, lab in SHOT_COLS.items():
        if c in raw.columns:
            out[lab] = pd.to_numeric(raw[c], errors="coerce")
    # 상대 충진 = 그 타 충진비율 / 같은 제품·형상 충진비율 중앙값. 형상마다 충진비율 수준이 달라
    # (형상 중앙값 1.33~3.28) 한 축에서 비교하려면 형상 기준으로 맞춘다(2026-11-09 사용자 지시).
    if pre is not None:
        # 조회용 DB(C1): 고른 로트만 꺼냈으므로 중앙값을 여기서 다시 내면 안 된다 — 전체 타로 미리 낸 값을 쓴다
        out["상대충진(타)"] = pre["상대충진(타)"].to_numpy()
        out["_무효_충진비율(타)"] = pre["_무효_충진비율(타)"].astype(bool).to_numpy()
        out["_무효_상대충진(타)"] = out["_무효_충진비율(타)"]
    elif "충진비율(타)" in out:
        med = out.groupby(["제품", "표준shape"])["충진비율(타)"].transform("median")
        out["상대충진(타)"] = out["충진비율(타)"] / med.where(med > 0)
        # 이상치: 형상 대비 ×1.3 초과 또는 ×(1/1.3) 미만 — 그래프에서만 숨긴다(사용자 지시 '엄격').
        # 크게 벗어난 타의 97% 는 충진깊이만 튄 것(성형치수 정상) — 센서 순간 이상으로 본다.
        bad = (out["상대충진(타)"] > FILL_REL_CAP) | (out["상대충진(타)"] < 1 / FILL_REL_CAP)
        out["_무효_충진비율(타)"] = bad.fillna(False)
        out["_무효_상대충진(타)"] = out["_무효_충진비율(타)"]
    return out


# ---------------------------------------------------------------- 성형 1타 조회용 파일 (C1, 2026-12-10 · 12-11 Parquet, 사용자 승인)
# run 안 shot_fill/shot_fill.parquet · shot_wait.parquet · shot_points_meta.json(analysis_pipeline/shot_db_build).
# 있으면 고른 로트의 타만 읽는다 — JSON 전체(172MB · 61MB)를 읽고 거르던 것과 같은 결과(꺼내는 범위 = 고른 로트의 타 전부,
# 줄 순서 = JSON 순서 = _rowid). 없으면(예전 run) None 을 돌려 JSON 길로 간다. 시험 때만 FUTUREM_SHOT_DB(폴더)로 자리를 바꾼다.
SHOT_META_NAME = "shot_points_meta.json"


def shot_db_path() -> Path | None:
    """조회용 파일이 든 폴더(meta 가 있으면). 없으면 None."""
    import os
    env = os.environ.get("FUTUREM_SHOT_DB")
    d = Path(env) if env else (_current_run() / "shot_fill" if _current_run() else None)
    return d if d and (d / SHOT_META_NAME).exists() and (d / "shot_fill.parquet").exists() else None


def _shot_meta(d: Path) -> dict:
    return json.loads((d / SHOT_META_NAME).read_text(encoding="utf-8"))


def _shot_read(d: Path, table: str, lots, cap: float | None = None) -> pd.DataFrame:
    """고른 로트의 줄만(Parquet 행 거르기) · JSON 순서로. cap 이 있으면 혼련물대기시간h ≤ cap 도."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.dataset as ds
    dset = ds.dataset(str(d / f"{table}.parquet"), format="parquet")
    flt = None
    if lots is not None:   # 빈 목록도 글자 꼴로(빈 결과) — 꼴 없는 빈 목록은 pyarrow 가 거절한다
        flt = pc.field("로트번호").isin(pa.array([str(x) for x in lots], type=pa.string()))
    if cap is not None:
        c = pc.field("혼련물대기시간h") <= cap
        flt = c if flt is None else (flt & c)
    t = dset.to_table(filter=flt)
    frame = t.to_pandas()
    return frame.sort_values("_rowid", kind="stable").drop(columns="_rowid").reset_index(drop=True)


def load_shot_points_db(lots) -> pd.DataFrame | None:
    """성형 1타 — 조회용 파일에서 고른 로트만. 화면 표 꼴은 load_shot_points 와 같다. 파일 없으면 None."""
    d = shot_db_path()
    if d is None:
        return None
    m = _shot_meta(d)["shot_fill"]
    raw = _shot_read(d, "shot_fill", lots)
    pre = raw[["상대충진(타)", "_무효_충진비율(타)"]]
    raw = raw[m["shot_headers"]]
    out = _shot_frame(raw, m.get("files", []), m.get("equipment_names", []), pre=pre)
    if out.empty:   # 번호 → 이름 되돌림 · 날짜 꼴은 빈 표에서 정해지지 않는다 — JSON 길의 빈 표와 같은 꼴로
        out = out.astype({"성형기": "str", "원본파일": "str", "_날짜": "datetime64[us]"})
    return out


def load_knead_wait_db(lots, cap: float) -> dict | None:
    """혼련물 대기시간 — 조회용 파일에서 고른 로트 · 재고 상한 이하만. load_knead_wait 와 같은 dict 꼴
    (shots = 이미 거른 줄). 파일 없으면 None. lots=None 이면 로트로 거르지 않는다(지금 블록과 같음)."""
    d = shot_db_path()
    if d is None:
        return None
    m = dict(_shot_meta(d)["shot_wait"])
    frame = _shot_read(d, "shot_wait", lots, cap)
    out = frame[m["shot_headers"]].copy()
    # 상대충진(타)(2026-12-15 사용자 요청 — 대기시간 → 상대충진 그래프): 성형 1타 표의 값을 그대로 붙인다(새로 셈하지 않음 ·
    # 같은 제품 · 형상 충진비율 중앙값 대비 · 전체 타 기준). 열쇠 = 로트 · 설비 · 성형시각 · 성형순번 — 12-15 실측 짝 100% · 중복 0.
    rel = _shot_read(d, "shot_fill", lots)[["로트번호", "설비코드", "성형시각", "성형순번", "상대충진(타)", "_무효_충진비율(타)"]]
    key = ["로트번호", "설비코드", "성형시각", "성형순번"]
    out["_순"] = range(len(out))
    a_ = out.assign(성형순번=pd.to_numeric(out["성형순번"], errors="coerce").round().astype("Int64"))
    b_ = rel.assign(성형순번=pd.to_numeric(rel["성형순번"], errors="coerce").astype("Int64")).drop_duplicates(key)
    for c in ("로트번호", "설비코드", "성형시각"):
        a_[c] = a_[c].astype(str); b_[c] = b_[c].astype(str)
    j = a_[key + ["_순"]].merge(b_, on=key, how="left").sort_values("_순")
    out["상대충진(타)"] = j["상대충진(타)"].to_numpy()
    out["_무효_상대충진(타)"] = j["_무효_충진비율(타)"].fillna(0).astype(bool).to_numpy()
    m["shots"] = out.drop(columns="_순")
    return m


def knead_wait_meta() -> dict | None:
    """대기시간 산출물의 표 밖 정보(scope 등)만 — 재고 상한을 먼저 알아야 거를 수 있다. 파일 없으면 None."""
    d = shot_db_path()
    return _shot_meta(d).get("shot_wait") if d else None


# 제품검사 1시료(product_inspection 산출물) 측정 항목 — 산출물 열 이름 그대로(물성 4 · 화학 8).
INSPECTION_ITEMS = ["기공률", "부피비중", "압축강도", "열간곡강도",
                    "MgO", "F.C", "T.C", "Al2O3", "SiO2", "CaO", "Fe2O3", "Ig-loss"]


def load_product_inspection() -> dict:
    """제품검사 시료 단위 산출물 — 로트 연결 여부와 관계없이 모든 시료(2026-11-30 ①).

    시료마다 그 시료에 적용한 규격(하한·상한)과 항목별 판정이 산출물에 들어 있다(판정은 파이프라인이 낸 값 그대로).
    돌려주는 것: samples(DataFrame) · spec_history(DataFrame, 재질·항목별 규격 구간) · scope · rules. 없으면 {}.
    """
    pi = _run_json("product_inspection", "product_inspection.json")
    if not pi:
        return {}
    s = pd.DataFrame(pi["samples"], columns=pi["headers"])
    for c in ("의뢰번호", "자재코드", "로트번호", "원본LotNo", "검사차수"):
        if c in s.columns:
            s[c] = s[c].fillna("").astype(str)  # 문자열 유지 · 앞자리 0 보존
    for c in ("의뢰일시", "채취일", "검사일"):
        if c in s.columns:
            s[c] = pd.to_datetime(s[c], errors="coerce")
    for it in INSPECTION_ITEMS:
        for c in (it, f"{it}_하한", f"{it}_상한"):
            if c in s.columns:
                s[c] = pd.to_numeric(s[c], errors="coerce")
    sh = pd.DataFrame(pi.get("spec_history", []), columns=pi.get("spec_history_headers", []))
    return {"samples": s, "spec_history": sh, "scope": pi.get("scope", {}),
            "rules": pi.get("rules", []), "rule_headers": pi.get("rule_headers", ["구분", "적용기준"])}


def load_spc_alarm() -> dict:
    """3σ 조기경보 산출물(run/alarm/spc_alarm.json · 2026-12-14). 없으면(예전 run) {}.
    시험 때만 환경변수 FUTUREM_SPC_JSON(파일)으로 자리를 바꾼다. 돌려주는 것: summary · params · alarms · units · r3 · chart
    (목록은 DataFrame) + verification."""
    import os
    env = os.environ.get("FUTUREM_SPC_JSON")
    if env:
        fp = Path(env)
    else:
        run = _current_run()
        fp = run / "alarm" / "spc_alarm.json" if run else None
    if not fp or not fp.exists():
        return {}
    d = json.loads(fp.read_text(encoding="utf-8"))
    vf = fp.with_name("spc_alarm_verify.json")
    out = {"summary": d.get("summary", {}), "params": d.get("params", {}),
           "verification": json.loads(vf.read_text(encoding="utf-8")).get("verification", []) if vf.exists() else []}
    out["lots"] = d.get("lots", [])            # 로트 목록(이벤트 · 전체 의뢰 · 2026-12-16 (나)) — 기간 셈은 lot_view
    out["cases"] = d.get("cases", [])          # 건(대표 의뢰로 합친 묶음 · 2026-12-15) — 항목 목록이 들어 있어 dict 그대로
    for k in ("alarms", "units", "r3", "chart", "monthly", "plant_month"):
        df = pd.DataFrame(d.get(k, []))
        for c in ("의뢰번호", "자재코드", "로트번호", "로트연결"):   # 로트번호 = 문자열 그대로(12-16)
            if c in df.columns:
                df[c] = df[c].fillna("").astype(str)
        out[k] = df
    return out


def load_quality_specs() -> dict:
    """analysis_pipeline/quality_specs.json — 확정 규격(min/max) + 미확정 목록."""
    fp = PROJECT / "analysis_pipeline" / "quality_specs.json"
    if fp.exists():
        return json.loads(fp.read_text(encoding="utf-8"))
    return {"specs": {}, "pending": []}


def load_process_ranges() -> dict:
    """analysis_pipeline/process_ranges.json — 조건 관리범위 후보.

    규격(quality_specs)과 다르다. 규격은 '제품이 만족해야 하는 기준' 이고
    이것은 '잘 나온 로트의 조건을 역추적한 후보' 다 — 인과 검증 전이므로
    설정 지시가 아니라 감시 기준으로 쓴다.
    """
    fp = PROJECT / "analysis_pipeline" / "process_ranges.json"
    if fp.exists():
        return json.loads(fp.read_text(encoding="utf-8"))
    return {}


def run_paths() -> dict:
    """현재 run 의 주요 산출물 경로 (없으면 None)."""
    run = _current_run()
    def _p(*parts):
        p = run.joinpath(*parts) if run else None
        return str(p) if p and p.exists() else None
    return {
        "run_dir": str(run) if run else None,
        "manifest": _p("manifest.json"),
        "dataset": _p("dataset", "analysis_dataset.json"),
        "model_results": _p("models", "model_results.json"),
        "current_pointer": str(PROJECT / "outputs" / "current.txt"),
    }


def read_source_hashes() -> list[dict]:
    """SOURCE_HASHES.sha256 파싱 → [{file, sha256}]. 원본 재접근 없음(해시 파일만)."""
    fp = PROJECT / "SOURCE_HASHES.sha256"
    if not fp.exists():
        return []
    rows = []
    for line in fp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, name = line.partition(" ")
        name = name.lstrip("*").strip()
        if digest and name:
            rows.append({"file": name, "sha256": digest})
    return rows


def load_model_results() -> dict:
    run = _current_run()
    cand = run / "models" / "model_results.json" if run else None
    if cand and cand.exists():
        return json.loads(cand.read_text(encoding="utf-8"))
    hits = sorted((PROJECT / "outputs").glob("run_*/models/model_results.json"))
    return json.loads(hits[-1].read_text(encoding="utf-8")) if hits else {}


def load_early_warning() -> dict:
    """현재 run 의 models/early_warning.json (최종 불량 조기 경보). 없으면 {}."""
    run = _current_run()
    cand = run / "models" / "early_warning.json" if run else None
    if cand and cand.exists():
        return json.loads(cand.read_text(encoding="utf-8"))
    hits = sorted((PROJECT / "outputs").glob("run_*/models/early_warning.json"))
    return json.loads(hits[-1].read_text(encoding="utf-8")) if hits else {}


def load_model_artifacts() -> dict:
    """현재 run 의 models/artifacts/*.joblib → {target: {pipeline, numeric, categorical, target}}.

    joblib 은 scikit-learn 의존성으로 이미 설치돼 있다. 로컬 파일만 읽으며 외부 접근 없음.
    각 파일은 train_models.py 가 전체 학습데이터로 적합한(best_pipe.fit(X, y)) Pipeline 이다.
    """
    run = _current_run()
    adir = run / "models" / "artifacts" if run else None
    if adir is None or not adir.exists():
        hits = sorted((PROJECT / "outputs").glob("run_*/models/artifacts"))
        adir = hits[-1] if hits else None
    if adir is None or not adir.exists():
        return {}
    import joblib

    out = {}
    for fp in sorted(adir.glob("*.joblib")):
        try:
            obj = joblib.load(fp)
        except Exception as exc:  # noqa: BLE001 - 손상 파일은 건너뛰고 화면에서 안내
            out[fp.stem] = {"error": f"{type(exc).__name__}: {exc}"}
            continue
        if isinstance(obj, dict) and "pipeline" in obj:
            out[obj.get("target", fp.stem)] = obj
    return out


def load_dataset() -> tuple[pd.DataFrame, dict]:
    path = find_dataset()
    if path is None:
        raise FileNotFoundError(
            "통합 Dataset을 찾을 수 없습니다. 먼저 `python run_pipeline.py` 를 실행하세요."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    df = pd.DataFrame(raw["dataset"], columns=raw["dataset_headers"])

    numeric_cols = []
    for col in df.columns:
        if col not in _DT_SET and any(h in col for h in NUMERIC_HINT):
            df[col] = pd.to_numeric(df[col], errors="coerce")
            numeric_cols.append(col)
    datetime_cols = []
    for col in DATETIME_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
            datetime_cols.append(col)

    # 생산시각: 생산시작 > 혼련최초시작 > G3최초채취
    df["_생산시각"] = df["생산시작"]
    df["_생산시각"] = df["_생산시각"].fillna(df["혼련최초시작"]).fillna(df["G3최초채취"])
    df["_월"] = df["_생산시각"].dt.to_period("M").astype(str).replace("NaT", pd.NA)

    # 충진비율 = 충진깊이 / 성형치수 (파생, 원본 미변경).
    # 충진깊이는 형상에 따라 62~291 로 4.7배 차이나서 형상을 섞으면 상관이 왜곡된다
    # (압축강도와 -0.08 로 부호가 뒤집힘). 치수로 나누면 그 교란이 줄어 +0.15 가 된다.
    # 형상 차이를 완전히 없애지는 못한다(형상 간 CV 22.3% → 15.1%).
    if "충진깊이_평균" in df.columns and "성형치수_평균" in df.columns:
        denom = df["성형치수_평균"].where(df["성형치수_평균"] > 0)
        df["충진비율"] = df["충진깊이_평균"] / denom
        if "충진비율" not in numeric_cols:
            numeric_cols.append("충진비율")
        # 상대충진 = 로트 충진비율 / 같은 제품·형상 로트들의 충진비율 중앙값 (LOG 41절 ⑧ 과 같은 정의).
        # 필터 전 Dataset 전체로 기준을 잡는다 — 필터에 따라 기준이 바뀌지 않게. 형상 로트 3개 미만이면 비움.
        # 성형 1타의 '상대충진(타)' 는 타 단위 중앙값이 기준이라 값이 조금 다를 수 있다.
        if {"제품", "표준shape"} <= set(df.columns):
            grp = df.groupby(["제품", "표준shape"], dropna=False)["충진비율"]
            med = grp.transform("median").where(grp.transform("count") >= FILL_REL_MIN_LOTS)
            df["상대충진"] = df["충진비율"] / med.where(med > 0)
            if "상대충진" not in numeric_cols:
                numeric_cols.append("상대충진")

    # 성형기(G2) — G2설비코드(MES 성형 설비코드)를 성형기 이름으로 바꿔 보이는 표시용 열(2026-11-17).
    # 대응표는 Dataset 안의 (G2설비코드, 성형기) 쌍에서 만든다 — 1:1 대응(B7 #1~#4). 코드가 비면 비워 둔다.
    # 계산 키(그룹 비교·demean)는 그대로 G2설비코드를 쓴다. 원본 값은 바꾸지 않는다.
    if {"G2설비코드", "성형기"} <= set(df.columns):
        code = df["G2설비코드"].fillna("").astype(str).str.strip()
        name = df["성형기"].fillna("").astype(str).str.strip()
        pairs = pd.DataFrame({"c": code, "n": name})
        pairs = pairs[(pairs.c != "") & (pairs.n != "")]
        code_name = pairs.groupby("c")["n"].agg(lambda s: s.value_counts().index[0]).to_dict()
        df["성형기(G2)"] = code.map(lambda c: code_name.get(c, c) if c else None)

    meta = {
        "path": str(path),
        "scope": raw.get("scope", {}),
        "rules": raw.get("rules", []),
        "rule_headers": raw.get("rule_headers", ["구분", "적용기준"]),
        "uncollected": raw.get("uncollected", []),
        "uncollected_headers": raw.get("uncollected_headers", ["변수", "분류", "상태", "비고"]),
        "verification": raw.get("verification", []),
        "verification_headers": raw.get("verification_headers", ["검증항목", "결과", "상세"]),
        "headers": raw["dataset_headers"],
        "numeric_cols": numeric_cols,
        "datetime_cols": datetime_cols,
    }
    return df, meta
