"""실행 이력(run manifest) 기록."""
from __future__ import annotations

import json
import platform
import sys
from datetime import datetime
from pathlib import Path


def _platform_text() -> str:
    """플랫폼 문자열. Windows 에서 platform.platform() 은 WMI 를 부르는데, 이 PC 의 WMI 가 멈추면
    실행 전체가 시작 직후에 멈춘다(2026-11-25 실측). WMI 를 쓰지 않는 값으로 대신한다."""
    if sys.platform == "win32":
        v = sys.getwindowsversion()
        return f"Windows-{v.major}.{v.minor}.{v.build}"
    return platform.platform()


class RunManifest:
    def __init__(self, run_dir: Path, cfg: dict):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.data = {
            "run_at": datetime.now().isoformat(timespec="seconds"),
            "python": sys.version.split()[0],
            "platform": _platform_text(),
            "config_path": cfg.get("_config_path"),
            "config": {k: v for k, v in cfg.items() if not k.startswith("_")},
            "sources": {},
            "steps": [],
            "warnings": [],
        }

    def record_sources(self, hash_report: dict, counts: dict | None = None):
        self.data["sources"] = {
            "hash_report": hash_report,
            "row_counts": counts or {},
        }

    def step(self, name: str, status: str, detail: str = "", **extra):
        entry = {"name": name, "status": status, "detail": detail}
        entry.update(extra)
        self.data["steps"].append(entry)

    def warn(self, message: str):
        self.data["warnings"].append(message)

    @property
    def ok(self) -> bool:
        return all(s["status"] in ("PASS", "OK", "SKIP") for s in self.data["steps"])

    def save(self) -> Path:
        path = self.run_dir / "manifest.json"
        path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path


def update_current_pointer(output_root: Path, run_dir: Path):
    """outputs/current.txt 에 최신 run 폴더 경로를 기록 (심볼릭 링크 대신 이식성 우선)."""
    pointer = Path(output_root) / "current.txt"
    pointer.write_text(str(Path(run_dir).resolve()), encoding="utf-8")
    return pointer
