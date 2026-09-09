"""원본 파일 무결성 확인 및 재기준선."""
from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_baseline(path: Path) -> dict[str, str]:
    """SOURCE_HASHES.sha256 파싱. 형식: '<hash> *<filename>' 또는 '<hash>  <filename>'."""
    result: dict[str, str] = {}
    if not Path(path).exists():
        return result
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            name = parts[1].lstrip("*").strip()
            result[name] = parts[0].lower()
    return result


def write_baseline(path: Path, hashes: dict[str, str], header: str | None = None) -> None:
    lines = []
    if header:
        lines.append(f"# {header}")
    for name in sorted(hashes):
        lines.append(f"{hashes[name]} *{name}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def collect_hashes(files) -> dict[str, str]:
    return {Path(f).name: sha256_file(Path(f)) for f in files}


def check_sources(files, baseline_path: Path, *, allow_change: bool = False):
    """현재 파일 해시를 기준선과 대조.

    반환: (ok: bool, report: dict)
    report = {changed:[...], new:[...], missing:[...], matched:[...]}
    """
    baseline = read_baseline(baseline_path)
    current = collect_hashes(files)
    changed, new, matched = [], [], []
    for name, digest in current.items():
        if name not in baseline:
            new.append(name)
        elif baseline[name] != digest:
            changed.append(name)
        else:
            matched.append(name)
    missing = [name for name in baseline if name not in current]
    report = {"changed": changed, "new": new, "missing": missing, "matched": matched}
    ok = not changed and not missing
    if allow_change:
        ok = True
    return ok, report
