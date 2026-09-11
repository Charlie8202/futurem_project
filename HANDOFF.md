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

**Step 0~4 + 대시보드 9개 화면 + E·P·C·D + 제품 화학·품질 규격 + 혼련 추가 변수 + B7 혼련 4믹서 + 배합-바인더 유형 + 모델 개선(B-1·B-2) + 조기 경보 + POC 1차 마무리 완료 (2026-09-11).**

현재 run `outputs/run_20260910_213451` (28단계 PASS). 통합 Dataset **1,783 × 134열**, COMPLETE 686.

**POC 1차 결과보고: [POC_1차_결과보고.md](POC_1차_결과보고.md).** 목적·데이터·파이프라인·대시보드 9개 화면·핵심 결과(회귀 불가·조기경보 약함·불량원인 소표본·규격 적합 분석 신규 인사이트)를 정리. "마무리"는 동결이 아니라 스냅샷 — 이후 데이터 갱신·화면 수정 계속 가능.

### 2026-09-11 — 대시보드 "규격 적합 분석" 화면 신설 + 품질예측 버그 수정 (상세는 LOG 26)

- 대시보드 "규격 대비 판정" → "규격 적합 요약 + 규격 부적합 상세(Pareto)" 로 교체(Phase 1).
- 죽어있던 "최적 조건 추천" 메뉴 → **"규격 적합 분석"** 화면으로 대체(Phase 2): 규격 경계 여유(안정/경계주의/이탈) · 지표 분포+규격선 · 그룹별(배합/shape/월) 부적합률 · 월별 적합률 추세.
- **핵심 발견**: 소지비중(중간 관문) 부적합 42.3%인데 최종 물성은 98~100% 적합. 배합별 편차 큼(2C 78.7% vs 평균 42.3%) — 회귀·조기경보보다 즉시 쓸 수 있는 개선 우선순위 신호.
- **품질 예측 화면 버그 수정**: `바인더유형`(2번째 범주형)이 예측 호출에서 안 채워져 `TypeError` 로 화면이 죽던 기존 회귀(2026-09-10 배합-바인더 유형 추가 이후 미재검증) 발견·수정.
- `dashboard/streamlit_app.py` 만 수정, 파이프라인·데이터 무변경. **워킹트리에 미커밋** — 커밋은 사용자 확인 후.

### 모델 개선 (B-1·B-2) + 조기 경보 (2026-09-10) — LOG 25
- **B-1**: 회귀 feature 를 물리적 인과 후보로 축소 (Model A 23→13, Model B 26→15). 제거: 총혼련시간·혼련물온도(응답), NG율·전체0행수(데이터상태), 소지부피(shape대리), 계절 중복 등. 배합 one-hot min_freq 10→15.
- **B-2**: 모델 선택 기준 CV → **확장창 시간 홀드아웃 R²** (60/73/87% 학습 → 각 다음 구간 테스트, 3폴드 평균). Ridge_strong·ElasticNet 추가. `generalizes` 플래그(확장창 R² > 0.05).
- **결과**: 확장창 홀드아웃 R² 소지비중 +0.06 / 부피비중 −0.03 / 기공률 +0.11 / 압축강도 −0.16. **회귀 4개 중 2개(부피비중·압축강도) 미래 예측 불가, 나머지도 폴드별 불안정.** 단일 20% 홀드아웃은 과대평가였음.
- **판단**: "공정 조건 → 정확한 품질 수치" 예측은 현 데이터로 불가. 회귀 모델·품질 예측 화면은 "탐색·방향성, 신뢰 낮음"으로 유지하되 **이 회귀식 기반 자동 최적화(Step 5)는 안 함**.
- **조기 경보 (`early_warning.py`)**: 최종 불량(①∪②, 32/716) 분류. 관문 규칙 baseline vs Logistic(balanced). 홀드아웃 recall@30% **0.55** (규칙 R1 단독 0.45) — ML 근소 우위, 확장창 [0.43,0.57,0.25] 불안정. **안전망 아님, 검사 우선순위 참고용.** 대시보드 "AI 권장 조건" → "조기 경보·관찰 목록" 패널.
- `run_pipeline.py` 27→28단계. 데이터 불변(구 run 과 byte 동일), 모델만 갱신.
- **다음**: 잔여 미연결 28개 조사 / 데이터 보강(원료 실추적·DOE) / POC 1차 마무리.

### B7 혼련 #1·#2 믹서 + 배합-바인더 유형 (2026-09-10) — LOG 24
- 믹서 원본 2개 추가 (`1_혼련_B7 1호/2호.xlsx`) → glob 자동 인식. **G1 연결 663→764, COMPLETE 590→686**. 잔여 미연결(G4 있는데 G1 없음) 124→28.
- `1_혼련_배합_바인더.xlsx`(29행) → `바인더유형` 컬럼(일액형 1,495 / 이액형 271 / 혼재 15 / 미상 2). `schemas/binder_type.json`, `build_lot_dataset` 직접 소비. 별칭 `96→9`(오타). `train_models` CATEGORICAL=[배합,바인더유형].
- 모델 n 448→531 / 443→523. CV R² 부피비중·기공률 개선. 홀드아웃 3/4 개선, **압축강도 −0.08→−0.27 악화**(원래 음수). 바인더유형 importance 소지비중 8위, 나머지 하위(배합 one-hot이 대부분 포함).
- `run_pipeline.py` node 힙 6→8GB. SOURCE_HASHES 15→18. `vocab_baseline.json` 갱신.
- **다음**: 대시보드 바인더유형 축 추가(커밋4 예정) / 잔여 미연결 28개 조사 / 최적 조건 추천(Step 5 — 현 데이터로 유의미한 처방 어렵다는 평가).

### 불량 원인 분석 + 품질 예측(대화형) 화면 (2026-09-10) — LOG 23
- 대시보드 7개 화면 동작. "최적 조건 추천"만 준비 중.
- 불량 원인 분석: 최종 불량 = G4 물성 3축. 규격 3계층. 소표본(31/14)이라 "원인" 확정 못 함 — 감사·모니터링·삼각검증 용도.
- 품질 예측: joblib 정방향 what-if. 노브 효과 < 모델 오차 → 탐색·검토용, 예측 신뢰 낮음.

### 혼련 추가 변수 (2026-09-09)
- G1 stats 블록에서 `바인더온도_평균`·`원료투입_소요시간_평균`·`액상투입_소요시간_평균` 3개를 로트 단위(유효행수 가중) 조인. 신규 소스·스키마 없음. **통합 Dataset 130 → 133열**.
- **미수집 3 → 2** ("Binder 온도" 제거 — G1 원본에 있음. 남음: 원료 투입온도·흑연/바인더/산화방지제 품질).
- 모델 NUMERIC_BASE +3. **결과가 강함**: 바인더온도 = 소지비중·부피비중·압축강도 2위 변수. **액상투입_소요 = 부피비중 1위**(0.136). 부피비중 홀드아웃 R² +0.06 → **+0.23**. CV R² 전반 상승.
- 문서화: `총혼련시간`·`혼련물온도` = **공정 응답(계절·바인더 점도에 좌우), 조절 노브 아님**. 조절 가능한 혼련 열변수 = `바인더온도`. `배토온도`(전부 0)·미분투입·세그먼트 혼련시간(고정)은 제외.
- 15항목 Dataset 검증(신규 "혼련 추가 변수 재현") 전부 PASS.

### D — 건조로 온도 + 제품 화학성분 + 품질 규격
- **건조로 온도** (`3b_건조_로온도.xlsx`): 건조로 1대·TI-01~06 6존·1시간 로그(26,988행, 갭 5구간 60h). 로트+shape 의 `[생산종료(없으면 G3최초채취), +24h]` 창에서 존별 평균 6개 + `건조로_피크_평균` + `건조로_전체_평균`. 연속(터널)식 → 시각 공유. **건조로 연결 1,783/1,783**. 모델은 **Model B 전용**(소지비중은 건조 전 측정). 불소성 제품 → 소성 공정 없음.
- **제품 화학성분** (G4 성분): `제품_MgO/TC/Al2O3/SiO2/CaO/Fe2O3_평균` (실측 6개). 커버리지 241/1,783. 계획 배합 대비 실제 투입 오차 점검용.
- **품질 규격** `analysis_pipeline/quality_specs.json` (12개): 소지비중 2.96~2.98·부피비중≥2.86·기공률 1~4·압축강도 300~650·열간곡강도 120~210·제품 MgO≥68.8·T.C≥16.2·Al2O3 3~9·SiO2≤1.2·입도 3점. 미확정 5개 pending. 규격 변경 시 이 파일만 수정(재실행 불필요).
- 대시보드: 사이드바 "품질 규격", "규격 대비 판정" 패널, "규격 전항목 적합 비율" KPI, Lot 조회 "규격 판정" 표.
- 신규: `schemas/dry_furnace.json`·`dry_furnace_feature_pipeline.py`·`verify_dry_furnace.py`·`export_dry_furnace.py`·`quality_specs.json`.
- **통합 Dataset 112 → 130열**. `run_pipeline.py` 24 → **27단계**. Dataset 검증 **14항목** 전부 PASS.

### C — CFMG 원료 품질 연계
- `0_원료_CFMG.xlsx` → 원료 Lot No + 등급 단위 1,127 로트 검사번호 평균 (화학 6·물리 3). 투입 이력 없음 → **혼련 시각 t 의 `[t−90일, t−30일)` 창** 에서 등급별 평균 → **Σ(BOM비율 × 등급평균)** (5-3:0.15·3-1:0.30·1-:0.30·M:0.03, 흑연 0.19 미정규화 → 합 0.78, 대표값은 '배합 기여분'이지 순도 아님). `t` = 혼련최초시작→생산시작→G3최초채취 fallback.
- 신규: `schemas/material_cfmg.json`, `material_cfmg_feature_pipeline.py`, `verify_material_cfmg.py`, `export_material_cfmg.py`. config sources `material_cfmg`.
- **통합 Dataset 99 → 112열** (원료 13개), 원료 연결 1,703/1,783 (96%). **미수집변수 3 → 4개** (흑연·바인더·산화방지제 품질 추가).
- `run_pipeline.py` 21 → **24단계**. Dataset 검증 12항목·material_cfmg 4항목·모델 8항목 PASS.
- 모델: `원료_MgO_가중`·`원료_SiO2_가중`·`원료_Fe2O3_가중` 추가. **원료 화학이 상위 변수** — 소지비중 CV R² 0.32→**0.40**(SiO2 2위), 부피비중 Fe2O3 1위. 홀드아웃은 혼재(ESTIMATED 시간창 근사 + n 감소). 소지비중 궤적: baseline CV 0.46/홀드 0.11 → E 0.33/0.25 → P 0.32/0.19 → C 0.40/0.12.

### P — 혼련물 입도(PSD) 연계
- `1b_혼련_입도.xlsx` → **생산 LotNo 로 로트에 직접 연결** (시간 근사 불필요). 5개 관리점(3.35mm+/2.80mm+/1.00mm+/0.300mm-/0.075mm-, 누적%) 평균·표준편차. 일반검사+TEST(검사유형 컬럼 구분), B6+B7 설비 포함. LotNo 없는 1,041행은 미연결 보존.
- 신규: `schemas/knead_psd.json`, `knead_psd_feature_pipeline.py`, `verify_knead_psd.py`, `export_knead_psd.py`. config sources `knead_psd`.
- **통합 Dataset 81 → 99열**, 혼련입도 연결 1,438/1,783 (81%). 연결상태는 4그룹 기준 유지, `혼련입도연결` 별도 플래그. **미수집변수 4 → 3개**(혼련물 입도 제거).
- `run_pipeline.py` 18 → **21단계**. 검증: Dataset 11항목·knead_psd 4항목·모델 8항목 전부 PASS.
- 모델: `혼련입도_1.00mm이상_평균`·`혼련입도_0.075mm이하_평균` 을 NUMERIC_BASE 에 추가. **미분율이 소지비중·기공률 예측 4위 변수**. 홀드아웃 R² 3/4 개선(부피비중 −0.24→+0.13, 압축강도 −0.21→−0.08). 단 입도 결측 로트 학습 제외로 n 600→465(22%↓) — 개선이 새 변수 효과인지 표본 변화인지 완전 분리 안 됨. 입도 커버리지 향상 시 명확해짐.

### 기간 확장 (E 시리즈, 2026-09-09)

### 기간 확장 (E 시리즈, 2026-09-09)
- 원본 7개 Excel 을 2023-08-01~2026-08-31 전체로 재조회·덮어쓰기, 날씨 CSV 5개(연속). `expansion_check.py` 로 사전 점검 → `run_pipeline.py` 18단계 전부 PASS.
- **통합 Dataset 686 → 1,783행** (COMPLETE 243 → **590**). 표준shape 117→134, 배합 31→52.
- **모델 재학습**: n 254→600 / 243→590. 홀드아웃 R² 개선 — 소지비중 0.11 → **+0.25**(양수), 부피비중 −0.70 → −0.24, 압축강도 −0.31 → −0.21, 기공률 −0.06 → −0.09. CV R² 는 소폭 하락(정직해짐). 부피비중·기공률·압축강도 홀드아웃은 여전히 ≤0 → Step 5 전면 최적화는 아직.
- 확장으로 드러난 버그 4건 수정: `group1_feature_pipeline.py`(null 시각), `verify_group1_pilot.py`(고정 수치→불변식), `verify_weather_link.py`(매칭율 100%→miss_hour==0), `run_pipeline.py`(node 힙 6GB + codex-runtime python).
- **run_pipeline.py 는 codex-runtime python 으로 실행해야 함** (sklearn 위치): `C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe run_pipeline.py ...`. bash 의 `python` 은 sklearn 없음 → model-train SKIP.
- 신규 파일명 규칙: `0_원료_CFMG.xlsx`, `1b_혼련_입도.xlsx`, `3b_건조_로온도.xlsx` (공정 순서 접미어, glob 회피). config glob: `N_<공정>_B*.xlsx`.

**대시보드 표시형 화면 5개** (Lot 조회·데이터 관리·통계 분석·모델 성능·시스템 관리). 남은 3개 메뉴(품질 예측 대화형·불량 원인 분석·최적 조건 추천)는 데이터 보강 후. 품질 Trend 차트에 지표 선택 + 정규화(0~1) 토글.

- 데이터 재실행: `<codex-runtime-python> run_pipeline.py --config analysis_pipeline/config.json --allow-source-change` (해시확인→G2→G1→기상→G3·G4→통합Dataset→예측모델→검증→Excel, **manifest 18단계 전부 PASS**, 확장 데이터 기준 약 20분)
- 원본 갱신 전 사전 점검: `python analysis_pipeline/expansion_check.py --config analysis_pipeline/config.json` (스키마 드리프트·행수 델타·신규 범주값·shape·날씨 커버리지). 수용 후 `--write-baseline --note "..."`
- 대시보드: `.\run_dashboard.ps1` → http://localhost:8502 (streamlit·altair·scikit-learn 설치됨. `dashboard/requirements.txt`)
- config + `schemas/{group1..4,weather}.json` 로 원본 위치·구조를 관리. 열 이동 자동 대응, 이름 변경 시 하드 실패(수정 위치 안내).
- 이관 회귀: 재실행 결과가 이관 전 검증본과 값 차이 0.
- 날씨: 포항 138 시간자료 → 혼련·성형 시점, 매칭율 100%, 독립 검증 PASS.
- **통합 Dataset**: `outputs/run_*/dataset/analysis_dataset.json` — **로트+표준shape 1,783행 × 81열** (기간 확장 후). 층 1(G1·G2·G3·G4·기상) 5조각을 조인. 연결상태·data_source·데이터품질점수. `config.period`/`product_filter` 적용. 10항목 독립 검증 PASS.
- **대시보드**: 포트 8502. `이미지_1` 전 섹션 + 변수 중요도·Lot별 품질 예측 패널이 모델 결과에 연결됨. 라우터 구조(`dashboard/streamlit_app.py` 의 `RENDERERS`), 표시형 메뉴 5개 동작. `data_access.py` 에 `run_paths()`·`read_source_hashes()`·`meta["numeric_cols"]` 추가, `NUMERIC_HINT` 에 "종합" 포함(공장온도/습도_종합 수치화 → 상관 Heatmap 에 포함됨). `manifest.json` 도 읽음(시스템 관리 화면).
  - 메뉴별 render 함수: `render_dashboard/lot_query/data_mgmt/stats/model_perf/system`. 나머지 3개는 `PLACEHOLDER` dict 안내문.
  - Lot 조회 상세 컬럼 그룹은 `LOT_GROUPS` (헤더 이름 그대로). 통계 분석은 기술통계만(요약·히스토그램·산점도·상관·그룹비교).
  - 미리보기 서버는 세션에 묶임 — 사용자가 계속 띄우려면 별도 터미널에서 `.\run_dashboard.ps1`.
- **예측 모델** (기간 확장 후): `outputs/run_*/models/model_results.json` + `artifacts/*.joblib`. CV R² 소지비중 0.33 / 기공률 0.35 / 압축강도 0.29 / 부피비중 0.22. 홀드아웃 R² 소지비중 **+0.25** / 기공률 −0.09 / 압축강도 −0.21 / 부피비중 −0.24. n=590~600. 8항목 검증(결정성 재현 포함) PASS.
- 회귀 기준선(이관 전): `outputs/group1_full_analysis_20260908/`, `outputs/full_lot_analysis_20260908/` 등.
- 새 실행 결과: `outputs/run_<타임스탬프>/` (`group1..4/`, `weather/`, `dataset/`, `models/`) + `manifest.json`, `outputs/current.txt`.

## 다음 작업 (2026-09-11 기준)

~~표시형 화면 5개~~ / ~~기간 확장~~ / ~~P·C·D 데이터 보강~~ / ~~분석형 화면 3개~~ / ~~모델 개선 B-1·B-2~~ / ~~조기 경보~~ / ~~규격 적합 분석 화면~~ / ~~POC 1차 마무리~~ **전부 완료.**

- **POC 1차 결과는 [POC_1차_결과보고.md](POC_1차_결과보고.md) 참조.** 핵심 결론: 회귀 예측(4개 중 2개 미래예측 불가) · 조기경보(안전망 아님) · 불량원인(소표본, 확정 불가) 는 현 데이터로 한계. **규격 적합 분석**(배합별 부적합률 편차 등)이 오히려 즉시 쓸 수 있는 신호.
- **다음 우선순위: 데이터 보강** — 원료 실추적 연결(현재 시간창 근사), DOE(조건 다양성 확보), 커버리지 낮은 지표(열간곡강도·제품화학) 보완. 이것 없이는 회귀·Step5 재평가가 무의미하다는 것이 이번 POC의 결론.
- 잔여 미연결 28개(G4 있는데 G1 없음) — 현장 확인 필요, 원인 미조사.
- 미확정 규격 5개: 입도 3.35mm+/0.075mm-, 건조로 존별 관리 범위, 제품 CaO/Fe2O3, 원료 CFMG 등급별 입고 판정.
- 대시보드 미커밋 변경분(`dashboard/streamlit_app.py`) — 커밋 여부 사용자 확인 대기.
- **Step 5(최적 조건 추천)는 보류 유지** — 데이터 보강 후 재평가. 회귀식 역산 자동 최적화는 하지 않음(확정).

각 단계 종료 시 보고·확인. 스키마·데이터 모델 확장(신규 공정·원료 데이터 추가 등)·전체 분석·공정 통합·상관분석·ML 로 넘어가기 전에는 착수 전 사용자 확인 (CLAUDE.md).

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
