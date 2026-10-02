"""원본 갱신(기간 확장·제품 추가) 시 확장 영향 사전 점검.

`run_pipeline.py` 실행 전에 1회 돌려서:
  - 스키마 드리프트(열 이름 변경·누락) 여부
  - 그룹별 원본 행수 변화
  - 범주값(설비·재질·자재코드·배합·평가) 신규/삭제
  - 표준shape 매핑 상태(확인 필요 코드 수)
  - 날씨 커버리지·결측·연속성, 생산 시각이 날씨 범위 안에 있는지
을 한 화면으로 보고한다. `vocab_baseline.json` 과 대조해 "무엇이 달라졌나"만 압축 출력한다.

사용:
  python analysis_pipeline/expansion_check.py --config analysis_pipeline/config.json
  python analysis_pipeline/expansion_check.py --config ... --write-baseline   # 수용 후 기준선 갱신
  python analysis_pipeline/expansion_check.py --config ... --json             # 기계 판독용
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config
from analysis_pipeline.core import sources as core_sources
from analysis_pipeline import lot_feature_pipeline as lf
from analysis_pipeline.weather import load_weather

BASELINE_PATH = Path(__file__).resolve().parent / "vocab_baseline.json"

# (그룹, role) → 스냅샷에 담을 범주 컬럼
CATEGORICAL = {
    "group1": [("설비", "equipment"), ("재질", "quality"), ("자재코드", "material")],
    "group2": [("설비명", "equipment_name"), ("설비코드", "equipment"), ("자재코드", "code")],
    "group3": [("배합", "recipe_code"), ("평가", "evaluation")],
    "group4": [("배합", "recipe_name"), ("평가", "evaluation")],
    "dry_furnace": [("설비", "equipment")],
    "knead_psd": [("설비", "equipment"), ("배합", "recipe_code"),
                  ("검사유형", "inspect_type"), ("평가", "evaluation")],
    "material_cfmg": [("자재코드", "grade"), ("공급사", "supplier"), ("합부", "pass_fail")],
}


def _distinct(table, role, limit=400):
    if not table.has_role(role):
        return None
    i = table.index(role)
    seen = {}
    for _, row in table.iter_rows():
        v = row[i]
        if v in (None, ""):
            continue
        s = str(v).strip()
        if s:
            seen[s] = seen.get(s, 0) + 1
    return dict(sorted(seen.items(), key=lambda kv: -kv[1])[:limit])


def build_snapshot(cfg: dict) -> dict:
    snap = {"schema": {}, "rows": {}, "vocab": {}, "shape": {}, "weather": {}, "production": {}}

    # --- 그룹별 로드 + 범주값 ---
    for key in ("group1", "group2", "group3", "group4", "knead_psd", "material_cfmg", "dry_furnace"):
        if key not in cfg.get("sources", {}):
            continue  # 선택 소스 (미설정이면 건너뜀)
        schema = core_config.load_schema(key)
        files = core_config.source_files(cfg, key)
        try:
            tables = core_sources.load_source(files, schema, log=lambda m: None)
        except core_sources.SchemaError as exc:
            snap["schema"][key] = f"DRIFT: {exc}"
            continue
        snap["schema"][key] = "OK"
        snap["rows"][key] = sum(len(t.rows) for t in tables)
        merged: dict[str, dict] = {}
        for label, role in CATEGORICAL[key]:
            for t in tables:
                d = _distinct(t, role)
                if d is None:
                    merged.setdefault(label, None)
                    continue
                cur = merged.setdefault(label, {})
                if cur is None:
                    cur = merged[label] = {}
                for k, v in d.items():
                    cur[k] = cur.get(k, 0) + v
        snap["vocab"][key] = {
            lbl: (sorted(vals) if isinstance(vals, dict) else None)
            for lbl, vals in merged.items()
        }

    # --- 표준shape 매핑 ---
    try:
        g2, _ = lf.load_group2(cfg)
        g3 = lf.load_inspections(cfg, "group3", "sample_time")
        g4 = lf.load_inspections(cfg, "group4", "sample_date")
        rows, mapping, unclear = lf.build_mapping(cfg, g2, g3, g4)
        shapes = sorted({v["shape"] for v in mapping.values() if v["shape"]})
        unclear_codes = sorted(c for c, v in mapping.items() if v["status"] == "확인 필요")
        g2["_shape"] = g2["_code"].map(lambda x: mapping.get(x, {}).get("shape", ""))
        blank_lots = int(g2.loc[g2["_shape"] == "", "_lot"].nunique())
        snap["shape"] = {
            "g2_codes": len(mapping),
            "표준shape": shapes,
            "표준shape_수": len(shapes),
            "확인필요_코드": unclear_codes,
            "확인필요_수": len(unclear_codes),
            "shape공란_로트": blank_lots,
        }
        # 생산 시각 범위 (G2)
        t2 = g2["_time"].dropna()
        snap["production"]["g2_time"] = [str(t2.min()), str(t2.max())] if len(t2) else [None, None]
    except Exception as exc:  # noqa: BLE001
        snap["shape"] = {"error": f"{type(exc).__name__}: {exc}"}

    # --- G1 혼련 시각 범위 ---
    try:
        schema = core_config.load_schema("group1")
        tables = core_sources.load_source(core_config.source_files(cfg, "group1"), schema, log=lambda m: None)
        vals = []
        for t in tables:
            i = t.index("start")
            for _, row in t.iter_rows():
                v = pd.to_datetime(row[i], errors="coerce")
                if not pd.isna(v):
                    vals.append(v)
        snap["production"]["g1_start"] = [str(min(vals)), str(max(vals))] if vals else [None, None]
    except Exception as exc:  # noqa: BLE001
        snap["production"]["g1_start"] = [f"ERR {exc}", None]

    # --- 날씨 ---
    try:
        ordered, rep = load_weather.load_hourly(cfg, log=lambda m: None)
        snap["weather"] = {
            "files": len(rep["files"]),
            "station": rep["station"],
            "hours": rep["rows"],
            "span": [rep["first"], rep["last"]],
            "gap_count": rep["gap_count"],
            "missing_temp": rep["missing"].get("temp"),
            "missing_humidity": rep["missing"].get("humidity"),
            "conflicts": rep["conflicts"],
            "skipped_other_station": rep["skipped_other_station"],
        }
    except Exception as exc:  # noqa: BLE001
        snap["weather"] = {"error": f"{type(exc).__name__}: {exc}"}

    return snap


def _weather_covers_production(snap: dict) -> tuple[bool, list[str]]:
    w = snap.get("weather", {})
    notes = []
    if "error" in w or not w.get("span") or not w["span"][0]:
        return False, ["날씨 로드 실패 또는 범위 없음"]
    w0, w1 = pd.Timestamp(w["span"][0]), pd.Timestamp(w["span"][1])
    ok = True
    for label in ("g1_start", "g2_time"):
        span = snap.get("production", {}).get(label)
        if not span or not span[0] or "ERR" in str(span[0]):
            continue
        p0, p1 = pd.Timestamp(span[0]), pd.Timestamp(span[1])
        if p0 < w0:
            ok = False
            notes.append(f"{label} 시작 {p0} < 날씨 시작 {w0}")
        if p1 >= w1:
            ok = False
            notes.append(f"{label} 끝 {p1} >= 날씨 끝 {w1}")
    if w.get("gap_count"):
        ok = False
        notes.append(f"날씨 시간 갭 {w['gap_count']}건")
    if w.get("missing_temp") or w.get("missing_humidity"):
        ok = False
        notes.append(f"날씨 결측 기온 {w.get('missing_temp')} 습도 {w.get('missing_humidity')}")
    return ok, notes


def diff(cur: dict, base: dict | None) -> list[str]:
    out = []
    # 스키마
    for key, st in cur["schema"].items():
        if st != "OK":
            out.append(f"[스키마] {key}: {st}")
    if not any(v != "OK" for v in cur["schema"].values()):
        out.append("[스키마] 4개 그룹 전부 OK (열 변경·누락 없음)")

    if base is None:
        out.append("[기준선] vocab_baseline.json 없음 — 현재 상태만 표시. 수용 후 --write-baseline 실행")
    else:
        b_meta = base.get("meta", {})
        out.append(f"[기준선] {b_meta.get('note', '?')} ({b_meta.get('captured', '?')}) 와 대조")

    # 행수
    for key in ("group1", "group2", "group3", "group4", "knead_psd", "material_cfmg", "dry_furnace"):
        cn = cur["rows"].get(key)
        bn = (base or {}).get("rows", {}).get(key)
        if cn is None:
            continue
        if bn is None:
            out.append(f"[행수] {key}: {cn:,} (기준선 없음)")
        else:
            d = cn - bn
            out.append(f"[행수] {key}: {bn:,} → {cn:,} ({d:+,}, ×{cn / bn:.2f})" if bn else f"[행수] {key}: {cn:,}")

    # 범주값 신규/삭제
    for key in ("group1", "group2", "group3", "group4", "knead_psd", "material_cfmg", "dry_furnace"):
        for lbl, cvals in (cur["vocab"].get(key) or {}).items():
            if cvals is None:
                continue
            bvals = ((base or {}).get("vocab", {}).get(key) or {}).get(lbl)
            if bvals is None:
                out.append(f"[범주] {key}.{lbl}: {len(cvals)}종 (기준선 미스냅샷)")
                continue
            added = sorted(set(cvals) - set(bvals))
            removed = sorted(set(bvals) - set(cvals))
            if added or removed:
                msg = f"[범주] {key}.{lbl}: {len(bvals)}→{len(cvals)}종"
                if added:
                    msg += f"  신규 {added[:15]}"
                if removed:
                    msg += f"  사라짐 {removed[:15]}"
                out.append(msg)

    # shape
    sh = cur.get("shape", {})
    if "error" in sh:
        out.append(f"[shape] 매핑 오류: {sh['error']}")
    else:
        bshapes = set((base or {}).get("shape", {}).get("표준shape", []) or [])
        added = sorted(set(sh["표준shape"]) - bshapes) if bshapes else []
        out.append(
            f"[shape] 표준shape {sh['표준shape_수']}종"
            + (f" (기준선 {len(bshapes)}, 신규 {added[:15]})" if bshapes else "")
        )
        flag = "⚠️ " if sh["확인필요_수"] else ""
        out.append(f"[shape] {flag}확인 필요 코드 {sh['확인필요_수']}개"
                   + (f" {sh['확인필요_코드'][:10]}" if sh["확인필요_수"] else "")
                   + f", shape공란 로트 {sh['shape공란_로트']}개")

    # 날씨
    w = cur.get("weather", {})
    if "error" in w:
        out.append(f"[날씨] 오류: {w['error']}")
    else:
        out.append(f"[날씨] 파일 {w['files']}개, 지점 {w['station']}, {w['hours']:,}시간, "
                   f"{w['span'][0]} ~ {w['span'][1]}, 갭 {w['gap_count']}, "
                   f"결측 기온 {w['missing_temp']}/습도 {w['missing_humidity']}, 충돌 {w['conflicts']}")
    ok, notes = _weather_covers_production(cur)
    out.append(f"[날씨↔생산] {'✅ 생산 시각 전부 날씨 범위 내' if ok else '⚠️ ' + '; '.join(notes)}")

    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="analysis_pipeline/config.json")
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--note", default="", help="--write-baseline 시 meta.note 로 기록")
    args = ap.parse_args()

    cfg = core_config.load_config(args.config)
    cur = build_snapshot(cfg)

    if args.write_baseline:
        cur["meta"] = {
            "captured": pd.Timestamp.now().strftime("%Y-%m-%d"),
            "note": args.note or "원본 갱신 수용 후 기준선",
            "config": args.config,
        }
        BASELINE_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"기준선 기록: {BASELINE_PATH}")
        return 0

    base = json.loads(BASELINE_PATH.read_text(encoding="utf-8")) if BASELINE_PATH.exists() else None

    if args.json:
        print(json.dumps({"current": cur, "findings": diff(cur, base)}, ensure_ascii=False, indent=2))
        return 0

    print("=" * 72)
    print("확장 영향 점검  (run_pipeline 실행 전)")
    print("=" * 72)
    for line in diff(cur, base):
        print(line)
    print("-" * 72)
    drift = any(v != "OK" for v in cur["schema"].values())
    sh_flag = cur.get("shape", {}).get("확인필요_수", 0)
    w_ok, _ = _weather_covers_production(cur)
    verdict = "OK — E4 진행 가능" if (not drift and not sh_flag and w_ok) else "확인 필요 — 위 ⚠️ 항목 점검"
    print(f"판정: {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
