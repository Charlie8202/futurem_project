"""config.json 로드와 경로 해석."""
from __future__ import annotations

import json
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent.parent
SCHEMA_DIR = PIPELINE_DIR / "schemas"

DEFAULTS = {
    "output_root": "outputs",
    "weather_station": None,
    "period": {"start": None, "end": None},
    "product_filter": {"recipe": [], "shape": [], "lots": []},
    "dataset_grain": "lot_shape",
    "source_hashes_file": "SOURCE_HASHES.sha256",
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path="analysis_pipeline/config.json") -> dict:
    path = Path(path)
    if not path.is_absolute():
        # 우선 그대로, 없으면 파이프라인 폴더 기준
        if not path.exists():
            path = PIPELINE_DIR / Path(path).name
    raw = json.loads(path.read_text(encoding="utf-8"))
    cfg = _merge(DEFAULTS, raw)
    cfg["_config_path"] = str(path)
    cfg["project_dir"] = str(Path(cfg["project_dir"]).resolve())
    if "sources" not in cfg or not isinstance(cfg["sources"], dict):
        raise ValueError("config.json 에 sources 객체가 필요합니다.")
    return cfg


def project_path(cfg: dict, *parts) -> Path:
    return Path(cfg["project_dir"]).joinpath(*parts)


def source_root(cfg: dict) -> Path:
    """원본을 읽을 자리. 환경변수 FUTUREM_SOURCE_ROOT 가 있으면 그 스냅숏, 없으면 project_dir.

    run_pipeline.py 가 git 커밋본을 outputs/_source_snapshot/ 에 풀고 이 값을 단계마다 넘긴다
    (작업 폴더 원본이 DRM 으로 잠겨도 커밋본은 평문이다 — core/snapshot.py).
    """
    import os
    root = os.environ.get("FUTUREM_SOURCE_ROOT")
    return Path(root) if root else Path(cfg["project_dir"])


def source_files(cfg: dict, key: str) -> list[Path]:
    """config.sources.<key> 에 걸리는 원본. 값은 glob 패턴 하나 또는 패턴 목록(합집합).

    목록을 쓰는 까닭(2026-11-25): 새 MES 다운로드(`*_All_*`)가 기존 이름 규칙에도 걸려
    승인 전에 섞여 읽히는 것을 막으려고 기존 원본은 파일 이름으로 못 박는다.
    """
    # B2(2026-12-08 사용자 승인): config.db_sources 에 걸린 원본은 엑셀 대신 직접 조회 DB 를 읽는다(core/db_source.py).
    # run_pipeline 이 DB 를 run 폴더로 복사하고 FUTUREM_DB_ROOT 로 그 자리를 넘긴다(수집과 겹치지 않게).
    dbs = cfg.get("db_sources") or {}
    if key in dbs:
        import os
        from analysis_pipeline.core import db_source
        db = Path(dbs[key])
        root = os.environ.get("FUTUREM_DB_ROOT")
        db = Path(root) / db.name if root else Path(cfg["project_dir"]) / db
        if not db.exists():
            raise FileNotFoundError(f"config.db_sources.{key}: DB 가 없다 — {db}")
        return [db_source.DbSource(key, db)]
    pattern = cfg["sources"].get(key)
    if not pattern:
        raise KeyError(f"config.sources.{key} 가 정의되지 않았습니다.")
    patterns = [pattern] if isinstance(pattern, str) else list(pattern)
    root = source_root(cfg)
    found = {p for pat in patterns for p in root.glob(pat)}
    return sorted(found)


def load_schema(name: str) -> dict:
    data = json.loads((SCHEMA_DIR / f"{name}.json").read_text(encoding="utf-8"))
    data.setdefault("name", name)
    return data
