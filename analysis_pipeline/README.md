# 로트·shape 재사용 분석 코드

## 재사용 파이프라인 (권장)

원본이 갱신되면 한 줄:

```powershell
python run_pipeline.py --config analysis_pipeline/config.json
```

구조·갱신 절차·스키마 계약은 [SCHEMA.md](SCHEMA.md) 참조.

- `config.json` : 경로·기간·제품필터·지점
- `schemas/*.json` : 원본 기대 구조 (이름 기준, 열 이동 자동 대응)
- `core/` : 공용 로더·해시·이력
- `rebaseline_hashes.py` : 원본 갱신 확정 시 해시 재기준선
- 결과: `outputs/run_<타임스탬프>/` + `manifest.json`, `outputs/current.txt`

## 개별 스크립트

`lot_feature_pipeline.py`는 Group 2·3·4 Excel을 읽기 전용으로 분석하여 `로트번호 + 설비코드 + 표준 shape` 단위 특성을 JSON으로 생성합니다.

- 시범 실행: `run_pilot.ps1`
- 전체 로트 계산은 사용자 승인 후 `--all-lots` 옵션으로 실행합니다.
- `--config` 또는 `--project-dir` 로 원본 위치를 지정합니다.
- `export_workbook.mjs`는 계산된 JSON을 검토용 Excel로 변환합니다.
- 원본 Excel을 수정하지 않으며 미대응 코드는 `확인필요`로 보존합니다.

## Group 1 혼련 분석

- `group1_feature_pipeline.py`는 `성형 Lot No + 혼련 설비` 기준의 혼련 특성을 생성합니다.
- `--pilot-lots <로트...>`로 일부 로트만 분석할 수 있습니다.
- `--all-lots`로 단일 로트와 복수 로트 연결 대상 전체를 분석할 수 있습니다.
- 복수 로트 원본 행은 `혼련_로트연결표`에서 각 로트에 연결합니다.
- 복수 로트의 수량과 총중량은 임의로 배분하지 않고 공유 미배분 합계로 분리합니다.
- `성형LOT미정`과 공란 기록은 로트 특성에서 제외하고 `미연결_혼련기록`에 보존합니다.
- `export_group1_workbook.mjs`는 시범 및 전체 실행 결과를 Excel로 변환합니다.
