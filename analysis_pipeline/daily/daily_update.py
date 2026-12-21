"""C3 매일 갱신(2026-12-15 사용자 승인 · LOG 86 계획) — 수집 → run → 교체 관문 → 교체 · 8502 다시 띄움 → 상태 · 알림.

작업 스케줄러 `Futurem_Daily`(월 ~ 금 05:30 · 깨우기 · 로그온 상태)가 analysis_pipeline/daily/daily.ps1 로 부른다.
한 번에 하나만 돈다(outputs/daily/lock.json). 진행 기록 = outputs/daily/<날짜>/ · 오늘 상태 = outputs/daily_status.json.

① 수집(collect_daily) — 멈추면(EP 안 섬 · 오류) 그날은 run 하지 않는다.
② run — `run_pipeline.py --no-current`(+ 화 ~ 금 `--quick-verify` · 월 전체 검증). 메모리 안전장치(mem_guard)와 함께 —
   여유 0.4GB 미만이 30초 이어지면 run 을 멈춘다(LOG 84 · 86). run 은 멈춰도 다시 시작하지 않는다(사용자 12-01: 문제는 확인받고 재개).
③ 교체 관문(LOG 86): run PASS · Dataset 행 수가 지금 current 보다 1% 넘게 줄지 않음 · 데이터 기준일(마지막 생산 시각) 늘거나 같음 ·
   제품 × 공장 로트 수(지금 30 로트 넘는 묶음)가 20% 넘게 줄지 않음. 하나라도 걸리면 교체하지 않는다.
④ 교체 — current.txt 를 새 run 으로(이전 판 = outputs/daily/<날짜>/current.before.txt) · 8502 만 다시 띄움(run_dashboard.ps1 길).
⑤ 정리 — 이 도구가 만든 run 중 current 가 아닌 것은 최근 3개만 남긴다(사용자 승인 12-15 — 손으로 돌린 run 은 안 건드림).
⑤-2 재생원료 수불 — recycle_daily.update(): SAP(BI-Matrix) 지난달 · 이번 달만 다시 받아 outputs/recycle_ledger/recycle_ledger.json 갱신.
   실패하면 재생원료만 지난 판 유지 · 결과는 상태의 「재생원료」(사용자 결정 12-16).
⑥ 알림 — PC 알림창(msg) · daily_status.json. 사내 메일은 첫 판 승인 뒤(LOG 86 (나)).

실행: python -X utf8 -m analysis_pipeline.daily.daily_update [--no-collect] [--full | --quick] [--no-swap] [--until YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
PY = __import__("os").environ.get("FUTUREM_PYTHON") or str(PROJECT / ".venv" / "Scripts" / "python.exe")   # 꾸러미 = runtime\python
OUT = PROJECT / "outputs"
DAILY = OUT / "daily"
STATUS = OUT / "daily_status.json"
CURRENT = OUT / "current.txt"
OWN_RUNS = DAILY / "own_runs.json"     # 이 도구가 만든 run 목록(정리 대상은 여기 적힌 것만)
KEEP_RUNS = 3
MEM_MIN_GB, MEM_HOLD_S = 0.4, 30
COMMIT_START_GB = 12.0  # run 시작 전 가상 메모리 여유 하한 — 12-21 run 이 약 10GB 씀(18.0 → 최소 8.2) + 2GB · 12-22 8.4GB 로 시작해 멈춤
COMMIT_MIN_GB = 1.0     # run 중 가상 메모리 여유가 이보다 적게 30초 넘으면 멈춤
DISK_SPARE_GB = 3.0     # run 시작 전 디스크 여유 하한 = data/ 크기(run 이 qm/ 로 복사) + 이만큼(12-21)
GATE_ROWS_DROP = 0.01                  # Dataset 행 수 1% 넘게 줄면 막음
GATE_GROUP_MIN, GATE_GROUP_DROP = 30, 0.20
# 메일(daily_mail) — "send" = 보냄 · "draft" = 임시보관함에 저장만 · "off" = 안 씀. 사용자가 첫 판을 승인하면 "send"(LOG 86 (나))
MAIL_MODE = "send"   # 2026-12-15 사용자 결정: 바로 보냄


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def free_gb() -> float:
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS(); m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / 2**30


def free_commit_gb() -> float:
    """가상 메모리(커밋 한도 = 실메모리 + 페이지 파일) 여유 GB — 12-21 MemoryError 는 실메모리가 아니라 이것이 바닥나서 났다."""
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS(); m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPageFile / 2**30


def notify(text: str) -> None:
    try:
        subprocess.run(["msg.exe", "*", "/TIME:3600", text[:250]], timeout=20, capture_output=True)
    except Exception:  # noqa: BLE001 — 알림창이 안 떠도 상태 파일은 남는다
        pass


def dataset_facts(run: Path) -> dict:
    d = json.loads((run / "dataset" / "analysis_dataset.json").read_text(encoding="utf-8"))
    H = {h: i for i, h in enumerate(d["dataset_headers"])}
    rows = d["dataset"]
    last = max((str(r[H["생산시작"]] or "") for r in rows), default="")
    grp = Counter((r[H["제품"]] or "", r[H["공장"]] or "") for r in rows)
    return {"행": len(rows), "마지막_생산": last[:19], "묶음": {f"{p}|{f}": n for (p, f), n in grp.items()}}


def gate(new: Path, cur: Path | None) -> tuple[bool, list[list]]:
    """교체 관문. 반환 (통과, [[항목, 결과, 비고]])."""
    checks = []
    man = json.loads((new / "manifest.json").read_text(encoding="utf-8"))
    bad = [s["name"] for s in man["steps"] if s["status"] not in ("PASS", "OK", "SKIP")]
    checks.append(["run 검증", "PASS" if not bad else "FAIL", f"{man.get('verify_mode', '전체 검증')} · FAIL {bad}" if bad
                   else f"{man.get('verify_mode', '전체 검증')} · 단계 {len(man['steps'])}"])
    n = dataset_facts(new)
    if cur is None or not (cur / "dataset" / "analysis_dataset.json").exists():
        checks.append(["지금 current", "PASS", "비교할 current 없음"])
        return all(c[1] == "PASS" for c in checks), checks
    o = dataset_facts(cur)
    drop = (o["행"] - n["행"]) / o["행"] if o["행"] else 0
    checks.append(["Dataset 행 수", "PASS" if drop <= GATE_ROWS_DROP else "FAIL", f"{o['행']:,} → {n['행']:,}"])
    checks.append(["데이터 기준일", "PASS" if n["마지막_생산"] >= o["마지막_생산"] else "FAIL",
                   f"{o['마지막_생산']} → {n['마지막_생산']}"])
    fell = [f"{k} {v} → {n['묶음'].get(k, 0)}" for k, v in o["묶음"].items()
            if v > GATE_GROUP_MIN and n["묶음"].get(k, 0) < v * (1 - GATE_GROUP_DROP)]
    checks.append(["제품 × 공장 로트 수", "PASS" if not fell else "FAIL",
                   "급감 없음" if not fell else " · ".join(fell[:5])])
    return all(c[1] == "PASS" for c in checks), checks


def spc_summary(run: Path) -> dict:
    """이번 달 누적(12-15 사용자 결정 — 1일부터 · 달이 바뀌면 다시) — 건(이탈 · 경보) · 규격 이탈 의뢰. 메일은 같은 산출물에서 표를 짓는다."""
    p = run / "alarm" / "spc_alarm.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    asof = d["summary"]["판정기준일"]
    mon = asof[:7]
    cases = [c for c in d.get("cases", []) if c["달"] == mon]
    mrow = next((r for r in d.get("monthly", []) if r["달"] == mon), {})
    out = {"판정기준일": asof, "달": mon, "이탈": sum(c["등급"] == "이탈" for c in cases),
           "경보": sum(c["등급"] == "경보" for c in cases), "규격이탈_의뢰": mrow.get("규격이탈_의뢰", 0)}
    if "lots" in d:   # 로트 셈(2026-12-16 (나)) — 대시보드 · 메일과 같은 함수
        from analysis_pipeline.spc_alarm_pipeline import lot_view, lot_counts
        lc = lot_counts(lot_view(d["lots"], mon + "-01"))
        out.update({"규격이탈_로트": lc["규격_이탈_로트"], "3σ이탈_로트": lc["3σ_이탈_로트"], "3σ경보_로트": lc["3σ_경보_로트"]})
    return out


def restart_dashboard() -> str:
    """8502 만 끄고 run_dashboard.ps1 길(작업 스케줄러 Futurem_Dashboard)로 다시 띄운다. 반환 = 새 PID 또는 까닭."""
    ps = ("$c = Get-NetTCPConnection -LocalPort 8502 -State Listen -ErrorAction SilentlyContinue; "
          "if ($c) { $c | % { & taskkill.exe /PID $_.OwningProcess /T /F | Out-Null } }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    time.sleep(3)
    subprocess.run(["schtasks", "/Run", "/TN", "Futurem_Dashboard"], capture_output=True, timeout=30)
    for _ in range(45):
        time.sleep(2)
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-NetTCPConnection -LocalPort 8502 -State Listen -ErrorAction SilentlyContinue | Select -First 1).OwningProcess"],
                           capture_output=True, text=True, timeout=30)
        if r.stdout.strip():
            return r.stdout.strip()
    return "8502 가 90초 안에 안 뜸 — Futurem_Dashboard_Watch 가 10분 안에 다시 띄운다"


RUN_MEM: dict = {}


def run_pipeline(run_dir: Path, quick: bool, log: Path) -> tuple[int, str, float]:
    """run 을 띄우고 메모리를 본다. 반환 (종료 코드, 멈춘 까닭, 최소 여유 GB)."""
    cmd = [PY, "-u", "run_pipeline.py", "--no-current", "--run-dir", str(run_dir)] + (["--quick-verify"] if quick else [])
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    with open(log, "w", encoding="utf-8") as fo:
        p = subprocess.Popen(cmd, cwd=PROJECT, stdout=fo, stderr=subprocess.STDOUT, env=env)
        low, min_free = None, 99.0
        RUN_MEM["최소_가상여유GB"] = 99.0
        while p.poll() is None:
            f = free_gb()
            fc = free_commit_gb()
            min_free = min(min_free, f)
            RUN_MEM["최소_가상여유GB"] = min(RUN_MEM["최소_가상여유GB"], fc)
            if f < MEM_MIN_GB or fc < COMMIT_MIN_GB:
                low = low or time.time()
                if time.time() - low >= MEM_HOLD_S:
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
                    p.wait()
                    return -9, f"메모리 안전장치 — 여유 {f:.2f}GB · 가상 여유 {fc:.2f}GB 가 {MEM_HOLD_S}초 넘게", min_free
            else:
                low = None
            time.sleep(4)
    return p.returncode, "", min_free


def prune(keep_also: set[str]) -> list[str]:
    own = json.loads(OWN_RUNS.read_text(encoding="utf-8")) if OWN_RUNS.exists() else []
    cur = CURRENT.read_text(encoding="utf-8").strip() if CURRENT.exists() else ""
    alive = [r for r in own if Path(r).exists()]
    keep = set(alive[-KEEP_RUNS:]) | {cur} | keep_also
    gone = []
    for r in alive:
        if r not in keep and Path(r).resolve() != Path(cur).resolve():
            shutil.rmtree(r, ignore_errors=True)
            gone.append(Path(r).name)
    OWN_RUNS.write_text(json.dumps([r for r in alive if Path(r).exists()], ensure_ascii=False, indent=1), encoding="utf-8")
    return gone


def main() -> int:
    ap = argparse.ArgumentParser(description="C3 매일 갱신")
    ap.add_argument("--no-collect", action="store_true", help="수집 건너뜀(받아 둔 DB 로 run)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--full", action="store_true", help="전체 검증(기본 = 월요일만)")
    g.add_argument("--quick", action="store_true", help="짧은 검증(기본 = 화 ~ 금)")
    ap.add_argument("--no-swap", action="store_true", help="관문까지만 — 교체 · 8502 다시 띄우기 · 정리 안 함(시험)")
    ap.add_argument("--until", help="수집 끝날(기본 어제)")
    a = ap.parse_args()
    today = dt.date.today()
    tag = f"{today:%Y%m%d}"
    day_dir = DAILY / tag
    day_dir.mkdir(parents=True, exist_ok=True)
    lock = DAILY / "lock.json"
    if lock.exists():
        info = json.loads(lock.read_text(encoding="utf-8"))
        try:
            os.kill(int(info["pid"]), 0)
            print(f"이미 도는 중(pid {info['pid']}) — 끝냄"); return 2
        except (OSError, ValueError, KeyError):
            pass
    lock.write_text(json.dumps({"pid": os.getpid(), "시작": now()}), encoding="utf-8")
    quick = a.quick or (not a.full and today.weekday() != 0)
    st = {"날짜": today.isoformat(), "시작": now(), "단계": "수집", "결과": "진행", "검증": "짧은 검증" if quick else "전체 검증",
          "교체": False, "시험": a.no_swap}

    def save():
        STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        (day_dir / "status.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")

    def mail():
        if MAIL_MODE == "off":
            return
        try:
            from analysis_pipeline.daily import daily_mail
            st["메일"] = daily_mail.send(st, day_dir, draft_only=MAIL_MODE != "send")
        except Exception as exc:  # noqa: BLE001 — 메일이 안 나가도 갱신 결과는 그대로
            st["메일"] = {"결과": "실패", "말": f"{type(exc).__name__}: {str(exc)[:200]}"}
        # 12-21 — 메일 보내기(웹메일 화면)도 로그인용 Edge(9222)를 띄운다. 남기면 다음 날 메모리를 쥐므로 닫는다
        try:
            from analysis_pipeline.collect import ep_guard
            st["메일"]["로그인용_Edge_닫음"] = ep_guard.close_login_edge()
        except Exception:  # noqa: BLE001
            pass
        save()

    def stop(result: str, why: str, code: int) -> int:
        st.update({"결과": result, "까닭": why, "끝": now()})
        save()
        mail()
        notify(f"[Futurem 매일 갱신 {today:%m-%d}] {result} — {why}. 대시보드는 이전 run 그대로. 기록 outputs/daily_status.json")
        lock.unlink(missing_ok=True)
        return code

    try:
        save()
        # ① 수집
        if not a.no_collect:
            cmd = [PY, "-X", "utf8", "-m", "analysis_pipeline.daily.collect_daily", "--out", str(day_dir / "collect.json")]
            if a.until:
                cmd += ["--until", a.until]
            rc = subprocess.run(cmd, cwd=PROJECT, capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode
            c = json.loads((day_dir / "collect.json").read_text(encoding="utf-8")) if (day_dir / "collect.json").exists() else {}
            st["수집"] = {"결과": c.get("상태"), "끝날": c.get("받은_끝날"),
                        "화면": [[s["화면"], s["종료"], s["초"]] for s in c.get("화면", [])]}
            if rc != 0:
                return stop("멈춤", "수집 " + (c.get("까닭") or f"종료 {rc}"), 3 if rc == 3 else 1)
        else:
            st["수집"] = {"결과": "건너뜀(--no-collect)"}
        # ② run
        st["단계"] = "run"; save()
        # 12-21 — 로그인용 Edge(9222)가 남아 있으면 닫고, 가상 메모리 여유가 모자라면 run 을 띄우지 않는다
        from analysis_pipeline.collect import ep_guard
        closed = ep_guard.close_login_edge()
        if closed:
            time.sleep(5)
        fc0, f0 = free_commit_gb(), free_gb()
        st["메모리_시작"] = {"로그인용_Edge_닫음": closed, "여유GB": round(f0, 2), "가상여유GB": round(fc0, 2)}
        if fc0 < COMMIT_START_GB:
            return stop("멈춤", f"메모리 부족(시작 전) — 가상 메모리 여유 {fc0:.1f}GB < {COMMIT_START_GB:.0f}GB · 큰 프로그램을 닫고 다시 돌린다", 1)
        # 12-21 — run 은 data/ 의 수집 DB 를 run 폴더 qm/ 로 통째 복사한다. 그만큼 + 여유가 없으면 띄우지 않는다
        need = sum(f.stat().st_size for f in (PROJECT / "data").glob("*.db")) / 2**30 + DISK_SPARE_GB
        disk = shutil.disk_usage(OUT).free / 2**30
        st["디스크_시작"] = {"여유GB": round(disk, 2), "필요GB": round(need, 2)}
        if disk < need:
            return stop("멈춤", f"디스크 부족(시작 전) — {OUT.drive} 여유 {disk:.1f}GB < 필요 {need:.1f}GB(수집 DB 복사 + {DISK_SPARE_GB:.0f}GB) · "
                                "실패한 run 폴더나 큰 파일을 지우고 다시 돌린다", 1)
        run_dir = OUT / f"run_{dt.datetime.now():%Y%m%d_%H%M%S}"
        own = json.loads(OWN_RUNS.read_text(encoding="utf-8")) if OWN_RUNS.exists() else []
        OWN_RUNS.write_text(json.dumps(own + [str(run_dir)], ensure_ascii=False, indent=1), encoding="utf-8")
        t0 = time.time()
        rc, why, min_free = run_pipeline(run_dir, quick, day_dir / "run.log")
        st["run"] = {"폴더": run_dir.name, "종료": rc, "분": round((time.time() - t0) / 60, 1), "최소_여유GB": round(min_free, 2),
                     "최소_가상여유GB": round(RUN_MEM.get("최소_가상여유GB", 99.0), 2)}
        if rc != 0:
            # 12-21 — 실패한 run 의 DB 복사본(qm/ · 수 GB)은 지운다(run_pipeline 은 모두 PASS 일 때만 지운다). manifest · 로그는 남긴다
            qd = run_dir / "qm"
            if qd.exists():
                gb = sum(f.stat().st_size for f in qd.rglob("*") if f.is_file()) / 2**30
                shutil.rmtree(qd, ignore_errors=True)
                st["run"]["지운_qm_GB"] = round(gb, 2)
            return stop("실패", why or f"run 종료 {rc} — {run_dir.name}/manifest.json 확인", 1)
        # ③ 관문
        st["단계"] = "관문"; save()
        cur = Path(CURRENT.read_text(encoding="utf-8").strip()) if CURRENT.exists() else None
        ok, checks = gate(run_dir, cur)
        st["관문"] = checks
        st["3σ"] = spc_summary(run_dir)
        if not ok:
            return stop("교체 안 함", "관문 " + " · ".join(f"{c[0]} ({c[2]})" for c in checks if c[1] != "PASS"), 1)
        if a.no_swap:
            st.update({"결과": "관문 통과(시험 — 교체 안 함)", "끝": now()}); save(); mail()
            lock.unlink(missing_ok=True)
            return 0
        # ④ 교체
        st["단계"] = "교체"; save()
        if CURRENT.exists():
            shutil.copy2(CURRENT, day_dir / "current.before.txt")
        CURRENT.write_text(str(run_dir.resolve()), encoding="utf-8")
        st["교체"] = True
        st["8502"] = restart_dashboard()
        # ⑤ 정리
        st["정리"] = prune({str(cur)} if cur else set())
        # ⑤-2 재생원료 수불(SAP · 지난달 · 이번 달) — 실패해도 매일 갱신은 「교체」로 끝낸다(사용자 결정 12-16)
        st["단계"] = "재생원료"; save()
        from analysis_pipeline.daily import recycle_daily
        st["재생원료"] = recycle_daily.update()
        s3 = st.get("3σ", {})
        st.update({"단계": "끝", "결과": "교체", "끝": now()}); save()
        mail()
        notify(f"[Futurem 매일 갱신 {today:%m-%d}] 교체 끝 — 데이터 기준일 {dataset_facts(run_dir)['마지막_생산'][:10]} · "
               f"{s3.get('달', '')[5:]}월 누적 " + (
                   f"규격 이탈 로트 {s3['규격이탈_로트']}(3σ 이탈 {s3['3σ이탈_로트']}) · 3σ 경보 로트 {s3['3σ경보_로트']} · "
                   f"규격 이탈 의뢰 {s3.get('규격이탈_의뢰', 0)}" if "규격이탈_로트" in s3 else
                   f"이탈 {s3.get('이탈', 0)} · 경보 {s3.get('경보', 0)} · 규격 이탈 의뢰 {s3.get('규격이탈_의뢰', 0)}"))
        lock.unlink(missing_ok=True)
        return 0
    except Exception as exc:  # noqa: BLE001
        return stop("오류", f"{type(exc).__name__}: {str(exc)[:300]}", 1)


if __name__ == "__main__":
    sys.exit(main())
