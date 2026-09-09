"""재사용 파이프라인 공용 모듈.

- config: config.json 로드/검증
- sources: 스키마 계약 기반 Excel/CSV 로더 (이름 매칭·자동 재매핑·하드 실패)
- hashing: 원본 무결성 확인 / 재기준선
- manifest: 실행 이력 기록
"""
from . import config, hashing, manifest, sources  # noqa: F401
