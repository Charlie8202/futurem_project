"""품질관리 수집 DB(불소성 제품검사) 자체 검증 — 한 해씩. 읽기만 한다(원본 · DB 를 바꾸지 않는다).

기준(2026-12-04 사용자 결정 · 12-07 정정)
1 조회 완결성: 기간마다 성공 · 열쇠(의뢰번호 + 검사차수) 겹침 0 · 1월 · 7월 주 단위 합 = 달 조회
2 엑셀 대조: 같은 기간 사용자 엑셀(검사 All 추출본 · 커밋 G4)에 있는 불소성 시료가 DB 에 없으면 「누락」.
  짝지은 칸 값 차이는 **멈추지 않고 기록만**(12-04 사용자 결정 2). DB 에만 있는 시료는 건수만.
3 열 대응: 엑셀 열마다 DB 열을 화면 정의(q110207140.xfdl grid_Export)의 머리글로 짝짓는다.
4 보존: 원본 응답(xml.gz)에서 다시 풀어 DB 와 같은가(앞자리 0 · 빈칸 · 값 글자 그대로).
5 DRM: 저장 파일 머리 DRMONE 없음.

실행: python -X utf8 -m analysis_pipeline.collect.verify_product_inspect --year 2026
결과: raw/qm/product_inspect_unfired/verify_<연도>.json (값 차이 목록 포함)
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import re
import sqlite3
import sys
from pathlib import Path

from analysis_pipeline.collect import collect_product_inspect as C
from analysis_pipeline.collect import qm_client
from analysis_pipeline.core import g4_all
from analysis_pipeline.core import sources as S

PROJECT = C.PROJECT
EXTRACT = PROJECT / "outputs" / "_drm_extract"

# 기존 G4 머리글(정규화) → DB 열. 화면 정의 머리글로 짝지은 것에, 머리글이 화면과 다른 칸(엑셀이 붙인 이름)만 손으로 더한다.
MANUAL = {
    "No": None,                       # 엑셀 줄 번호 — 데이터 아님
    "검사 차수": "INSPT_SEQ",
    "의뢰구분": "AUTO_FG",
    "재검사 의뢰횟수": "REREQ_CNT",
    "재검사": "REREQ_NM",
    "비고": "RMRK",
    "건조 시간": "FCE_IN_STY_HOUR",
}


def _num(v):
    """비교용 — 숫자로 읽히면 숫자(엑셀이 숫자로, DB 는 글자로 든다), 아니면 앞뒤 공백 뺀 글자. 빈칸은 None."""
    if v is None:
        return None
    t = str(v).strip()
    if t == "":
        return None
    try:
        return round(float(t), 6)
    except ValueError:
        return t


def screen_map(q: qm_client.Qm) -> dict:
    """화면 정의의 grid_Export(엑셀 내려받기 칸) 머리글 → DB 열. 서식 여럿이면 처음 짝을 쓴다."""
    s = q.screen_file(C.SCREEN)
    g = re.search(r'<Grid id="grid_Export"(.*?)</Grid>', s, re.S).group(1)

    def cells(b):
        return [dict(re.findall(r'(\w+)="([^"]*)"', c)) for c in re.findall(r'<Cell ([^>]*?)/?>', b)]

    out = {}
    for fid, body in re.findall(r'<Format id="([^"]+)">(.*?)</Format>', g, re.S):
        if not fid.startswith("format_val"):
            continue
        H = cells(re.search(r'<Band id="head">(.*?)</Band>', body, re.S).group(1))
        B = cells(re.search(r'<Band id="body">(.*?)</Band>', body, re.S).group(1))
        for b in B:
            t = b.get("text", "")
            if not t.startswith("bind:"):
                continue
            col = int(b.get("col", 0))
            names = [n for _, n in sorted((int(h.get("row", 0)), h.get("text", "")) for h in H
                     if int(h.get("col", 0)) <= col < int(h.get("col", 0)) + int(h.get("colspan", 1)))]
            names = [S.norm(n.replace("&#13;&#10;", " ")) for n in names if n]
            key = "__".join(names) if len(names) > 1 else (names[0] if names else "")
            out.setdefault(key, t[5:])
    return out


def legacy_heads() -> list:
    return S.combine_headers([g4_all.LEGACY_TOP, g4_all.LEGACY_SUB])


def excel_samples(year: int):
    """그 해 사용자 엑셀 시료 — 검사 All 추출본(All 양식 → 기존 G4 양식으로 바꿈) + 커밋 G4(M-25FR · MY-H53). 반환 {(의뢰, 차수): (출처, 행)}."""
    yy = f"{year % 100:02d}"
    out = {}
    srcs = sorted(EXTRACT.glob(f"4_검사_B7_All_{yy}*.xlsx.json"))
    for fp in srcs:
        rows = [r["value"] for r in json.load(open(fp, encoding="utf-8"))["rows"]]
        legacy, _ = g4_all.to_legacy_rows(rows)
        for r in legacy[2:]:
            k = g4_all.sample_key(r)
            out[(k[0], k[2])] = (fp.name, r)
    import io
    import subprocess
    import openpyxl
    committed = []
    for name in ("4_검사_B7_M-25FR.xlsx", "4_검사_B7_MY-H53.xlsx"):
        # 커밋본을 git 에서 바로 읽는다(작업 폴더 · 스냅숏 판은 DRM 이 다시 감쌀 수 있다 — core/snapshot.py 와 같은 길)
        cf = PROJECT / "_committed" / name   # 꾸러미(git 없는 PC)
        blob = cf.read_bytes() if cf.exists() and not (PROJECT / ".git").exists() else \
            subprocess.run(["git", "-C", str(PROJECT), "show", f"HEAD:{name}"], capture_output=True).stdout
        if blob[:2] == b"PK":
            committed.append((name, blob))
    for name, blob in committed:
        fp = type("F", (), {"name": name})()
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        for r in wb.active.iter_rows(min_row=3, values_only=True):
            r = list(r)
            if not r or r[0] in (None, "") or not str(r[0]).strip().isdigit():
                continue
            k = g4_all.sample_key(r)
            d = str(r[legacy_heads().index("의뢰일시")] or "")
            if d[:4] == str(year) or (len(k[0]) >= 2 and k[0][:2] == yy):
                out.setdefault((k[0], k[2]), (fp.name, r))
        wb.close()
    return out, [p.name for p in srcs] + [n for n, _ in committed]


def seq_key(v) -> str:
    t = _num(v)
    return "" if t is None else (str(int(t)) if isinstance(t, float) and t.is_integer() else str(t))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, required=True)
    args = ap.parse_args()
    y = args.year
    res = {"year": y, "checks": {}, "notes": []}
    con = sqlite3.connect(C.DB_PATH)

    # 1 조회 완결성
    prog = json.loads(C.PROGRESS.read_text(encoding="utf-8"))["done"]
    periods = {k: v for k, v in prog.items() if k.startswith(str(y))}
    expect = [f"{a:%Y%m%d}_{b:%Y%m%d}" for a, b in C.months(y, C.dt.date.today())]
    missing_p = [p for p in expect if p not in periods]
    splits = {k: v["split"] for k, v in periods.items() if v.get("split")}
    db_rows = {}
    for r, s, d, ff in con.execute("SELECT rqst_no, inspt_seq, data_json, first_fetch FROM qm_inspect"):
        row = json.loads(d)
        if str(row.get("RQST_DT", ""))[:4] == str(y):
            db_rows[(r, seq_key(s))] = row
    n_period = sum(v["rows"] for v in periods.values())
    res["checks"]["1_완결성"] = {"기간": len(periods), "빠진 기간": missing_p, "주 단위 기간": [k for k, v in periods.items() if v["mode"] == "week"],
                               "주 대조": splits, "기간 행 합": n_period, "DB 행(의뢰일 그 해)": len(db_rows),
                               "통과": not missing_p and all(v["same"] for v in splits.values())}
    non_unfired = sum(1 for v in db_rows.values() if v.get("PROD_GR") != "20")
    res["checks"]["1_완결성"]["불소성 아닌 행"] = non_unfired
    res["checks"]["1_완결성"]["통과"] &= non_unfired == 0

    # 3 열 대응
    q = qm_client.Qm()
    smap = screen_map(q)
    heads = legacy_heads()
    colmap = {}
    for i, h in enumerate(heads):
        key = h
        if h in MANUAL:
            colmap[i] = MANUAL[h]
        elif key in smap:
            colmap[i] = smap[key]
        else:
            alt = key.split("__")[-1]
            hit = [v for k, v in smap.items() if k.split("__")[-1] == alt]
            colmap[i] = hit[0] if len(hit) == 1 else None
    # 2 엑셀 대조
    xs, files = excel_samples(y)
    xs_unfired = {k: v for k, v in xs.items() if S.norm(v[1][heads.index("제품구분")]) in ("불소성", "")}
    only_x = sorted(k for k in xs_unfired if k not in db_rows)
    only_db = [k for k in db_rows if k not in xs]
    diffs = []
    unmatched_with_data = collections.Counter()
    compared = 0
    for k, (src, r) in xs_unfired.items():
        d = db_rows.get(k)
        if d is None:
            continue
        for i, c in colmap.items():
            xv = _num(r[i]) if i < len(r) else None
            if c is None:
                if xv is not None and heads[i] != "No":
                    unmatched_with_data[heads[i]] += 1
                continue
            compared += 1
            if xv != _num(d.get(c)):
                diffs.append({"key": list(k), "src": src, "head": heads[i], "col": c, "excel": r[i], "db": d.get(c)})
    # 누락 시료가 왜 없는지 — 제품구분 · 의뢰일
    miss_info = []
    for k in only_x[:200]:
        src, r = xs_unfired[k]
        miss_info.append({"key": list(k), "src": src, "자재코드": r[2], "제품구분": r[heads.index("제품구분")],
                          "의뢰일시": str(r[heads.index("의뢰일시")])})
    res["checks"]["2_엑셀대조"] = {"엑셀 파일": files, "엑셀 시료(불소성 · 구분 빈칸 포함)": len(xs_unfired),
                                 "엑셀 시료(전체)": len(xs), "누락(엑셀에만)": len(only_x), "누락 예": miss_info[:30],
                                 "DB 에만": len(only_db), "대조 칸": compared, "값 다른 칸": len(diffs),
                                 "값 다른 칸(머리글별)": dict(collections.Counter(d["head"] for d in diffs)),
                                 "통과(누락 0)": len(only_x) == 0}
    res["checks"]["3_열대응"] = {"짝 지은 엑셀 열": sum(1 for v in colmap.values() if v), "엑셀 열": len(heads),
                               "값 있는데 짝 없는 열": dict(unmatched_with_data), "통과": not unmatched_with_data,
                               "대응표": {heads[i]: c for i, c in colmap.items()}}
    # 4 보존 — 원본 응답 다시 풀기
    re_rows = {}
    bad_files = []
    for fid, raw in con.execute("SELECT fetch_id, raw_file FROM fetch_log WHERE d_from LIKE ?", (f"{y}-%",)):
        p = C.RAW_DIR / raw
        with gzip.open(p, "rb") as f:
            ans = C.qm_client.mes.parse_answer(f.read())
        for r in (ans["datasets"].get("findResult") or {}).get("rows", []):
            k = (r["RQST_NO"], seq_key(r["INSPT_SEQ"]))
            re_rows.setdefault(k, {}).update(r)
        with open(p, "rb") as f:
            if C.DRM_MARK in f.read(16):
                bad_files.append(raw)
    mism = 0
    for k, v in db_rows.items():
        rr = re_rows.get(k)
        if rr is None or any(rr.get(c) != v.get(c) for c in rr):
            mism += 1
    zero_lead = sum(1 for v in db_rows.values() for c in ("WKLY_PLAN_LOT_NO", "RQST_NO") if str(v.get(c) or "").startswith("0"))
    res["checks"]["4_보존"] = {"원본에서 다시 푼 시료": len([k for k in re_rows if k in db_rows]), "DB 와 다른 시료": mism,
                             "앞자리 0 값(로트 · 의뢰)": zero_lead, "통과": mism == 0}
    # 5 DRM
    dbd = C.DB_PATH.open("rb").read(16)
    res["checks"]["5_DRM"] = {"DRM 걸린 원본 파일": bad_files, "DB 머리 DRM": C.DRM_MARK in dbd, "통과": not bad_files and C.DRM_MARK not in dbd}
    # 변경 기록
    res["checks"]["변경기록"] = {"qm_inspect_change 행": con.execute("SELECT count(*) FROM qm_inspect_change").fetchone()[0]}
    # 재질별 시료 수(보고용)
    res["재질별 시료"] = dict(collections.Counter(str(v.get("MTRL_CD")).split("_")[0] for v in db_rows.values()).most_common())
    stop = not (res["checks"]["1_완결성"]["통과"] and res["checks"]["4_보존"]["통과"] and res["checks"]["5_DRM"]["통과"])
    res["멈춤 사유 있음"] = stop
    out = C.RAW_DIR / f"verify_{y}.json"
    out.write_text(json.dumps({**res, "값 차이 목록": diffs}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    brief = {k: {kk: vv for kk, vv in v.items() if kk not in ("대응표", "누락 예")} for k, v in res["checks"].items()}
    print(json.dumps(brief, ensure_ascii=False, indent=1, default=str))
    print("누락 예:", json.dumps(res["checks"]["2_엑셀대조"]["누락 예"][:10], ensure_ascii=False))
    print("결과:", out)
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
