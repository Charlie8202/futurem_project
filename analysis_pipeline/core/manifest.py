"""실행 이력(run manifest) 기록."""
from __future__ import annotations

import json
import platform
import sys
from datetime import datetime
from pathlib import Path


class RunManifest:
    def __init__(self, run_dir: Path, cfg: dict):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.data = {
            "run_at": datetime.now().isoformat(timespec="seconds"),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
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
