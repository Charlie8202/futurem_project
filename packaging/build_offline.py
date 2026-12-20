"""사내 PC 용 단독 구동 꾸러미 만들기(2026-12-16 사용자 요청 — 구동 우선 · 검증 최소).

만드는 것: <out>\\Futurem_Offline\\  (기본 D:\\Futurem_Offline_build)
  runtime\\python\\        이 PC 의 파이썬 3.14 통째(설치 없이 돈다 — venv 는 옮기면 깨져 쓰지 않는다)
  runtime\\python\\Lib\\site-packages  ← 지금 .venv 패키지 전부(pip · 인터넷 없이)
  runtime\\node\\node.exe  수집 · 메일 · 로그인 손(ep-login · company-mail 의 .js)이 부른다
  app\\                  코드(analysis_pipeline · dashboard · run_pipeline.py · 문서) + 원본 DB(data) · raw · 지금 run 1개 · _drm_extract
  app\\_committed\\        git 커밋본 평문(원본 스냅숏 — git 없는 PC)
  app\\vendor\\skills\\     ep-login · company-mail · drm-office-read 사본
  설치.bat · 대시보드_열기.bat · 지금_갱신.bat · 수집없이_run.bat · 백업.bat · 복원.bat · 복원_골라서.bat · 제거.bat · 사용안내.txt

복사하지 않는 것: .git · 원본 Excel(분석은 DB · _committed · _drm_extract 로 돈다) · 지난 run(현재 run 1개만) · 세션 · API 열쇠(~/.futurem —
설치 뒤 사람이 넣거나 이 PC 것을 --with-keys 로 함께 담는다).

실행: .venv\\Scripts\\python.exe -X utf8 packaging\\build_offline.py [--out D:\\Futurem_Offline_build] [--with-keys] [--no-data]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SKILLS = Path.home() / ".claude" / "skills"
SKILL_NAMES = ["ep-login", "company-mail", "drm-office-read", "bi-matrix-data"]   # bi-matrix-data = 재생원료 수불(SAP · 12-16)
CODE = ["analysis_pipeline", "dashboard", "run_pipeline.py", "run_dashboard.ps1", "run_pipeline.ps1",
        "CLAUDE.md", "HANDOFF.md", "LOG.MD", "CODE_STATUS.md", "SOURCE_HASHES.sha256", "조업부서_사용안내.docx"]
SKIP_DIRS = {"__pycache__", "node_modules", ".pytest_cache"}


def say(m):
    print(m, flush=True)


def copytree(src: Path, dst: Path, skip=SKIP_DIRS):
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=lambda d, names: [n for n in names if n in skip])


def size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"D:\Futurem_Offline_build")
    ap.add_argument("--with-keys", action="store_true", help="~/.futurem(기상청 열쇠 · 메일 받는 사람)를 함께 담음 — 세션 파일은 안 담음")
    ap.add_argument("--no-data", action="store_true", help="DB · raw · run 을 빼고 코드 · 런타임만(시험용)")
    a = ap.parse_args()
    root = Path(a.out) / "Futurem_Offline"
    app = root / "app"
    if root.exists():
        say(f"지움(이전 꾸러미): {root}")
        shutil.rmtree(root)
    app.mkdir(parents=True)

    # 1. 파이썬 런타임 + 패키지 -------------------------------------------------
    cfg = dict(l.split(" = ", 1) for l in (PROJECT / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8").splitlines() if " = " in l)
    base = Path(cfg["home"])
    say(f"[1] 파이썬 {cfg.get('version')} ← {base}")
    py = root / "runtime" / "python"
    copytree(base, py, skip=SKIP_DIRS | {"site-packages"})
    (py / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)
    copytree(PROJECT / ".venv" / "Lib" / "site-packages", py / "Lib" / "site-packages")
    # bi-matrix-data 스킬(SAP)이 쓰는 cryptography — .venv 에는 없어 이 PC 의 시스템 파이썬에서 함께 담는다(12-16)
    sysp = Path(shutil.which("python") or "").parent / "Lib" / "site-packages"
    for n in ("cryptography", "cffi", "pycparser", "_cffi_backend"):
        for m in list(sysp.glob(n + "*")):
            (copytree if m.is_dir() else shutil.copy2)(m, py / "Lib" / "site-packages" / m.name)
    # 2. node -------------------------------------------------------------------
    node = shutil.which("node")
    say(f"[2] node ← {node}")
    (root / "runtime" / "node").mkdir(parents=True)
    shutil.copy2(node, root / "runtime" / "node" / "node.exe")
    # 3. 코드 · 스킬 ----------------------------------------------------------
    say("[3] 코드 · 스킬")
    for c in CODE:
        s = PROJECT / c
        if s.is_dir():
            copytree(s, app / c)
        elif s.exists():
            shutil.copy2(s, app / c)
    for n in SKILL_NAMES:
        if (SKILLS / n).exists():
            copytree(SKILLS / n, app / "vendor" / "skills" / n)
        else:
            say(f"  ⚠ 스킬 없음: {n}")
    # 설정 — project_dir 는 설치.bat 이 실제 자리로 바꾼다
    cfgj = json.loads((PROJECT / "analysis_pipeline" / "config.json").read_text(encoding="utf-8"))
    cfgj["project_dir"] = "__APP__"
    (app / "analysis_pipeline" / "config.json").write_text(json.dumps(cfgj, ensure_ascii=False, indent=2), encoding="utf-8")
    # 4. git 커밋본(원본 스냅숏) -------------------------------------------------
    say("[4] git 커밋본 → _committed")
    sys.path.insert(0, str(PROJECT))
    from analysis_pipeline.core import config as core_config, snapshot as core_snap
    c = core_config.load_config(str(PROJECT / "analysis_pipeline" / "config.json"))
    committed = core_snap.committed_paths(PROJECT)
    keys = [k for k in c["sources"] if k not in (c.get("db_sources") or {})]
    want = sorted({p.relative_to(PROJECT).as_posix() for k in keys for p in core_config.source_files(c, k)} & committed)
    for rel in want:
        blob = subprocess.run(["git", "-C", str(PROJECT), "show", f"HEAD:{rel}"], capture_output=True).stdout
        if core_snap.is_drm(blob):
            say(f"  ⚠ 커밋본 DRM — 뺌: {rel}")
            continue
        d = app / "_committed" / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes(blob)
        # 작업 폴더 자리에도 같은 평문을 둔다(원본 해시 대조 · 패턴 찾기가 작업 폴더를 본다)
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_bytes(blob)
    say(f"  커밋본 {len(want)}개")
    # 미커밋 원본(DRM → _drm_extract 로 읽음)은 패턴 찾기용 자리만 — 파일은 0 바이트가 아니라 DRM 표식 머리 그대로 복사(크기 작음)
    unc = sorted({p.relative_to(PROJECT).as_posix() for k in keys for p in core_config.source_files(c, k)} - set(want))
    for rel in unc:
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT / rel, app / rel)
    say(f"  미커밋 원본(추출본으로 읽음) {len(unc)}개 자리")
    # 5. 데이터 -----------------------------------------------------------------
    if not a.no_data:
        say("[5] 데이터 — data · raw · _drm_extract · 지금 run")
        (app / "data").mkdir(exist_ok=True)
        for db in sorted(set((c.get("db_sources") or {}).values())):
            shutil.copy2(PROJECT / db, app / db)
            say(f"  {db} {size(PROJECT / db) / 2**30:.2f}GB")
        copytree(PROJECT / "raw", app / "raw", skip=SKIP_DIRS | {"daily"})
        copytree(PROJECT / "outputs" / "_drm_extract", app / "outputs" / "_drm_extract")
        if (PROJECT / "outputs" / "recycle_ledger").exists():   # 재생원료 수불 화면 데이터(12-16)
            copytree(PROJECT / "outputs" / "recycle_ledger", app / "outputs" / "recycle_ledger", skip=SKIP_DIRS | {"preview"})
        cur = Path((PROJECT / "outputs" / "current.txt").read_text(encoding="utf-8").strip())
        copytree(cur, app / "outputs" / cur.name)
        (app / "outputs" / "current.txt").write_text(f"__APP__\\outputs\\{cur.name}", encoding="utf-8")
        say(f"  지금 run {cur.name}")
    (app / "outputs" / "daily").mkdir(parents=True, exist_ok=True)
    # 6. 열쇠 ---------------------------------------------------------------------
    if a.with_keys:
        fk = Path.home() / ".futurem"
        for n in ("kma_api_key.json", "kma_api_key.txt"):
            if (fk / n).exists():
                (root / "keys").mkdir(exist_ok=True)
                shutil.copy2(fk / n, root / "keys" / n)
        if (fk / "daily_mail").exists():
            copytree(fk / "daily_mail", root / "keys" / "daily_mail")
        say("[6] 열쇠 담음(keys\\) — 세션 파일은 안 담음")
    # 7. 실행 파일 ---------------------------------------------------------------
    tpl = PROJECT / "packaging" / "templates"
    for f in tpl.iterdir():
        shutil.copy2(f, (app if f.name == "futurem_env.ps1" else root) / f.name)
    say(f"\n끝: {root}  ({size(root) / 2**30:.1f}GB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
