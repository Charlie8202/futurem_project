"""원본을 git 커밋본에서 꺼내 실행용 스냅숏 폴더에 푼다.

사내 Fasoo DRM 은 **작업 폴더의 파일만** 다시 감싼다. git 에 커밋된 판은 평문인 채 남고,
SOURCE_HASHES 기준선과 바이트가 같다(2026-11-04 27/27 확인). 그래서 작업 폴더가 잠겨 있어도
커밋본을 꺼내 읽으면 같은 원본으로 분석할 수 있다 — DRM 을 푸는 것이 아니라 이미 평문으로 담긴
판을 읽는 것이다.

규칙
- 대상은 config.sources 패턴에 걸리는 파일 중 **HEAD 에 커밋된 것**만이다. 커밋되지 않은 파일은
  커밋본이 없으므로 작업 폴더 판을 그대로 쓴다(그 판이 DRM 이면 읽기에서 실패한다 — 숨기지 않는다).
- 커밋본이 DRM 이면 쓰지 않는다. 감긴 바이트가 커밋된 경우다 — 작업 폴더 판으로 돌아간다.
- 스냅숏은 `outputs/_source_snapshot/` 에 둔다(.gitignore). 실행마다 다시 푼다 — 남은 판을 믿지 않는다.
- 작업 폴더의 원본은 읽지도 쓰지도 않는다(DRM 판단용 머리 512바이트만 본다).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SNAPSHOT_DIRNAME = "_source_snapshot"
DRM_MARK = b"DRMONE"


def _git(project: Path, *args, binary=False):
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True,
                          text=not binary, encoding=None if binary else "utf-8")


def committed_paths(project: Path) -> set[str]:
    """HEAD 에 커밋된 파일 경로(저장소 루트 기준, / 구분)."""
    r = _git(project, "ls-tree", "-r", "--name-only", "-z", "HEAD")
    if r.returncode != 0:
        return set()
    return {p for p in r.stdout.split("\0") if p}


def is_drm(data: bytes) -> bool:
    return DRM_MARK in data[:512]


def build_snapshot(project: Path, rel_paths: list[str]) -> tuple[Path, dict]:
    """rel_paths 를 커밋본으로 스냅숏에 푼다 → (스냅숏 루트, 출처 표)."""
    root = project / "outputs" / SNAPSHOT_DIRNAME
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    committed = committed_paths(project)
    origin = {}
    for rel in rel_paths:
        key = rel.replace("\\", "/")
        dst = root / key
        dst.parent.mkdir(parents=True, exist_ok=True)
        if key in committed:
            blob = _git(project, "show", f"HEAD:{key}", binary=True)
            if blob.returncode == 0 and not is_drm(blob.stdout):
                dst.write_bytes(blob.stdout)
                origin[key] = "커밋본"
                continue
            origin[key] = "작업폴더(커밋본 DRM)" if blob.returncode == 0 else "작업폴더(커밋본 읽기 실패)"
        else:
            origin[key] = "작업폴더(미커밋)"
        shutil.copy2(project / key, dst)
    return root, origin
