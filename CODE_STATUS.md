# 현재 코드 상태

기준 시점: 2026-12-09 (B2 — 원본을 직접 조회 DB 에서 · 최신은 아래 B2 절)

> 실행: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe run_pipeline.py --config analysis_pipeline/config.json`
> (2026-10-27 재기준선 이후 `--allow-source-change` 불필요 — 원본 27개 해시 일치)
> (2026-10-01 환경 이전 — 구 codex-runtime python 아님)

## 재사용 파이프라인 (Step 0~1)

| 파일 | 역할 | 상태 |
|---|---|---|
| `run_pipeline.py` / `run_pipeline.ps1` | 해시확인→G1~G4→기상→입도→원료→건조로→통합Dataset(134열)→모델→조기경보→검증→Excel | 완료. 28단계 PASS. **codex-runtime python 으로 실행**(sklearn), node mjs export 힙 8GB |
| `analysis_pipeline/expansion_check.py` + `vocab_baseline.json` | 원본 갱신 사전점검(스키마 드리프트·행수·신규 범주값·shape·날씨 커버리지). `--write-baseline` 로 기준선 갱신 | 완료. 기간 확장 E3 에서 사용 |
| `analysis_pipeline/knead_psd_feature_pipeline.py` + `schemas/knead_psd.json` + `verify_knead_psd.py` + `export_knead_psd.py` | 혼련물 입도(PSD) → 생산LotNo 단위 5관리점 특성. LotNo 없는 행 미연결 보존 | 완료. 검증 4항목 PASS. 혼련입도 연결 1,438/1,783 |
| `analysis_pipeline/material_cfmg_feature_pipeline.py` + `schemas/material_cfmg.json` + `verify_material_cfmg.py` + `export_material_cfmg.py` | CFMG 원료 품질 → 원료 로트+등급 성적. 혼련 시각 이전 [t-90,t-30) 창 BOM 가중 대표값(build_lot_dataset) | 완료. 검증 4항목 PASS. 원료 연결 1,703/1,783 (96%). 통합 Dataset 112열 |
| `analysis_pipeline/config.json` | 경로·기간·제품필터·지점 설정 | 완료. sources **10개** (`material_usage` 추가) |
| `analysis_pipeline/schemas/{group1..4,weather,knead_psd,material_cfmg,dry_furnace,binder_type}.json` | 원본 기대 구조 (이름 기준, 열이동 자동 대응, 이름변경 시 하드 실패) | 완료. 드리프트 메시지 확인 |
| `analysis_pipeline/schemas/binder_type.json` | 배합코드 → 바인더 유형(일액형/이액형) 정적 매핑. `1_혼련_배합_바인더.xlsx` 29행 | 완료. build_lot_dataset 이 직접 소비(별도 단계 없음) |
| `analysis_pipeline/core/{config,sources,hashing,manifest}.py` | 공용 로더·해시·이력 | 완료 |
| `analysis_pipeline/rebaseline_hashes.py` | 원본 갱신 확정 시 SOURCE_HASHES 재작성 | 완료 |
| `analysis_pipeline/weather/load_weather.py` | 기상 CSV(cp949) 병합 → 시간별 테이블 | 완료. 10,249행, 결측 0 |
| `analysis_pipeline/weather/attach_weather.py` | 혼련시작·성형 작업일자 정시 매칭 → 로트 단위 집계 | 완료. G1 285행·G2 303행, 매칭율 100% |
| `analysis_pipeline/weather/verify_weather_link.py` | CSV·Excel 독립 재계산 검증 | 완료. 7항목 PASS |
| `analysis_pipeline/weather/export_weather.py` | 검토용 xlsx (openpyxl) | 완료 |
| `analysis_pipeline/group3_feature_pipeline.py` | 성형검사 → 로트+shape (소지비중·온습도·평가) | 완료. 685 로트+shape |
| `analysis_pipeline/group4_feature_pipeline.py` | 후공정검사 → 로트+shape (물성·화학·평가) | 완료. 287 로트+shape |
| `analysis_pipeline/build_lot_dataset.py` | 층1 8조각 + 제품화학 + 혼련 추가변수 + `바인더유형`(배합코드→유형, 별칭 96→9) → 통합 Dataset | 완료. **1,783행 × 134열**. period/product_filter 적용 |
| `analysis_pipeline/verify_lot_dataset.py` | 통합 Dataset 원본 독립 재현 | 완료. 16항목 PASS (입도·원료·건조로·제품화학·혼련추가·바인더유형 재현) |
| `analysis_pipeline/export_dataset.py` | 통합 Dataset 검토용 xlsx | 완료 |
| `dashboard/streamlit_app.py` | POC 대시보드 (이미지_1) + 라우터. 메뉴 **9개 전부 동작**(대시보드·Lot 조회·데이터 관리·통계 분석·품질 예측·불량 원인 분석·**규격 적합 분석**·모델 성능·시스템 관리) | 완료(2026-09-11 워킹트리, 미커밋). 포트 8502. Dataset + 모델 결과 + manifest 소비. 품질 Trend 2분할, 품질 예측=joblib 정방향 what-if(바인더유형 등 전체 범주형 채움 버그 수정). 대시보드 "규격 대비 판정"→"규격 적합 요약+규격 부적합 상세(Pareto)". "최적 조건 추천"→**"규격 적합 분석"**(경계여유·분포+규격선·그룹별 부적합률·월별 적합률 추세) 로 대체. 9개 메뉴 스모크테스트 콘솔에러 0 |
| `dashboard/data_access.py` | 대시보드 데이터·모델 결과·manifest·해시·joblib 아티팩트 로드 | 완료. `run_paths()`·`read_source_hashes()`·`load_model_artifacts()` 추가 |
| `run_dashboard.ps1` / `.claude/launch.json` | 대시보드 실행 | 완료 |
| `analysis_pipeline/models/train_models.py` | 4개 회귀. **B-1**: CORE_NUMERIC 13개(응답·데이터상태·계절중복 제거), 배합 one-hot min_freq 15. **B-2**: estimator 5개(+Ridge_strong·ElasticNet), 선택 = 확장창 시간 홀드아웃 R², `generalizes` 플래그 | 완료. n=531/523. CV R² 0.30~0.42. **확장창 홀드아웃 R² 소지비중 +0.06(gen) / 부피비중 −0.03 / 기공률 +0.11(gen) / 압축강도 −0.16**. 회귀 4개 중 2개 미래 예측 불가 |
| `analysis_pipeline/models/verify_models.py` | 결정성·구조 검증 | 완료. **10항목 PASS** (선택 기준·generalizes 검증 추가) |
| `analysis_pipeline/models/early_warning.py` | 최종 불량(①∪②, 32/716) 분류. 관문 규칙 baseline vs Logistic(balanced). 위험 점수·관찰 목록 | 완료. 홀드아웃 recall@30% 0.55(규칙 0.45), PR-AUC 0.14, 확장창 불안정. **안전망 아님 — 검사 우선순위 참고용** |
| `analysis_pipeline/SCHEMA.md` | 구조·갱신절차 문서 | 완료 |

절차·시나리오는 [analysis_pipeline/SCHEMA.md](analysis_pipeline/SCHEMA.md).

## 분석 스크립트 (core 로 이관됨)

| 파일 | 역할 | 검증 상태 |
|---|---|---|
| `analysis_pipeline/lot_feature_pipeline.py` | Group 2 특성·shape·G3·G4 연결 JSON | core 이관 완료. 시범·전체 303개 재현 PASS, 회귀 diff 0 |
| `analysis_pipeline/verify_raw_pilot.py` | Group 2 독립 재계산 검증 | core 이관 완료(재계산 로직은 독립 유지). 전체 303개 PASS |
| `analysis_pipeline/group1_feature_pipeline.py` | Group 1 단일·복수 로트 특성 JSON | core 이관 + 결함 6~8 수정. 전체 276개 PASS, 회귀 diff 0 |
| `analysis_pipeline/verify_group1_pilot.py` | Group 1 독립 재계산 검증 | core 이관 완료(재계산 로직은 독립). 전체 PASS |
| `analysis_pipeline/export_workbook.mjs` / `export_group1_workbook.mjs` | 검토용 Excel | 완료. 수식 오류 0 |
| `analysis_pipeline/finalize_full_analysis.py` | Group 2 후처리(공통242·확장통계) | 하드코딩 상수(92354/303/242/186) 때문에 오케스트레이터에서 제외. Step 2에서 데이터 기반 재구현 예정 |
| `analysis_pipeline/inspect_group1_invalid.py` | Group 1 구조 진단 | 완료(미이관, 진단용) |
| `analysis_pipeline/render_*.mjs` | 화면 검사 | 미이관 |

이관 후 스크립트는 `--config` 또는 `--project-dir` 를 받으며, 열 위치는 `schemas/` 에서 이름으로 해석한다.

## Group 1 새 스키마 핵심

- 실행 범위: `--pilot-lots ...` 또는 `--all-lots`
- 로트 상태: `단일로트`, `복수로트`, `성형LOT미정`, `공란`, `기타형식`
- 복수 로트 원본 행은 bridge로 각 로트와 연결한다.
- 공정 통계는 연결된 로트마다 계산한다.
- 수량·중량은 `전용`과 `공유 미배분`을 구분한다.
- 원본 상세에는 source row를 한 번만 기록한다.
- 미연결 원본도 결과에서 보존한다.

## 다음 단계 (사용자 확인된 순서)

- ~~Step 0: 재사용 인프라~~ 완료
- ~~Step 1: 날씨 연계~~ 완료 (G1·G2 시점, 매칭율 100%, 독립 검증 PASS)
- ~~Step 2: G3·G4 집계 + 통합 Dataset~~ 완료 (686행 × 81열, 10항목 검증 PASS, 필터 적용)
- ~~Step 3: Streamlit 대시보드~~ 완료 (이미지_1, 포트 8502)
- ~~Step 4: 기초 예측 모델~~ 완료
- ~~모델 개선 B-1·B-2~~ 완료 (feature 축소 + 확장창 홀드아웃 선택). **결과: 회귀 4개 중 2개 미래 예측 불가(`generalizes=false`), 나머지도 폴드별 불안정 → "공정 조건 → 정확한 품질 수치" 예측은 현 데이터로 불가 확정**
- ~~조기 경보(분류)~~ 완료 (최종 불량 위험 점수·관찰 목록). recall@30% 0.55, 관문 규칙 대비 근소 우위, **안전망 아님**
- **Step 5 (제조조건 최적화): 보류.** 회귀식 역산 = 노이즈 최적화. 데이터 크게 늘거나 DOE 나오면 재평가
- ~~대시보드 "규격 적합 분석" 화면 신설 (Phase 1·2) + 품질예측 버그 수정~~ 완료 (2026-09-11)
- ~~POC 1차 마무리~~ 완료 — [POC_1차_결과보고.md](POC_1차_결과보고.md)
- **다음: 데이터 보강** (원료 실추적 연결·DOE·커버리지). 잔여 미연결 28개 조사, 미확정 규격 5개. 대시보드 미커밋 변경분 커밋은 사용자 확인 대기

## 알려진 미완료 사항

1. Group 1·2·3·4 통합 및 상관분석은 시작하지 않았다.
2. 복수 로트 공유 혼련 행의 온도·시간·전류 통계는 연결된 각 로트에 그대로 반영된다(규칙대로). 공유 행 1건이 여러 로트의 공정조건 통계에 동시에 들어간다. 수량·총중량만 `공유 미배분`으로 분리. 통합 단계에서 이 이중 반영 처리 방침 결정 필요.
3. `config.json` 의 `period` / `product_filter` 는 필드만 있고 아직 적용 안 됨 (Step 2).
4. 빠진 가설변수(혼련물 입도·원료/Binder 온도·건조온도)는 화면에 "미수집" 표기 예정 (Step 3).

## 수정된 결함 (2026-09-08)

6. `--pilot-lots` selection 5개 하드코딩(5개 미만 `IndexError`, 5개 초과 시 앞 5개만 기록) → 넘긴 로트 수에 맞춰 `시범 로트 N` 행을 생성하도록 변경. `--all-lots` 경로는 이전과 동일.
7. `selection` 라벨이 기본 시범 5개 전제 → `시범 로트 1..N`으로 일반화. 근거 문구는 기본 시범 5개 로트에만 표시, 나머지는 `사용자 지정 시범 로트`.
8. `import math` 미사용 제거, `aggregate()`의 미사용 인자 `original_headers` 제거, 미참조 상수 `PILOT_DEFAULT` 제거. `--pilot-lots` 중복값은 입력 순서 유지하며 제거.

수정 후 회귀 확인: 시범 5개·전체 276개 결과 JSON은 `selection` 시트를 제외하고 이전과 동일(값 차이 0). 시범 3개/7개 실행도 정상.

다음 작업과 완료 조건은 [HANDOFF.md](HANDOFF.md)를 따른다.

## 데이터 연계 파일 (E~D, 2026-09-09)

| 파일 | 소스 | 산출 | 검증 |
|---|---|---|---|
| `knead_psd_feature_pipeline.py` + `schemas/knead_psd.json` | `1b_혼련_입도.xlsx` | 생산LotNo 단위 5관리점, 미연결 보존 | `verify_knead_psd.py` 4항목 |
| `material_cfmg_feature_pipeline.py` + `schemas/material_cfmg.json` | `0_원료_CFMG.xlsx` | 원료 로트+등급 성적, [t-90,t-30) BOM 가중 | `verify_material_cfmg.py` 4항목 |
| `dry_furnace_feature_pipeline.py` + `schemas/dry_furnace.json` | `3b_건조_로온도.xlsx` | 시간별 6존, [생산종료,+24h] 창 존별평균 | `verify_dry_furnace.py` 4항목 |
| `quality_specs.json` | (수기 규격) | 확정 12개 + pending 5개 | 대시보드가 읽어 적합/이탈 판정 |
| `schemas/binder_type.json` | `1_혼련_배합_바인더.xlsx` | 배합코드→바인더유형(일액형/이액형) 29행 정적. build_lot_dataset 이 `바인더유형` 컬럼 생성 | `verify_lot_dataset` "바인더유형 매핑 재현" |

## B7 혼련 #1·#2 믹서 추가 (2026-09-10)

- `config.sources.group1` glob `1_혼련_B*.xlsx` 이 신규 `1_혼련_B7 1호.xlsx`(#1 Mixer, 2,691행)·`1_혼련_B7 2호.xlsx`(#2 Mixer, 18행)을 자동 인식. 헤더 구조 3·4호와 동일.
- **G1 연결 로트 663 → 764** (신규 101). G1연결 N→Y 101개 중 96개가 G2·G3·G4 보유 → **COMPLETE 590 → 686**.
- 회귀: 재실행 Dataset 변화가 (G1연결 N→Y 101 + 복수믹서 겹침 9)에 한정. 겹침 9개 중 2개(250526P0007·P0063)는 혼련최초시각이 앞당겨져 원료 [t-90,t-30] 창 이동 → 원료 가중값도 소폭 변동(정상 연쇄).
- 잔여 미연결(G4 있는데 G1 없음): 124 → **28** (4개 믹서 파일에도 없는 로트, B7 라인, 로트번호 표기 불일치/기록 누락 추정).
- `run_pipeline.py` node 힙 6GB → 8GB (Group1 워크북이 6GB 초과, 시스템 RAM 34GB).
- SOURCE_HASHES 15 → 18. 현재 run `outputs/run_20260910_173924` (27단계 PASS).

## MY-H53 제품 추가 + 공장 구분 (2026-10-01~07)

| 파일 | 변경 | 상태 |
|---|---|---|
| `analysis_pipeline/config.json` | `products` 3중 키(g34·g2·psd·knead) + `excluded_products`(MY-H53R) | 확정 |
| `core/products.py` | `split_material`·`split_recipe`·`product_of_knead`·`plant_of` — 제품이 늘어도 이 모듈을 고치지 않고 config 만 늘린다 | 확정 |
| `quality_specs.json` | `by_product` — M-25FR 2.96~2.98 / MY-H53 2.98~3.02 | 사용자 지정 |
| `group3_feature_pipeline.py` | 성형기·공장 수집 → Dataset +2열 | 확정 |

- 원본 8개 추가(혼련 2·성형 2·검사 2·입도 1·바인더 1). Dataset 1,783 → **1,947행**
- 공장 구분(B5·B6·B7): 소지비중 규격 적합률이 공장별로 갈린다(B5 50.2% / B6 55.8% / B7 62.4%, 규격은 동일). 한 로트가 두 공장에 걸친 사례 **0건**. 성형 모니터링은 B7 전용
- **MY-H53 은 1타 2개 성형** — 같은 (로트,설비,시각) 2행이 같은 측정값. 타 단위로 합쳐 깊이 1개·소비량 2개분

## 혼련물 대기시간 (별도 산출물, 2026-10-07~19)

| 파일 | 역할 | 상태 |
|---|---|---|
| `knead_wait_pipeline.py` | FIFO 재고 모사로 **타 단위** 대기시간 산출. `WAIT_CAP_H=4.0` | 확정 |
| `verify_knead_wait.py` | 같은 규칙 독립 구현 대조 (6항목) | PASS |

- **Dataset 에 넣지 않는다**: 변동의 35%가 로트 '안'에서 생기고 충진깊이와의 관계도 로트 내에서만 나타난다(로트 간 +0.058 → 혼련 통제 후 +0.038 로 소멸). 로트 평균으로 누르면 사라진다
- 산출: `knead_wait/shot_wait.json` — 220,014타 / 통계사용 193,722 / 4h초과 26,292 / 산출가능 로트 352·634
- 제외: 전체0행 2,057 · 조정품 2,651 · 단중없음 45,535
- **로트 경계 방식 유지** (2026-10-19 사용자 지시) — 로트가 다르면 연계하지 않는다

## 조정품 제외 + 상한 4h (2026-10-15~19)

| 파일 | 변경 |
|---|---|
| `lot_feature_pipeline.py` | `_adjust` 플래그(재료번호 공백), `valid` 에서 제외, `조정품행수`·`조정품비율` 2열 |
| `build_lot_dataset.py` | Dataset 에 `조정품행수` (138 → **139열**) |
| `verify_raw_pilot.py` | 같은 규칙 독립 구현 대조 |
| `models/train_models.py` | 원료 feature 화학 3개 → 물성 3개(부피비중·기공율·흡수율) |
| `run_pipeline.py` | Excel 2단계 사전 점검 후 SKIP (`@oai/artifact-tool` 설치 불가) |
| `dashboard/streamlit_app.py` | 제품·바인더유형 다중 필터, 상한을 scope 에서 읽기, SKIP 사유 표시 |

- 조정품 2,917행(0.59%) — 96.1%가 로트 선두, NG 기록률 77.7%(정상 3.6%). **비가동 0행과 다른 집단**(겹침 263행)이라 별도 열로 센다
- 상한 4h: 2h 는 가설 검증 불가(2h초과 표본 0), 6h 는 95% 분위가 3.21→4.77h 로 벌어짐
- 모델 확장창 홀드아웃 R²: 소지비중 +0.133 / 기공률 +0.192 / 압축강도 **+0.085**(물성 교체로 음수→양수) / 부피비중 +0.019 미일반화

## 샘플 단위 연계 (별도 산출물, 2026-10-20)

| 파일 | 역할 | 상태 |
|---|---|---|
| `sample_link_pipeline.py` | G3 `제품검사 의뢰번호`+`차수` = G4 `의뢰번호`+`차수` 로 **벽돌 1매** 단위 연결. 자체 검증 6항목 | PASS |
| `export_sample_link.py` | Excel 5시트(읽는법·요약·샘플연계·집계기준·검증). G3·G4 파일명·엑셀행으로 원본 추적 | PASS |
| `schemas/group3.json` | `final_req_no` 역할 추가(required false — 채움률 13.3%) | 확정 |

- 산출: `sample_link/sample_link.json` — **3,814매** (M-25FR 3,504 · MY-H53 310). 로트 불일치 6건 제외
- **로트 단위 Dataset 을 대체하지 않는다** — 로트 단위는 혼련·성형 조건과 품질, 샘플 단위는 중간 관문과 최종 물성의 관계
- 근거: 품질 변동의 31~33% 가 로트 '안' 에서 생기고, 로트의 54~69% 가 한 로트 안에서 적합·이탈이 공존한다. 로트 평균을 라벨로 쓰면 절반이 부정확하다
- MES `표본추출수 2 · 불량허용수 0` 과 일치 — 같은 2매를 성형검사·후공정에서 각각 측정

## 후공정 검사 원본 교체 + 로트 복구 (2026-10-21)

| 파일 | 변경 |
|---|---|
| `group4_feature_pipeline.py` | **2패스 구조** — 1패스에서 의뢰번호→로트 매핑 수집(G4 자체 + G3 `제품검사 의뢰번호`), 2패스에서 복구. `recover_lot()`, `lot_source` 필드, `로트복구행수` 열 |
| `verify_lot_dataset.py` | 같은 복구 규칙을 **독립 구현**(본체 코드 재사용 안 함) |
| `schemas/group4.json` | `memo` 역할 추가(59번 열, required false) |
| `models/train_models.py` | C-2 — 공장 변수 제거. `공장`·`성형기` 숫자변환 제외 |

- 원본: `4_검사_B7_M-25FR.xlsx`(11,476행) · `4_검사_B7_MY-H53.xlsx`(2,064행). 기존 5개는 `_archive_g4/` 로 **이동**(삭제 아님 — 기존에만 있는 2건 보존 + 이관 회귀 대조)
- 복구: 비고 로트번호 6,252 + 하이픈 의뢰번호 624 = **6,876건**. 확인필요 2,452건은 건수만 기록
- 유효 행 1,642 → **11,088**. 최종물성 커버리지 40.3% → **99.6%**

## 혼련 사용 자재 + 원료 시간창 교정 + 입도 정정 (2026-10-27)

| 파일 | 변경 | 상태 |
|---|---|---|
| `material_usage_pipeline.py` (신규) | 배치 머리행(총중량·혼련시작시각)으로 경계 → 자재 묶음 11개 비율 + 로트 집계 + 원료 Lot 실연결 | 완료 |
| `verify_material_usage.py` (신규) | 같은 규칙 **독립 재구현** 대조 (8항목) | PASS |
| `export_material_usage.py` (신규) | Excel 9시트(읽는법·요약·로트별·변수분산·배치·제외병합·실연결·자재묶음·집계기준) | 완료 |
| `schemas/material_usage.json` (신규) | 51열, 역할 22개. `생산 버젼` 은 MES 생산버젼(M201 단일) — Dataset 의 `배합` 과 다르다 | 확정 |
| `build_lot_dataset.py` | **`MAT_WINDOW_BACK` 90→45 · `MAT_WINDOW_GAP` 30→0**. `material_cfmg_by_size()`, `원료_창내등급수`→`원료_창내입도수` | 확정 |
| `verify_lot_dataset.py` | 창을 **독립으로** 45/0 기재, 입도 용어 정정 | PASS |
| `material_cfmg_feature_pipeline.py` | `GRADE_MAP`→`SIZE_MAP`, `BOM등급`→`BOM입도`, 체분석 근거를 모듈 주석에 기록 | 확정 |
| `verify_material_cfmg.py` · `export_material_cfmg.py` · `expansion_check.py` | 입도 용어·`lot_size_keys`·`size_coverage` 정정 | 확정 |
| `schemas/material_cfmg.json` | `roles.grade`→`roles.size`, description 에 입도 근거 명시 | 확정 |
| `dashboard/streamlit_app.py` | `MAT_PROXY_NOTE` 창 표기 + 입도 안내, `원료_창내입도수` | 확정 |
| `quality_specs.json` | pending "등급별"→"입도별" | 확정 |
| `run_pipeline.py` | `material-usage-aggregate`·`-verify`·`-export` 3단계 추가, 해시 대상에 `material_usage` 포함 | 완료 |

- 산출: `material_usage/material_usage.json` — 배치 **12,096**(사용 12,067 · 병합 11→10 · 제외 18) · 로트 **837** · 원료 Lot 실연결 **24,330**(미매칭 0)
- **Dataset 에 넣지 않았다** — 상관·분산 보고 완료, 사용자 승인 대기. 혼련물 대기시간과 같은 방식
- 시간창 적중률 **17.9% → 95.1%**. 확장창 R² 네 지표 모두 상승(소지비중 +0.226 · 기공률 +0.256)
- 병합은 **성형 Lot 동일 조건 필수** — 검증이 이 결함을 잡았다(Lot 다른 조각을 합치면 상대 로트가 80.7% 로 떨어진다)
- CFMG 4종은 **입도**(5-3mm·3-1mm·1mm이하·Mill 미분)이고 품질 등급이 아니다. 접두 C=혼련 소비/T=입고 시험, 접미는 공장번호(B7=`_2`)
- SOURCE_HASHES **27개** 재기준선 완료

## 조건 관리범위 감시 (2026-10-28)

| 파일 | 역할 | 상태 |
|---|---|---|
| `analysis_pipeline/process_ranges.json` (신규) | 조건 범위 후보 + 도출 방법 + **한계** 를 함께 담는다. 규격이 아니라 감시 기준 | 확정 |
| `dashboard/data_access.py` | `load_process_ranges()` 추가 | 확정 |
| `dashboard/streamlit_app.py` | 메뉴 10번째 **「조건 관리범위」** 신설(4부: 권고범위·안밖비교·지표별조합·이탈로트+CSV). 헬퍼 `_range_label`·`_violations`·`_range_mask`·`_cpk` | 완료 |

- **지표별로 유효 노브가 다르다**(조합 15가지 전수 비교, M-25FR):
  압축강도 Cpk 0.88 → **1.40**(전류+성형압, n=147) · 부피비중 0.97 → **1.43**(성형압 단독, n=314) ·
  기공률 0.66 → 0.70(현 노브로는 불가)
- **부피비중은 성형압이 지배한다** — 성형압 빠진 조합은 오히려 나빠진다(전류+바인더온도 0.70 vs 1.27)
- 4개를 묶으면 Cpk 1.55~1.56 이지만 표본이 91 로 줄어 **2개 조합이 실용적 균형점**
- 교락 2중 제거: 시기(생산일자 부분상관 — 전류→기공률 −0.098 → **−0.380** 강화) · 결측(성형압 보유 730행 안에서 재검정)
- 재현: 2023·2024·2025 세 해 모두 같은 방향(기공률 SD 10~47% 감소)
- **진공도·성형시간·액상투입은 소멸** — 현재 조업 범위에서 품질과 무관
- 기공률은 양측 규격(1.0~4.0)이라 SD 가 줄어도 평균이 하한으로 내려가 Cpk 가 상쇄된다 → **DOE 대상**
- 기존 결함 수정: 규격 적합 분석의 그룹 축 '제품' 선택 시 `KeyError` (선택지에 있는데 매핑 누락)

## 구 후공정 검사 루트 복원 (2026-10-28)

- DRM 해제 과정에서 `_archive_g4/` 의 구 G4 **5개가 루트로 복원**됐다. `config.sources.group4`
  패턴(`4_검사_B*.xlsx`)에 걸려 해시 대상이 27 → **32개**로 늘었다 — 그대로 실행하면
  10-21 에 교체한 구 데이터가 다시 섞인다
- 처리: 루트의 **DRM 해제본으로 archive 를 덮어쓰고** 루트를 비웠다(해시 일치 확인 후 삭제).
  archive 가 DRM 상태로 남으면 이관 회귀 대조 때 읽을 수 없다
- 재발 방지: 구 G4 5개를 `.gitignore` 에 등록(`/4_검사_B7 1호.xlsx` 등 루트 한정).
  archive 와 현행본 2개는 추적 유지 — `git check-ignore` 로 확인
- 현행본은 **루트가 정상 위치**다: `4_검사_B7_M-25FR.xlsx`(11,476행) · `4_검사_B7_MY-H53.xlsx`(2,064행).
  archive 에 없어야 맞다

## 커밋본 읽기 + 혼련기 열 + 계측실패 (2026-11-04)

| 파일 | 변경 |
|---|---|
| `analysis_pipeline/core/snapshot.py` (신규) | HEAD 커밋본을 `outputs/_source_snapshot/` 에 푼다. 미커밋·커밋본 DRM 은 작업 폴더 판, 출처 기록 |
| `analysis_pipeline/core/config.py` | `source_root()` — `FUTUREM_SOURCE_ROOT` 가 있으면 스냅숏을 읽는다 |
| `run_pipeline.py` | 0-a `source-snapshot` 단계. 해시 확인은 스냅숏에 대해 |
| `analysis_pipeline/config.json` | `group4` 패턴 `4_검사_B7_[MY]*-*.xlsx` — 현행본 2개만 |
| `group1_feature_pipeline.py` | `INVALID_RULES`(혼련물 온도 < 0) · `혼련물온도_계측실패행수` 열 · issues 기록 |
| `verify_group1_pilot.py` | 같은 규칙 독립 구현 |
| `build_lot_dataset.py` | `혼련기`·`혼련물온도_계측실패행수`·`열풍로온도_평균`(#3·#4 만)·`열풍로_상태` → **143열** |
| `verify_lot_dataset.py` | 혼련물 음수 제외 재계산 · 「혼련기 라벨 재현 · 음수 온도 없음」 검증 추가 |
| `dashboard/streamlit_app.py` | 사이드바 「혼련기」 필터 · 품질 Trend 분리 기준에 「혼련기」 |
| `.gitignore` | `outputs/_source_snapshot/` |

- run `outputs/run_20261104_151154` — **36단계: 34 PASS + 2 SKIP**. 모델 R² 변화 없음
- 계측실패 건수는 로트+혼련기 합 1,621 / 고유 원본 행 1,575 (공유 행 504 의 중복 계상)

## 품질 Trend 그래프 개선 (2026-11-04)

| 파일 | 변경 |
|---|---|
| `dashboard/streamlit_app.py` | `WEATHER_PROXY_COLS` 경고 · 빈 달 None 삽입(선 끊기) · `POINT_GRAINS`·`GRAIN_MAP`·`POINT_MAX=5000` · `_points()` |
| `dashboard/data_access.py` | `load_batch_points()`(혼련 원본 행, 공유 배치 펼침, 혼련물 음수 제외) · `load_sample_points()` |

## 조사 스크립트 (읽기 전용, 파이프라인 미포함)

| 파일 | 용도 |
|---|---|
| `tmp_cap_compare.py` | 재고 상한 2~6h 비교. 제품 단위 연속 FIFO |
| `tmp_blank_pallet.py` | 재료번호 공백 행 성격 검정 |
| `tmp_zero_shots.py` | 치수·깊이 0 샷 빈도와 조정품 교차 |
| `tmp_pallet_rule.py` | Pallet No 표기 규칙 전수 검정 |
| `tmp_pallet_date.py` | 성형 Pallet 날짜 불일치 규명(08시 작업일 경계) |
| `tmp_overlap_list.py` → `tmp_overlap_export.py` | 혼련물 중첩 277건 → 생산부서 공유 엑셀 |
| `tmp_spec_compare.py` | 규격 수정 전후 비교(현재 / 규격교체 / 최악값 3단계) |
| `tmp_sampling_density.py` | 검사 1건이 대표하는 물량(개수·중량) |
| `tmp_sampling_rule.py` | 샘플링 규칙 검증(물량 연동 vs 로트당 고정) |
| `tmp_ml_bottleneck.py` | 분산 분해·커버리지로 ML 병목 진단 |

전부 원본을 고치지 않는다. 산출물은 stdout 요약 또는 별도 파일.

## 품질관리(QM) 직접 조회 수집 (2026-12-04 ~ 07, LOG 74) — 파이프라인 밖

- `analysis_pipeline/collect/qm_client.py` — 품질관리 조회 손(읽기 전용, `&sso · &init · &find*` 만 허용). 스킬 refractory-mes-data 의 `mes.py` 세션 바탕을 빌림
- `collect_product_inspect.py` — 제품검사(q110207140) 불소성(`v_strProdGr=20`) 수집. 달 → 주 → 하루 → ORA-01427 날 건너뜀 · `progress.json` 이어 받기 · 원본 `raw/qm/product_inspect_unfired/<연도>/*.xml.gz` · DB `data/quality.db`(`fetch_log` · `qm_inspect` · `qm_inspect_change` · `qm_columns`)
- `verify_product_inspect.py` — 해마다 5기준(완결성 · 엑셀 대조 · 열 대응 · 보존 · DRM). 엑셀 = 검사 All 추출본(`core/g4_all.to_legacy_rows`) + 커밋 G4(git 에서 바로 읽음). 결과 `verify_<연도>.json`
- `retry_skipped_by_material.py` — 건너뛴 날을 재질별(`<재질>*`)로 다시 조회
- 검증: 2023~2026 34,384행 5기준 통과(LOG 74). **파이프라인 · Dataset 은 아직 이 DB 를 읽지 않는다**(S3 승인 전)

## ④ C3 매일 갱신 · 3σ 등급 이탈/경보 (2026-12-15, LOG 89 · 90) — 이 절이 최신

- `analysis_pipeline/daily/`: `collect_daily.py`(어제까지 · 다시 받기 30 · 7 · 3일 · 배합이력 — 걸린 달의 progress 열쇠를 지우고 수집 코드 그대로 · 기상청만 3번) · `daily_update.py`(수집 → run `--no-current`(화 ~ 금 `--quick-verify` · 월 전체) + 메모리 안전장치 → 관문 → 교체 · 8502 → 정리(이 도구 run 최근 3개) → 메일 · msg · `outputs/daily_status.json`) · `daily_mail.py`(HTML 표 · company-mail draft → preview-send → send-draft) · `daily.ps1`(예약 `Futurem_Daily` 월 ~ 금 05:30)
- `run_pipeline.py --quick-verify` — 독립 재현 검증 12개 SKIP(3σ 검증 · 원본 확인 남김) · manifest `verify_mode`
- `spc_alarm_pipeline.py`: 보이는 등급 이탈 · 경보(SHOW) · 28일 · 등급별 % · 산출물 `cases` · `monthly` · `plant_month` · `verify_spc_alarm.py` 14항목
- 대시보드 3σ 패널: 기간 「이번 달」 기본 · 제품 × 공장 · 건 목록 · 월별 탭 · 표 높이 auto · 통계제외 체크 글
- `.gitignore`: `outputs/daily/` · `outputs/daily_status.json` · `raw/qm/daily/`

## ② 3σ 조기경보 + 공장 연결 ①② (2026-12-14 ~ 15, LOG 87 · 88) · 대조 run PASS · 교체됨

- 공장 연결 ①②: `core/qm_g4.EXTRA_COL` 에 `성형검사 의뢰번호`(R4P7_RQST_NO) · `재분석 원 의뢰번호`(REREQ_SRC_RQST_NO) 추가(All 추가 칸 5개) · `core/g4_all.LINK_EXTRA`(G4 양식으로 옮기지 않음) · `product_inspection_pipeline.build` 공장 순서 성형설비 → 로트 → ① → ② → 미상 · 새 칸 `공장근거` · `성형검사의뢰번호` · `원의뢰번호` · 독립 검증 `_verify_plant`(2항목)
- 새 단계 `spc-alarm` = `analysis_pipeline/spc_alarm_pipeline.py` → `run/alarm/spc_alarm.json`(summary · params · alarms · units · r3 · chart) · `spc-alarm-verify` = `verify_spc_alarm.py`(본체 안 가져옴 · 10항목 · `spc_alarm_verify.json`). `run_pipeline.py` 4-c(product-inspection 바로 뒤)
- 대시보드: `data_access.load_spc_alarm`(시험용 `FUTUREM_SPC_JSON`) · `streamlit_app._spc_panel` · `_spc_chart` — 첫 화면 KPI 아래. 산출물 없는 예전 run 이면 숨김
- 시험(run 없이 · 현재 run 데이터 · `outputs/_spc/`): 공장 연결 전 = LOG 86 성적 그대로 · 검증 10/10 PASS · 화면 8504 오류 0

## 대시보드 규격 표시 · 첫 화면 정리 (2026-12-14, LOG 85)

- `dashboard/streamlit_app.py` 만: `_settings`(규격 칸 조건 · 지표 1개면 정규화 잠금) · `_attach_spec`(`_평균밖` · `_근거`) · `_spec_layers`(속 빈 점 · 범위 밖 규격 글자 · 범례) · `kpi_row`(데이터 기준일) · `render_dashboard`(변수 중요도 · 품질 예측 · 관찰 목록 칸 뺌)
- 파이프라인 · run 불변. 관리자 「품질 예측」 · 「모델 성능」 화면 그대로

## B4 — 수집 사본 전 기간 · 메모리 · MES 손 사본 (2026-12-11 ~ 14, LOG 84)

- 현재 run `outputs/run_20261214_082205` — **43단계: 40 PASS + 3 SKIP** · Dataset **7,859 × 257** · 범위 2023-01-01 ~ 2026-12-10 · 대시보드 첫 화면 기간 2026-01-01
- 범위: `core/db_source.SCOPE_FROM` · `core/db_raw._in_scope` · `core/qm_g4.LONG_FROM/OTHER_FROM` · 날씨 `WEATHER_FROM/TO`
- 메모리: `db_source._g2_rows`(G2) · `db_raw._gen_rows`(검증 읽기 하나씩 · `open_rows` 는 islice)
- 검증 기준: `verify_material_usage` 원료 Lot 실연결 = 입고검사 대상만 전수 · `lot_specs.apply` 제품 빈칸 행엔 규격 안 붙임
- 수집: `collect/vendor/refractory_mes_20261211/`(MES 스킬 사본) · `collect/qm_client`(사본 싣고 ep-login 이름 확인) · `collect/ep_guard.py` · `collect/ep/ordinary_only.js`(평소 Edge 로그인만) · `collect/collect_mix_history.py`
- 알려진 것: 1c 집계 · 성형 1타 검증 단계는 이 PC 에서 여유 메모리 0.3 ~ 0.7GB 까지 내려감(통과) · 매일 run(C3)이면 다른 큰 작업과 겹치지 않게

## C2 — 날씨 DB · 성형 1타 Parquet (2026-12-10 ~ 11, LOG 83)

- 현재 run `outputs/run_20261210_193525` — **43단계: 40 PASS + 3 SKIP** · Dataset 6,706 × 257 · 원본 = 전부 직접 조회 DB(날씨 포함) · 파일 원본 = reference 만
- `analysis_pipeline/collect/collect_kma_weather.py`(새) 기상청 API허브 kma_sfctm3 · `--from/--to/--until/--refetch` · `data/kma_weather.db` · `raw/kma/sfctm3_138/`
- `core/db_source` 키 `weather`(`_weather_table` · `weather_rows` · `WEATHER_FROM/TO` = 2023-08-01 ~ 2026-11-23) · `core/db_raw.weather_csv_rows` · `open_csv_rows` · config `db_sources.weather` · `db_raw_dirs["kma_weather.db"]`
- `shot_db_build` · `verify_shot_db` = **Parquet**(`--out-dir` · `--dir`) · 대시보드 `data_access.shot_db_path`(폴더) · `_shot_read`(pyarrow.dataset) — 현재 run 은 아직 SQLite(`shot_points.db`)라 대시보드는 JSON 길로 읽는다(새 run 에서 Parquet)
- 알려진 것: 전 제품 성형 1타 화면 시간의 대부분은 칸 집계 · 브라우저 그리기(읽기 아님) · 배합이력은 따로 받는 스크립트(`outputs/_b1/collect_mix_history.py`)

## C1 — 성형 1타 조회용 SQLite · G4 ② · run 끝 사본 정리 (2026-12-10, LOG 82)

- 현재 run `outputs/run_20261210_182820` — **43단계: 40 PASS + 3 SKIP** · Dataset **6,706 × 257**(이전 run 과 바이트 같음) · run 0.58GB(원본 DB 사본 지움)
- `analysis_pipeline/shot_db_build.py`(새) shot_fill.json · shot_wait.json → `shot_fill/shot_points.db`(표 shot_fill · shot_wait · meta, 상대충진(타) · 이상치 미리 계산) · `verify_shot_db.py`(새, 독립)
- 대시보드 `data_access.shot_db_path` · `load_shot_points_db` · `load_knead_wait_db` · `knead_wait_meta` · `_shot_frame` · `streamlit_app._shot_points_for` · `_knead_wait_block` — DB 있으면 고른 로트만, 없으면 JSON. 시험 때만 `FUTUREM_SHOT_DB`
- G4 ②: `core/db_source` 키 `group4`(`_g4_table` · `g4_all_rows`) · `core/db_raw.g4_all_rows` · `g4_all_sources` · `product_inspection_pipeline._all_sources` · `verify_lot_dataset` All 읽기 · config `db_sources.group4` · `db_raw_dirs["quality.db"]`. `qm_product_inspection` 블록(S3)은 db_sources.group4 가 있으면 건너뜀(코드 · config 는 남김)
- `run_pipeline.py` 단계 `shot-db-build` · `shot-db-verify` · 마무리 `qm_copies`(사본 해시 기록 · 전부 PASS 면 지움)
- 알려진 것: 성형 1타 전 제품 보기는 JSON 길보다 2.3초 느림(개선안 보고 예정)

## B2 — 원본을 엑셀 대신 직접 조회 DB 에서 (2026-12-08 ~ 09, LOG 79)

- 현재 run `outputs/run_20261209_132533` — **42단계: 39 PASS + 3 SKIP**(g2-fill-ratio-check SKIP 추가 — DB 에 엑셀의 충진비율 열 없음) · Dataset **6,706 × 257**(+ 분석제외_사유) · 통계제외 18
- 실행: `.venv/Scripts/python.exe -X utf8 run_pipeline.py --config analysis_pipeline/config.json` — `--no-current` 를 붙이면 current.txt 를 안 바꾼다(대조 run)
- `core/db_source.py`(새) DB → 엑셀 로더와 같은 `Table` · 대응표 `schemas/db_map/<화면>.json` 6개 · 범위 (가-1) `SCOPES` · 꼴 `convert` · 1c 배치 = (설비 · 혼련시작) · G1 = 1c B7 배치 머리행 · `material_usage_binder` = 바인더 판정용 1c 전체 · `psd_spec_rows`
- `core/db_raw.py`(새) 검증용 독립 읽기 `open_rows`(검증 9곳이 씀) · `core/config.source_files` → `cfg.db_sources` 면 `DbSource` · `core/sources.load_source` → DB 면 `build_table`
- `core/mix_binder.py`(새) 품질관리 재질별배합이력(q110202150) 원본 응답 `raw/qm/mix_history/` → 배합 → 바인더유형 표 · 시험 제조 · 그 밖 바인더 = 통계제외 · 별칭 96→9 는 M-25FR 만
- `run_pipeline.py` `db-source-check`(DB 6개 + 배합이력 원본 응답 해시) · 원본 해시는 파일로 읽는 원본만(DB 로 바뀜 16 · 읽지 않음 2 = 기록만) · 엑셀 겹침 단계 4개 건너뜀
- `material_usage_pipeline` 바인더 혼재 로트 목록 `binder_mixed` · 보기 `python -X utf8 -m analysis_pipeline.tools.binder_mixed_list [--product … --dataset-only --csv …]`
- config: products **47**(DBH-4-2L 소성 제품 — 뺌) · `db_sources` · `db_raw_dirs` · `mix_binder` · `retired_source_patterns` · `sources.binder_type` 뺌
- 아직 엑셀/CSV: 날씨 CSV(C2 에서 API) · G4 는 S3 길(DB → All 양식) · reference(회귀 대조용)

## S3 — 제품검사 입력을 품질관리 DB 로 (2026-12-07, LOG 75)

- 현재 run `outputs/run_20261207_165721` — **41단계: 39 PASS + 2 SKIP** · Dataset **7,104 × 256**
- `core/qm_g4.py` DB → 검사 All 53열 + 추가 3칸 · `core/g4_all.py` 추가 칸 · 53열 머리글 확인 · `run_pipeline.py` DB 복사 · 원본 응답 대조 · `--resume-group2-verify`
- `verify_raw_pilot.py` 제품 모르는 검사 행은 G2 에 안 붙임(본체와 같게) · `verify_lot_dataset.py` 53열 확인
- `collect/collect_qm_screen.py` 화면 6개(품질관리 3 · MES 3) · MES 손 `MesReader`(원본 응답 보관) · 1c 열쇠 = 내용(ROW_NUM 은 순번)
- config: products 48 · group4 = `4_검사_QMDB_All_불소성.xlsx` · `qm_product_inspection`(db · raw_dir) · 기존 G4 · All 은 reference

## 현재 상태 (2026-12-01)

- 현재 run `outputs/run_20261201_172656` — **40단계: 38 PASS + 2 SKIP**. Dataset **7,083 × 256**. 2026-01~11 전 공정 반영(LOG 58)
- **신규**: `core/psd_all.py`(입도 All → 1b 양식 · 규격 행 · 겹침 제거) · `core/lot_infer.py`(연속추정, LOG 57) · `core/knead_from_usage.drop_committed_batches`(1c All 겹침 배치) ·
  `knead_psd_feature_pipeline.mes_specs_by_lot` · `core/lot_specs.psd_specs_by_lot` · `customer_verdicts` · 독립 검증 `_check_psd_specs` · `_check_customer`
- **판정**: 사내 `판정_*`(연결 시료 전체) · 고객사 `고객판정_*` · 입도 = MES 규격 행 · 대시보드는 Dataset 판정 열만 읽는다
- **검증 범위**: `verify_models` 가 학습과 같은 `model_products` 로 검증(12-01)
- **대시보드**: 제품검사 조회 · 품질 Trend 1시료 · 규격선 · 칸 집계 · 접속 승인 없음 · 주간/월별 접속 통계 · 모델 화면 「참고용」 안내
- **③ C단계(12-01 저녁, LOG 59)**: 제품검사 조회 = 탭 「시료 조회」 · 「시료 통계」(`_render_sample_query` · `_render_sample_stats` · `_sample_position`) · 「고객제출」 열(표 · CSV) ·
  「공장 미상 시료 포함」 체크(`_pi_view(include_unknown)`, 기본 꺼짐). 연결근거 열 · 필터는 붙이지 않음(사용자 지시). 파이프라인 · Dataset 변경 없음
- 규격 적합 분석 그룹별 부적합률: 표본 기준을 넘는 그룹 0개일 때 「적합률 하한(%)」 대입 오류 수정(D단계 화면 시험에서 발견). 화면 시험 120조합 오류 0
- ③ 「제품검사 조회 + 규격 일원화」 A~D 완료
- **LOG 67**: 클릭 기준선 층을 맨 아래로(점 툴팁 복구) · 그래프 `user-select: none`
- **LOG 66**: 품질 Trend 그래프 2 기본 `TREND_DEFAULT_G2` = 압축강도 · 부피비중 · 기공률
- **LOG 65**: 품질 Trend 범례 「이름 (n)」 `_count_legend`(labelExpr) — 점 그래프 색 · 모양 범례, 혼련 계단선 배치 수, 월 평균 로트 수
- **LOG 64**: 제품 칸 라벨(괄호 숫자) 바뀐 실행에서 `sb_products` 다시 넣기(브라우저 선택 맞춤) · 「그래프 그리기」 누른 실행은 숫자 맞추기 다시 실행 안 함
- **LOG 63**: 품질 Trend 극단값 그래프에서만 빼기 `_trend_fence`(`TREND_FENCE_K`=3.0) · `_show_fenced` · 규격선 켜면 이탈 점 유지 `_fence_keep_spec` · 「이상치 숨기기」와 묶음
- **LOG 62**: 사이드바 기간 `key="sb_dates"` + 범위 밖 잘라 맞춤 · 품질 Trend 점 그래프 `_month_axis`(매월 눈금선, 기간 따라 1·2·3개월) · 클릭 기준선 `_ref_line_layers`(최대 `REF_LINE_MAX`=5)
- **사이드바 제품 칸(LOG 61)**: 「제품 (로트 수)」 · 많은 순 · `_product_lot_counts` · `key="sb_products"` · 공장 · 기간 바뀌면 한 번만 다시 실행
- **품질 Trend(LOG 60)**: `_settings` · `_draw` · 「그래프 그리기」 버튼 그래프마다 하나(`_trend_block` · `trend_g1_draw`/`trend_g2_draw`, session_state `trend_g1_applied`/`trend_g2_applied`) · `_apply_filters` 공용 · `_trend_scope` · 사이드바 기간 기본 `DEFAULT_DATE_FROM`(2026-01-01) · `TREND_DEFAULT_G1/G2`

## 현재 상태 (2026-11-30)

- 현재 run `outputs/run_20261130_130954` — **40단계: 38 PASS + 2 SKIP, 전체 검증 PASS**. Dataset **7,070 × 245**
- **원본 읽기**: 커밋본 27개(`core/snapshot.py`, git 커밋본) + 새 MES 다운로드(DRM) → `analysis_pipeline/drm_extract.ps1`(Excel 읽기 전용) → `outputs/_drm_extract/*.json` →
  `core/drm_extract.materialize`(평문 사본 · 셀 값 해시). 양식 변환: `core/g4_all.py`(검사 All 2행=1시료) · `core/g2_all.py`(성형 28→27열) · `core/material_all.py`(원료 49열) · `core/knead_from_usage.py`(1c → G1)
- **config**: `sources`(파일 이름 목록 · 패턴 목록) · `sources_new`(2단계 대기: 입도 All) · `reference`(해시만 — 기존 G3) · `material_inbound`(CFMG·CFMR·CFMH 실연결) · `knead_from_usage` · `knead_condition_equipment=["B7"]` · `model_products`
- **신규 단계**: `product_inspection_pipeline.py`(제품검사 시료 16,046 · 규격 이력표 · 독립 검증 4항목) → `core/lot_specs.py`(Dataset 규격 · 판정 48열) → `verify_lot_dataset` 「로트 적용 규격 · 판정 재현」
- **조기경보**: Dataset `판정_<항목>` 열로 불량 라벨(없으면 예전 방식). `train_models` · `early_warning` 은 `model_products` 만 학습
- **사용자재**: 원료 묶음 CFMG · CFMR · CFMH 각 4입도 · 시험원료 CFMI · `inbound_by_lot`(실투입 물성) · 독립 검증 「실투입 원료 물성 재현」
- **공장 온·습도**: `기상청_성형시각` / `기상청_G3채취`(`attach_weather.link_group3`) / MISSING
- **대시보드 미완(③)**: 판정 17곳은 아직 quality_specs 직접 판정(값은 Dataset 판정 열과 같음 — 바뀐 로트 0) · 제품검사 조회 메뉴 · 시료 Trend · 규격선 없음
- 알려진 것: `vocab_baseline.json` 미갱신 · `use_container_width` 폐기 예정 · SKIP 2건(artifact-tool)

## 현재 상태 (2026-11-24)

- 현재 run `outputs/run_20261124_134815` — **38단계: 36 PASS + 2 SKIP, 전체 검증 PASS** · 원본은 git 커밋본에서 읽는다
- 대시보드 메뉴 **10개** (조건 관리범위 추가). 원본 **27개** 해시 일치
- 통합 Dataset **2,012 × 147열**. 검증 16항목 PASS. **최종물성 커버리지 99.6%**
- **바인더온도**: `바인더온도_평균` = 센서 (1)(이름 유지, 모델·권고 근거) · `바인더온도2_평균` · `바인더온도12_평균` 신설(2026-11-05).
  계측실패·상한(`INVALID_RULES`, 평균만 제외·원본 보존): 혼련물온도 ≤0 · 바인더온도(1) >150 · 바인더온도(2) =0 · 모터전류 =0 · 총혼련시간 =0 (2026-11-09).
  대시보드 품질 Trend: 고정 색 팔레트(`SERIES_COLORS`·`MIXER_COLORS`) · '이상치 숨기기'(`data_access.BATCH_INVALID_RULES`) · 높이 486/454 · 추세선(`_rolling_median`, 이동 중앙값 30/60/90일 · 최소 5점 · 간격 끊기) · 점 상한 300,000(툴팁 유지) · 「점 · 성형 1타」(`shot_fill_pipeline`·`verify_shot_fill`, 혼련 지표 혼련기별 계단선 `_step_lines`) · 5,000점 초과 canvas 렌더러 · 온도 표시 상한 80℃(`TEMP_DISPLAY_CAP`, 그래프에서만 숨김). 대시보드 혼련 배치 점: (1)/(2)/(평균) + 작업일(08시) 기상청 일평균·최고·최저 기온(`data_access.load_daily_weather`)
- 조건 관리범위: 바인더온도 ≥40℃ 권고 **철회**(2026-11-09, `process_ranges.json` `withdrawn`). 감시 조건 3개(전류·미분율·성형압)
- **바인더유형 = 1c 실투입 우선**(2026-11-24): `material_usage_pipeline.binder_by_lot` → `build_lot_dataset.binder_by_lot`(`--material-usage-json`). 1c 에 로트가 없으면 배합 매핑. 신규 열 `바인더유형_근거`·`이액형_배치비율`. 검증은 원본 1c 독립 재판정(LOG 49절)
- ⚠ **작업 폴더 새 원본 12개**(`*_2609-2611`, 미커밋·DRM)가 config 패턴(group1·material_usage)에 걸린다 — 저장소 config 로 돌리면 Group 1 에서 실패. 11-24 run 은 임시 config 로 커밋 원본 27개에 한정했다
- 대시보드 접속 기록 `dashboard/access_log.py` → `logs/dashboard_access.log`(.gitignore) · 시스템 관리 「접속 기록」
- 건조로 온도: 건조로 원본 설비명의 공장과 같은 로트만 연결(2026-11-17) — B7 799 · B5·B6 `타공장(미수집)` · 공백 `공장미상`. 검증 「건조로 공장 일치」
- 샘플 단위 연계 **3,814매** (검증 6항목 PASS)
- 모델 **n=589** — 라벨은 2,001행인데 B5·B6 에 혼련·성형 입력이 없어 탈락한다. 일반화 2개(소지비중 **+0.226** · 기공률 **+0.256**), 압축강도 +0.038·부피비중 −0.035 미일반화. 원료 시간창 교정으로 **폴드별 음수가 사라졌다**
- **SKIP 2건**: `group2-export`·`group1-export` — `@oai/artifact-tool` 이 공개 npm 에 없다(구 codex-runtime 내장). 분석 영향 없음, 필요 시 openpyxl 재구현
- SOURCE_HASHES **27개 재기준선 완료**(2026-10-27) — `--allow-source-change` 불필요
- `vocab_baseline.json` 2026-09-22 자 — MY-H53 추가 이후 미갱신
- 대시보드 `use_container_width` 폐기 예정 API — streamlit 올리면 깨진다

## 재생원료 수불 화면 1단계 (2026-12-16, 사용자 승인)

| 파일 | 역할 | 상태 |
|---|---|---|
| `dashboard/recycle_ledger_view.py` | 「품질분석」 화면 맨 끝 칸(12-16, 관리자 메뉴에서는 뺌) · 예전 관리자 메뉴 「재생원료 수불」 — 파연와 · 폐배토 SAP 기준 생산입고 · 혼련 출고(공장별 · 2026 제품별), 입고 − 출고, 월별 막대, 원물 입고 참고, 주석 | 완료. 정적 JSON 만 읽음. AppTest 3조건(연간 파연와 · 2026 월별 · 폐배토) 예외 0, 숫자 SAP 기준표와 같음 |
| `dashboard/streamlit_app.py` | 관리자 메뉴 목록 · RENDERERS 에 한 줄씩 추가 | 완료 |
| `outputs/analysis_20261210_recycle_volume/export_dashboard_data.py` | SAP 조회 결과(sap/gen_period.json · use_period.json) → `outputs/recycle_ledger/recycle_ledger.json`(long 513행) | 완료. 손 조회 결과 · 자동 갱신 없음(2단계 = SAP 수집 붙이기, 별도 승인) |

