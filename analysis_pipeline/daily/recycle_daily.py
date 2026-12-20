"""재생원료 수불(파연와 · 폐배토) 매일 갱신 — 2026-12-16 사용자 승인.

SAP 자재 이동(MSEG · MKPF)을 BI-Matrix 로 읽기 조회해 `outputs/recycle_ledger/recycle_ledger.json` 을 갱신한다.
- 조회 범위 = **지난달 · 이번 달만**(사용자 결정). 그 앞 달은 지금 파일의 행을 그대로 둔다(월 마감 뒤 수정은 지난달까지 받음).
- 실패하면 **재생원료만 지난 판 유지**(사용자 결정) — 매일 갱신 전체는 멈추지 않는다. 결과는 dict 로 돌려준다.
- 세션: 수집과 같은 `ep_guard.refresh()`(평소 Edge 쿠키 → 예약 실행만 사람 없는 자동 로그인) 파일을 `MAILBOX_COOKIES` 로 넘긴다.
  새 로그인 창을 열지 않는다(memory ep-no-new-login). 스킬 bi-matrix-data 의 `bim.py sql` 을 그대로 부른다(스킬 파일은 고치지 않음).
- 원본 응답 = `raw/sap/recycle/<날짜>/{gen,use}.json` + `fetch_log.sha256` (나중에 되짚기).
- 관문: 두 조회 성공 · 지난달 이전 행은 손대지 않음 · 받은 두 달 합이 지금 파일보다 50% 넘게 줄지 않음(마감 전 이번 달은 빼고 셈).

손 실행: python -X utf8 -m analysis_pipeline.daily.recycle_daily [--dry-run] [--today YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
PY = os.environ.get("FUTUREM_PYTHON") or str(PROJECT / ".venv" / "Scripts" / "python.exe")


def skill_python() -> str:
    """스킬 bi-matrix-data 를 돌릴 파이썬 — 그 스킬은 `cryptography` 가 있어야 한다(프로젝트 .venv 에는 없음 · 12-16 확인).
    차례: FUTUREM_SKILL_PYTHON → cryptography 가 있는 PATH 의 python → FUTUREM_PYTHON / .venv(이때는 조회가 실패해 지난 판 유지)."""
    cands = [os.environ.get("FUTUREM_SKILL_PYTHON"), shutil.which("python"), shutil.which("py"), PY]
    for c in [c for c in cands if c]:
        try:
            if subprocess.run([c, "-c", "import cryptography"], capture_output=True, timeout=60).returncode == 0:
                return c
        except (OSError, subprocess.TimeoutExpired):
            continue
    return PY
LEDGER = PROJECT / "outputs" / "recycle_ledger" / "recycle_ledger.json"
RAW = PROJECT / "raw" / "sap" / "recycle"
SKILLS = Path(os.environ.get("FUTUREM_SKILLS") or (Path.home() / ".claude" / "skills"))
BIM = SKILLS / "bi-matrix-data" / "scripts" / "bim.py"
DROP_LIMIT = 0.5

GEN_SQL = ("SELECT S.MATNR, SUBSTR(K.BUDAT,1,6) P, S.BWART, S.LGORT, SUM(S.MENGE) QTY FROM CSAP.MSEG S "
           "JOIN CSAP.MKPF K ON K.MANDT=S.MANDT AND K.MBLNR=S.MBLNR AND K.MJAHR=S.MJAHR "
           "WHERE S.MANDT='100' AND S.MJAHR IN ({years}) AND K.BUDAT BETWEEN '{d0}' AND '{d1}' "
           "AND (S.MATNR LIKE 'CREMGOC%' OR S.MATNR='CRECYCLE' OR S.MATNR='RCBL') AND S.BWART IN ('901','902','917','918') "
           "GROUP BY S.MATNR, SUBSTR(K.BUDAT,1,6), S.BWART, S.LGORT")
USE_SQL = ("SELECT I.MATNR IN_MAT, SUBSTR(K.BUDAT,1,6) P, I.BWART, I.LGORT, NVL(G.MATNR,'-') OUT_MAT, SUM(I.MENGE) QTY "
           "FROM CSAP.MSEG I JOIN CSAP.MKPF K ON K.MANDT=I.MANDT AND K.MBLNR=I.MBLNR AND K.MJAHR=I.MJAHR "
           "LEFT JOIN (SELECT DISTINCT MANDT, AUFNR, MATNR FROM CSAP.MSEG WHERE MANDT='100' AND BWART='901' "
           "AND MJAHR IN ({gyears}) AND MATNR LIKE 'M%') G ON G.MANDT=I.MANDT AND G.AUFNR=I.AUFNR "
           "WHERE I.MANDT='100' AND I.MJAHR IN ({years}) AND K.BUDAT BETWEEN '{d0}' AND '{d1}' AND I.BWART IN ('261','262') "
           "AND (I.MATNR='CRECYCLE' OR I.MATNR LIKE 'CREMGOC_4-%') "
           "GROUP BY I.MATNR, SUBSTR(K.BUDAT,1,6), I.BWART, I.LGORT, NVL(G.MATNR,'-')")


def months(today: dt.date) -> tuple[str, str, dt.date]:
    """(지난달 YYYYMM, 이번 달 YYYYMM, 지난달 1일)."""
    first = today.replace(day=1)
    prev = (first - dt.timedelta(days=1)).replace(day=1)
    return f"{prev:%Y%m}", f"{first:%Y%m}", prev


def rows_from(gen: list, use: list) -> list:
    """SAP 응답 → 화면 행 [원료, 항목, 공장, 제품, 기간, t] — outputs/analysis_20261210_recycle_volume/export_dashboard_data.py 와 같은 셈."""
    from collections import defaultdict
    acc = defaultdict(float)
    sign = {"901": 1, "902": -1, "261": 1, "262": -1}
    for r in gen:
        m, b, p, q = r["MATNR"], r["BWART"], r["P"], float(r["QTY"] or 0) / 1000
        key = {"CREMGOC_4-_6": ("파연와", "생산입고", "B6"), "CREMGOC_4-_2": ("파연와", "생산입고", "B7"),
               "CRECYCLE": ("폐배토", "생산입고", "B6 TANK (B6 · B7 공용)")}.get(m)
        if key and b in ("901", "902"):
            acc[key + ("", p)] += q * sign[b]
        elif m == "RCBL" and b == "917":
            acc[("파연와", "원물 입고(참고)", "공장 구분 없음", "", p)] += q
    for r in use:
        b = r["BWART"]
        if b not in ("261", "262"):
            continue
        out = str(r["OUT_MAT"] or "")
        raw = "폐배토" if r["IN_MAT"] == "CRECYCLE" else "파연와"
        plant = {"_2": "B7", "_6": "B6"}.get(out[-2:], "용도 미확인")
        prod = out[1:].rsplit("_", 1)[0] if out.startswith("M") and out[-2:] in ("_2", "_6") else "용도 미확인"
        acc[(raw, "혼련 출고", plant, prod, r["P"])] += float(r["QTY"] or 0) / 1000 * sign[b]
    return [list(k) + [round(v, 3)] for k, v in acc.items()]


def bim_sql(sql: str, out: Path, ep_file: Path) -> None:
    """bim.py sql 한 번 — 결과를 out(.json)에 쓴다. 실패면 RuntimeError(말 그대로)."""
    env = {**os.environ, "MAILBOX_COOKIES": str(ep_file), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([skill_python(), "-X", "utf8", "-I", str(BIM), "sql", sql, "--out", str(out)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600, env=env)
    try:
        ans = json.loads(done.stdout.strip() or "{}")
    except json.JSONDecodeError:
        ans = {}
    if done.returncode != 0 or "error" in ans or not out.exists():
        why = ans.get("message") or (done.stderr.strip().splitlines() or [f"종료 {done.returncode}"])[-1]
        raise RuntimeError(f"BI-Matrix 조회 실패(종료 {done.returncode}): {str(why)[:300]}")


def update(today: dt.date | None = None, dry_run: bool = False) -> dict:
    """한 번 갱신. 반환 = {"결과": "갱신" | "지난 판 유지" | "시험", "까닭": …, …}. 예외를 밖으로 내지 않는다."""
    today = today or dt.date.today()
    res = {"시작": dt.datetime.now().isoformat(timespec="seconds")}
    try:
        if not LEDGER.exists():
            return {**res, "결과": "지난 판 유지", "까닭": f"지금 파일이 없다({LEDGER.name}) — 두 달만 받아서는 만들 수 없다"}
        doc = json.loads(LEDGER.read_text(encoding="utf-8"))
        pm, cm, d0 = months(today)
        res["받은_달"] = [pm, cm]
        sys.path.insert(0, str(PROJECT))
        from analysis_pipeline.collect import ep_guard
        ep_file = ep_guard.refresh()                       # 평소 Edge → (예약만) 사람 없는 자동 로그인 · 못 서면 EpNotStanding
        day = RAW / f"{today:%Y%m%d}"
        day.mkdir(parents=True, exist_ok=True)
        yrs = ",".join(f"'{y}'" for y in sorted({d0.year, today.year}))
        gyrs = ",".join(f"'{y}'" for y in sorted({d0.year - 1, d0.year, today.year}))   # 출고 오더가 지난해에 열린 경우
        rng = dict(years=yrs, gyears=gyrs, d0=f"{d0:%Y%m%d}", d1=f"{today:%Y%m%d}")
        bim_sql(GEN_SQL.format(**rng), day / "gen.json", ep_file)
        bim_sql(USE_SQL.format(**rng), day / "use.json", ep_file)
        with open(day / "fetch_log.sha256", "w", encoding="utf-8") as fo:
            for n in ("gen.json", "use.json"):
                fo.write(f"{hashlib.sha256((day / n).read_bytes()).hexdigest()}  {n}  {dt.datetime.now():%Y-%m-%dT%H:%M:%S}\n")
        gen = json.loads((day / "gen.json").read_text(encoding="utf-8"))
        use = json.loads((day / "use.json").read_text(encoding="utf-8"))
        new = [r for r in rows_from(gen, use) if r[4] in (pm, cm)]
        old = doc["rows"]
        keep = [r for r in old if str(r[4]) not in (pm, cm)]
        # 관문 — 지난달 합이 지금 파일보다 크게 줄면(조회 반쪽 · 서버 이상) 바꾸지 않는다. 이번 달은 마감 전이라 셈에서 뺀다.
        def total(rs, p): return sum(abs(float(r[5])) for r in rs if str(r[4]) == p)
        o, n = total(old, pm), total(new, pm)
        res["관문"] = {"지난달": pm, "지금_합t": round(o, 1), "새_합t": round(n, 1), "행": [len(old), len(keep) + len(new)]}
        if o > 0 and n < o * (1 - DROP_LIMIT):
            return {**res, "결과": "지난 판 유지", "까닭": f"지난달({pm}) 합이 {o:,.1f} → {n:,.1f} t 로 {DROP_LIMIT:.0%} 넘게 줄었다"}
        if not new:
            return {**res, "결과": "지난 판 유지", "까닭": "받은 두 달에 행이 하나도 없다"}
        doc["rows"] = keep + new
        doc["as_of"] = f"{today:%Y-%m-%d}"
        doc["built"] = dt.datetime.now().isoformat(timespec="seconds")
        doc["period_note"] = f"기간 = YYYYMM(월별) · 매일 05:30 갱신 때 {pm} · {cm} 만 다시 받음(그 앞 달은 지난 판 그대로)"
        doc["notes"] = [n_ for n_ in doc.get("notes", []) if "자동 갱신이 없다" not in n_] + \
                       ["매일 05:30 갱신(Futurem_Daily) — 지난달 · 이번 달만 SAP 에서 다시 받는다. 실패하면 지난 판을 그대로 둔다."]
        if dry_run:
            return {**res, "결과": "시험", "새_행": len(new)}
        shutil.copy2(LEDGER, day / "recycle_ledger.before.json")
        tmp = LEDGER.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(LEDGER)
        return {**res, "결과": "갱신", "기준일": doc["as_of"], "새_행": len(new)}
    except Exception as exc:  # noqa: BLE001 — 재생원료가 안 돼도 매일 갱신은 이어 간다(사용자 결정 12-16)
        return {**res, "결과": "지난 판 유지", "까닭": f"{type(exc).__name__}: {str(exc)[:300]}"}
    finally:
        res["끝"] = dt.datetime.now().isoformat(timespec="seconds")


def main() -> int:
    ap = argparse.ArgumentParser(description="재생원료 수불 매일 갱신(지난달 · 이번 달)")
    ap.add_argument("--dry-run", action="store_true", help="조회 · 관문까지 — 파일은 안 바꿈")
    ap.add_argument("--today", help="기준일(시험용, 기본 오늘)")
    a = ap.parse_args()
    r = update(dt.date.fromisoformat(a.today) if a.today else None, dry_run=a.dry_run)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["결과"] in ("갱신", "시험") else 1


if __name__ == "__main__":
    sys.exit(main())
