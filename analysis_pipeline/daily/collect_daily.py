"""C3 매일 수집(2026-12-15 사용자 승인 · LOG 86 계획) — 어제까지 · 화면마다 다시 받기 기간만큼. 조회(읽기)만.

순서 = 12-14 수동 수집(raw/qm/run_update_1213.sh)과 같다: 제품검사 → 성형검사 · 입도 · 원료 → MES 성형 모니터링 ·
사용자재 · 건조로 → 기상청 → 배합이력. 수집 코드는 고치지 않고 그대로 부른다 — 다시 받을 기간만 진행 기록(progress.json)에서 지운다.

다시 받기 기간(LOG 86): 제품검사 30일(의뢰 → 검사 P90 16 · P99 26일) · 그 밖 품질관리 · MES 화면 7일 · 기상청 3일 · 배합이력 전체.
진행 기록 열쇠는 「달」 단위(YYYYMMDD_YYYYMMDD — 시작 = 그 달 1일(첫 달은 2023-01-01))라, 다시 받기 기간에 걸린 달의
열쇠를 모두 지운다(그 달 전체를 다시 받는다 — 하루 단위로 쪼개 받는 길은 수집 코드에 없다).

멈춤: 평소 Edge EP 로그인이 안 서면(종료 3) 그 자리에서 멈춘다(login.sh 안 부름 — 메모리 ep-no-new-login) ·
다른 오류도 그 화면에서 멈춘다. 앞 화면이 멈추면 뒤 화면을 시작하지 않는다(반쪽만 받은 원본으로 run 하지 않게).
지운 진행 기록은 지우기 전 판을 raw/qm/daily/<날짜>/progress_before/ 에 남긴다.

결과: outputs/daily/<날짜>/collect.json — {"상태": "완료"|"멈춤", "까닭", "화면": [...], "시작", "끝"} · 종료 코드 0 완료 · 3 EP · 1 그 밖.
실행: python -X utf8 -m analysis_pipeline.daily.collect_daily [--until 2026-12-14] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
PY = __import__("os").environ.get("FUTUREM_PYTHON") or str(PROJECT / ".venv" / "Scripts" / "python.exe")   # 꾸러미 = runtime\python
QM_SCREENS = ["molding_inspect", "knead_psd", "material_inbound", "mes_molding_monitor", "mes_knead_usage", "mes_dry_furnace"]
REFETCH_DAYS = {"product_inspect": 30, **{n: 7 for n in QM_SCREENS}, "kma": 3}
PROGRESS = {"product_inspect": PROJECT / "raw/qm/product_inspect_unfired/progress.json",
            **{n: PROJECT / f"raw/qm/{n}/progress.json" for n in QM_SCREENS}}
STDOUT = {"product_inspect": PROJECT / "raw/qm/product_inspect_unfired/run_stdout.log",
          **{n: PROJECT / f"raw/qm/{n}/run_stdout.log" for n in QM_SCREENS},
          "kma": PROJECT / "raw/kma/run_stdout.log", "mix_history": PROJECT / "raw/qm/mix_history/run_stdout.log"}


def months_touching(start: dt.date, end: dt.date) -> set[str]:
    """start ~ end 에 걸린 달(YYYYMM)."""
    out, d = set(), dt.date(start.year, start.month, 1)
    while d <= end:
        out.add(f"{d:%Y%m}")
        d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def clear_progress(name: str, until: dt.date, keep_dir: Path, dry: bool) -> list[str]:
    """다시 받기 기간에 걸린 달의 진행 기록 열쇠를 지운다. 반환 = 지운 열쇠."""
    p = PROGRESS[name]
    if not p.exists():
        return []
    prog = json.loads(p.read_text(encoding="utf-8"))
    months = months_touching(until - dt.timedelta(days=REFETCH_DAYS[name] - 1), until)
    drop = sorted(k for k in prog.get("done", {}) if k[:6] in months)
    if drop and not dry:
        keep_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, keep_dir / f"{name}.progress.json")
        for k in drop:
            prog["done"].pop(k)
        p.write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
    return drop


# 다시 해 볼 화면 — 기상청 API허브는 504(Gateway Timeout)가 가끔 난다(2026-12-15 시험 · 12-14 손 수집도 다시 해 봄).
# 품질관리 · MES 는 다시 하지 않는다 — 종료 3(EP)은 다시 해도 안 서고, 그 밖 오류는 수집 코드가 이미 주 · 하루로 쪼개 다시 해 봤다.
RETRY = {"kma": (3, 30)}


def run_step(name: str, cmd: list[str], dry: bool) -> dict:
    t0 = time.time()
    if dry:
        return {"화면": name, "명령": " ".join(cmd[2:]), "종료": None, "초": 0}
    tries, wait = RETRY.get(name, (1, 0))
    rc = None
    for i in range(tries):
        with open(STDOUT[name], "a", encoding="utf-8") as fo:
            fo.write(f"\n===== 매일 수집 {dt.datetime.now():%Y-%m-%d %H:%M:%S}" + (f" · 다시 {i}" if i else "") + " =====\n")
            fo.flush()
            rc = subprocess.run(cmd, cwd=PROJECT, stdout=fo, stderr=subprocess.STDOUT,
                                env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}).returncode
        if rc == 0:
            break
        if i + 1 < tries:
            time.sleep(wait)
    return {"화면": name, "명령": " ".join(cmd[2:]), "종료": rc, "초": round(time.time() - t0), "시도": i + 1}


def main() -> int:
    ap = argparse.ArgumentParser(description="C3 매일 수집 — 어제까지 · 다시 받기 기간만큼")
    ap.add_argument("--until", help="받을 마지막 날(기본 어제)")
    ap.add_argument("--dry-run", action="store_true", help="지울 진행 기록 · 부를 명령만 보이고 아무것도 안 함")
    ap.add_argument("--out", help="결과 파일(기본 outputs/daily/<오늘>/collect.json)")
    a = ap.parse_args()
    today = dt.date.today()
    until = dt.date.fromisoformat(a.until) if a.until else today - dt.timedelta(days=1)
    tag = f"{today:%Y%m%d}"
    out = Path(a.out) if a.out else PROJECT / "outputs" / "daily" / tag / "collect.json"
    keep = PROJECT / "raw" / "qm" / "daily" / tag / "progress_before"
    res = {"상태": "진행", "까닭": "", "받은_끝날": until.isoformat(), "시작": dt.datetime.now().isoformat(timespec="seconds"),
           "다시받기_일": REFETCH_DAYS, "화면": [], "dry_run": a.dry_run}

    def save(final=False):
        if a.dry_run:
            if final:
                print(json.dumps(res, ensure_ascii=False, indent=1))
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    years = sorted({until.year, (until - dt.timedelta(days=30)).year}, reverse=True)
    steps = [("product_inspect", [PY, "-X", "utf8", "-u", "-m", "analysis_pipeline.collect.collect_product_inspect",
                                  "--years", *map(str, years), "--today", until.isoformat()])]
    steps += [(n, [PY, "-X", "utf8", "-u", "-m", "analysis_pipeline.collect.collect_qm_screen", n,
                   "--years", *map(str, years), "--today", until.isoformat()]) for n in QM_SCREENS]
    k0 = until - dt.timedelta(days=REFETCH_DAYS["kma"] - 1)
    steps.append(("kma", [PY, "-X", "utf8", "-u", "-m", "analysis_pipeline.collect.collect_kma_weather",
                          "--from", f"{k0:%Y-%m}", "--to", f"{until:%Y-%m}", "--until", until.isoformat(), "--refetch"]))
    steps.append(("mix_history", [PY, "-X", "utf8", "-u", "-m", "analysis_pipeline.collect.collect_mix_history"]))

    for name, cmd in steps:
        dropped = clear_progress(name, until, keep, a.dry_run) if name in PROGRESS else []
        r = run_step(name, cmd, a.dry_run)
        r["다시_받는_달"] = dropped
        res["화면"].append(r)
        save()
        if r["종료"] not in (0, None):
            # 지운 진행 기록은 되돌리지 않는다 — 다음 수집이 그 달을 처음부터 다시 받는다(반쪽 판을 「받음」으로 두지 않게)
            res["상태"], res["까닭"] = "멈춤", ("EP 평소 로그인 안 섬(종료 3)" if r["종료"] == 3 else f"{name} 종료 {r['종료']}")
            res["끝"] = dt.datetime.now().isoformat(timespec="seconds")
            save(True)
            return 3 if r["종료"] == 3 else 1
    res["상태"] = "완료" if not a.dry_run else "시험(dry-run)"
    res["끝"] = dt.datetime.now().isoformat(timespec="seconds")
    save(True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
