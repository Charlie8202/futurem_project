"""원본 파일이 정상적으로 갱신되었을 때 SOURCE_HASHES.sha256 을 다시 기준선으로 만든다.

사용:
  python analysis_pipeline/rebaseline_hashes.py --config analysis_pipeline/config.json

주의: 원본이 "의도한 대로" 바뀐 것이 확실할 때만 실행한다.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis_pipeline.core import config as core_config  # noqa: E402
from analysis_pipeline.core import hashing  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="원본 해시 재기준선")
    parser.add_argument("--config", default="analysis_pipeline/config.json")
    parser.add_argument("--dry-run", action="store_true", help="변경만 표시하고 파일은 쓰지 않음")
    args = parser.parse_args()

    cfg = core_config.load_config(args.config)
    project = Path(cfg["project_dir"])
    baseline_path = project / cfg["source_hashes_file"]

    files = []
    for key in cfg["sources"]:
        files.extend(core_config.source_files(cfg, key))
    files = sorted(set(files))
    if not files:
        raise SystemExit("대상 파일이 없습니다. config.sources 패턴을 확인하세요.")

    old = hashing.read_baseline(baseline_path)
    new = hashing.collect_hashes(files)

    added = [n for n in new if n not in old]
    changed = [n for n in new if n in old and old[n] != new[n]]
    removed = [n for n in old if n not in new]

    print(f"대상 {len(new)}개 파일")
    for n in added:
        print(f"  + 신규   {n}")
    for n in changed:
        print(f"  ~ 변경   {n}")
    for n in removed:
        print(f"  - 제거   {n} (기준선에서 삭제)")
    if not (added or changed or removed):
        print("  변경 없음")

    if args.dry_run:
        print("dry-run: 파일을 쓰지 않았습니다.")
        return

    hashing.write_baseline(
        baseline_path, new,
        header=f"SHA-256, rebaselined {date.today().isoformat()} (analysis_pipeline/rebaseline_hashes.py)",
    )
    print(f"기록: {baseline_path}")


if __name__ == "__main__":
    main()
