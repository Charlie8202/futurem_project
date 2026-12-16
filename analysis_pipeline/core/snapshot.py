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
- **커밋되지 않은 DRM 원본**(2026-11 새 MES 다운로드)은 `outputs/_drm_extract/<이름>.json`
  (analysis_pipeline/drm_extract.ps1 — Excel 읽기 전용 추출, DRM 해제 없음)이 있으면 그 셀 값으로
  평문 사본을 만든다(core/drm_extract.py). 추출본이 없으면 작업 폴더 판을 그대로 복사한다(읽기에서 실패 — 숨기지 않는다).
  추출본이 원본보다 오래됐으면(원본 수정 시각이 더 늦으면) 쓰지 않고 「추출본 오래됨」으로 알린다.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SNAPSHOT_DIRNAME = "_source_snapshot"
EXTRACT_DIRNAME = "_drm_extract"
DRM_MARK = b"DRMONE"


def _git(project: Path, *args, binary=False):
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True,
                          text=not binary, encoding=None if binary else "utf-8")


COMMITTED_DIRNAME = "_committed"   # 꾸러미(git 없는 PC) — HEAD 커밋본을 평문으로 담은 폴더(2026-12-16 · 원본 해시는 그대로 대조된다)


def _committed_dir(project: Path) -> Path | None:
    d = project / COMMITTED_DIRNAME
    return d if d.is_dir() and not (project / ".git").exists() else None


def committed_paths(project: Path) -> set[str]:
    """HEAD 에 커밋된 파일 경로(저장소 루트 기준, / 구분). git 없는 꾸러미면 _committed 폴더의 파일."""
    cd = _committed_dir(project)
    if cd:
        return {p.relative_to(cd).as_posix() for p in cd.rglob("*") if p.is_file()}
    try:
        r = _git(project, "ls-tree", "-r", "--name-only", "-z", "HEAD")
    except FileNotFoundError:
        return set()
    if r.returncode != 0:
        return set()
    return {p for p in r.stdout.split("\0") if p}


def is_drm(data: bytes) -> bool:
    return DRM_MARK in data[:512]


# 마지막 build_snapshot 에서 추출본으로 만든 파일의 셀 값 해시 {상대경로: sha256}
cell_hashes: dict[str, str] = {}
# 양식 변환 건수 {상대경로: {시료·요약행·…}}
transform_counts: dict[str, dict] = {}


def _transform_for(name: str):
    """파일 이름 → 양식 변환 함수(없으면 None). 후공정 검사 All(2행=1시료) → 기존 G4 양식."""
    import fnmatch
    if fnmatch.fnmatch(name, "4_검사_B7_All_*.xlsx"):
        from analysis_pipeline.core import g4_all
        return g4_all.to_legacy_rows
    if fnmatch.fnmatch(name, "0_원료_CFM?_*-*.xlsx"):
        from analysis_pipeline.core import material_all
        return material_all.to_legacy_rows
    if fnmatch.fnmatch(name, "2_성형_B7_모니터링_?호_All_*.xlsx"):
        from analysis_pipeline.core import g2_all
        return g2_all.to_legacy_rows
    if fnmatch.fnmatch(name, "1b_혼련_입도_B67_All_*.xlsx"):   # 2026-12-01 — 입도 All(2행=1검사) → 기존 1b 양식
        from analysis_pipeline.core import psd_all
        return psd_all.to_legacy_rows
    return None


def build_snapshot(project: Path, rel_paths: list[str]) -> tuple[Path, dict]:
    """rel_paths 를 커밋본으로 스냅숏에 푼다 → (스냅숏 루트, 출처 표)."""
    root = project / "outputs" / SNAPSHOT_DIRNAME
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    committed = committed_paths(project)
    origin = {}
    cell_hashes.clear()
    transform_counts.clear()
    for rel in rel_paths:
        key = rel.replace("\\", "/")
        dst = root / key
        dst.parent.mkdir(parents=True, exist_ok=True)
        if key in committed:
            cd = _committed_dir(project)
            blob = (type("B", (), {"returncode": 0, "stdout": (cd / key).read_bytes()})() if cd
                    else _git(project, "show", f"HEAD:{key}", binary=True))
            if blob.returncode == 0 and not is_drm(blob.stdout):
                dst.write_bytes(blob.stdout)
                origin[key] = "커밋본"
                continue
            origin[key] = "작업폴더(커밋본 DRM)" if blob.returncode == 0 else "작업폴더(커밋본 읽기 실패)"
        else:
            src = project / key
            ext = project / "outputs" / EXTRACT_DIRNAME / (Path(key).name + ".json")
            head = src.read_bytes()[:512] if src.exists() else b""
            if is_drm(head) and ext.exists():
                if ext.stat().st_mtime >= src.stat().st_mtime:
                    from analysis_pipeline.core import drm_extract
                    transform = _transform_for(Path(key).name)
                    info = drm_extract.materialize(ext, dst, transform=transform)
                    origin[key] = "추출본(미커밋 DRM)" + (" · 양식변환" if transform else "")
                    cell_hashes[key] = info["cell_hash"]
                    if "transform_counts" in info:
                        transform_counts[key] = info["transform_counts"]
                    continue
                origin[key] = "작업폴더(미커밋 · 추출본 오래됨)"
            else:
                origin[key] = "작업폴더(미커밋)" if not is_drm(head) else "작업폴더(미커밋 DRM · 추출본 없음)"
        shutil.copy2(project / key, dst)
    return root, origin
