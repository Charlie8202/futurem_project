# Claude Code 인수인계

## 먼저 읽을 파일

1. [CLAUDE.md](CLAUDE.md) — 데이터 취급과 분석 규칙
2. [CODE_STATUS.md](CODE_STATUS.md) — 코드별 완료·검증 상태
3. [LOG.MD](LOG.MD) — 작업 이력과 확정 수치
4. [analysis_pipeline/SCHEMA.md](analysis_pipeline/SCHEMA.md) — 재사용 파이프라인 구조·갱신 절차
5. [dashboard/README.md](dashboard/README.md) — 대시보드 실행·구성
6. [ENVIRONMENT.md](ENVIRONMENT.md) — 로컬 런타임

원본이 바뀌지 않았는지는 `python run_pipeline.py` 가 자동 확인한다.

## 현재 작업 위치

**Step 0(재사용 인프라) · 1(날씨) · 2(통합 Dataset) · 3(대시보드) · 4(예측 모델) 완료.**
**대시보드 표시형 화면 5개 추가 완료** (2026-09-09, Lot 조회·데이터 관리·통계 분석·모델 성능·시스템 관리). 기존 검증 데이터만 표시, 새 분석 로직 없음. 남은 3개 메뉴(품질 예측 대화형·불량 원인 분석·최적 조건 추천)는 데이터 보강 후. 품질 Trend 차트에 지표 선택 + 정규화(0~1) 토글 추가.

- 데이터 재실행: `python run_pipeline.py --config analysis_pipeline/config.json` (해시확인→G2→G1→기상→G3·G4→통합Dataset→예측모델→검증→Excel, **manifest 18단계 전부 PASS**, 약 5분)
- 대시보드: `.\run_dashboard.ps1` → http://localhost:8502 (streamlit·altair·scikit-learn 설치됨. `dashboard/requirements.txt`)
- config + `schemas/{group1..4,weather}.json` 로 원본 위치·구조를 관리. 열 이동 자동 대응, 이름 변경 시 하드 실패(수정 위치 안내).
- 이관 회귀: 재실행 결과가 이관 전 검증본과 값 차이 0.
- 날씨: 포항 138 시간자료 → 혼련·성형 시점, 매칭율 100%, 독립 검증 PASS.
- **통합 Dataset**: `outputs/run_*/dataset/analysis_dataset.json` — **로트+표준shape 686행 × 81열**. 층 1(G1·G2·G3·G4·기상) 5조각을 조인. 연결상태·data_source·데이터품질점수. `config.period`/`product_filter` 적용. 10항목 독립 검증 PASS.
- **대시보드**: 포트 8502. `이미지_1` 전 섹션 + 변수 중요도·Lot별 품질 예측 패널이 모델 결과에 연결됨. 라우터 구조(`dashboard/streamlit_app.py` 의 `RENDERERS`), 표시형 메뉴 5개 동작. `data_access.py` 에 `run_paths()`·`read_source_hashes()`·`meta["numeric_cols"]` 추가, `NUMERIC_HINT` 에 "종합" 포함(공장온도/습도_종합 수치화 → 상관 Heatmap 에 포함됨). `manifest.json` 도 읽음(시스템 관리 화면).
  - 메뉴별 render 함수: `render_dashboard/lot_query/data_mgmt/stats/model_perf/system`. 나머지 3개는 `PLACEHOLDER` dict 안내문.
  - Lot 조회 상세 컬럼 그룹은 `LOT_GROUPS` (헤더 이름 그대로). 통계 분석은 기술통계만(요약·히스토그램·산점도·상관·그룹비교).
  - 미리보기 서버는 세션에 묶임 — 사용자가 계속 띄우려면 별도 터미널에서 `.\run_dashboard.ps1`.
- **예측 모델**: `outputs/run_*/models/model_results.json` + `artifacts/*.joblib`. CV R² 소지비중 0.46 / 기공률 0.38 / 압축강도 0.29 / 부피비중 0.28. 홀드아웃(시간) R² 낮음/음수. 8항목 검증(결정성 재현 포함) PASS.
- 회귀 기준선(이관 전): `outputs/group1_full_analysis_20260908/`, `outputs/full_lot_analysis_20260908/` 등.
- 새 실행 결과: `outputs/run_<타임스탬프>/` (`group1..4/`, `weather/`, `dataset/`, `models/`) + `manifest.json`, `outputs/current.txt`.

## 다음 작업

우선순위 논의 결과(2026-09-09): **표시형 화면 5개(완료) → 데이터 보강 → 분석형 화면 3개 → Step 5** 순.

- **데이터 보강 (다음 우선)** — 원본 확보에 현업 리드타임 필요. 확보되면 아래 순서로:
  1. 기간 확장 등 원본 갱신: **Excel 은 전체 기간을 한 번에 재조회해 같은 파일명으로 덮어쓰기**(증분 추가 파일 금지). 날씨 CSV 만 증분 append 유지. 절차: `rebaseline_hashes.py` → `run_pipeline.py --allow-source-change`. 파일 위치는 프로젝트 루트, 이름은 접두어 규칙(`1_`~`4_`, `*_weather_data.csv`) 유지.
  2. **건조 공정 추가** (G3↔G4 사이): 건조로 = 고정 설비, 6개 포인트, 1시간 간격 온도 로그 → **로트번호 없는 시간축 로그**(날씨와 동일 구조). 로트의 건조 투입~배출 구간으로 매칭. 6번째 Layer-1 테이블로, `weather/` 코드 복제. **확인 대기**: 로트별 건조 투입/배출 시각 기록 유무, batch/연속로 여부, 포인트=공간위치 여부, G4 기존 `건조시간` 과의 관계.
  3. **원료 품질 추가** (G1 앞): 원료 로트(입고 배치) 단위 → 차원 테이블 + 생산로트↔원료로트 다리(투입 이력) 필요. **확인 대기**: 투입 이력 유무, 원료 종류·시험항목, 원료 로트번호 체계, 투입량 기록, 성적서 단위.
  → 건조온도·원료 변수는 미수집 가설변수 4개 중 2~3개를 채움. 모델 정확도 개선 여지 큼.
- **분석형 화면 3개** (데이터 보강 후): 품질 예측(대화형)·불량 원인 분석·최적 조건 추천. 모두 **로컬 Python/sklearn 계산**, 외부 API 미사용.
- **Step 5 — 제조조건 최적화**: Control 변수 권장 범위(학습 데이터 범위 내). 현재 홀드아웃 R² 음수 → **정직한 대안**으로 "과거 우수 로트의 조건 범위(경험적 분포)"를 먼저 제시 가능(모델 정확도 불필요, 243 COMPLETE 행으로 지금도 가능, "AI 최적점" 아님을 명시). 완전한 최적화는 데이터 보강 + 홀드아웃 R² 실무 수준 도달 후.
- 대안: 여기서 POC 1차 마무리(문서화), 데이터가 쌓인 뒤 `run_pipeline.py` 재실행으로 갱신.

각 Step 종료 시 보고·확인. 스키마·데이터 모델 확장(건조·원료)은 착수 전 사용자 확인.

## 재사용 원칙 (사용자 확정)

- 데이터 레이어 먼저 → 날씨 → 대시보드 → 모델.
- Dataset 단위: 로트 + 표준shape. 혼련은 로트 단위 집계 후 각 shape에 복제.
- 기상: 외부 API 호출 금지. 사용자가 CSV 직접 다운로드, 코드는 파일만 읽음.
- G3/G4 온·습도 = 성형 시점 공장 환경 → MEASURED 우선, 결측 시 기상청 ESTIMATED.
- 범위: 그룹별 가능한 최대. 각 분석·모델은 지표 있는 로트만.
- 빠진 가설변수(혼련물 입도·원료/Binder 온도·건조온도)는 화면에 "미수집" 표기.

## 확정된 분석 규칙

- Group 1 집계 키: `로트번호 + 설비코드`; Group 1에는 shape이 없다.
- Group 2 기본 집계 키: `로트번호 + 설비코드 + 표준shape`.
- 복수 로트 혼련 행의 공정 조건은 각 연결 로트에 반영하되 수량·중량은 공유 미배분 값으로 분리한다.
- Group 2·3·4는 그룹별로 먼저 집계한 뒤 연결한다.
- 검사 `채취일시`가 있으면 그 이전 Group 2 기록 수를 계산한다.
- 242개 공통 로트와 나머지 로트를 모두 보존한다.

## 주요 결과물

- Group 2 전체: `outputs/full_lot_analysis_20260908/`
- Group 1 첫 시범(구 스키마): `outputs/group1_pilot_20260908/`
- Group 1 새 스키마 시범 재현 검증: `outputs/group1_pilot_reproduction_20260908/`
- Group 1 복수 로트 검증: `outputs/group1_multilot_verification_20260908/`
- Group 2 재현 검증: `outputs/pipeline_reproduction_20260908/`, `outputs/pipeline_reproduction_second_20260908/`

파일명 한글이 터미널 코드페이지에서 깨져 보여도 파일 내용을 바꾸지 말고, Python `pathlib` 또는 UTF-8 출력을 사용해 실제 이름을 확인한다.
