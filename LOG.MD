# F-25FR 공정 데이터 분석 작업 로그

최종 갱신: 2026-09-09 (CFMG 원료 품질 연계 완료)

## 목표와 고정 원칙

7개 원본 Excel을 혼련(Group 1), 성형 모니터링(Group 2), 성형 검사(Group 3), 후공정 검사(Group 4)로 나누고, 각 그룹을 먼저 로트 특성으로 요약한 뒤 공정 간 관계와 검사 결과의 상관관계를 분석한다.

- 기준 제품명은 `M-25FR`이다.
- Green Density의 한국어 명칭은 `소지비중`을 사용한다.
- 로트 번호는 문자열로 처리하고 앞자리 0을 보존한다.
- 원본 행, 반복값, 빈칸과 0을 보존한다. 임의 보정·대체·삭제·중복 제거를 하지 않는다.
- 서로 다른 그룹의 반복 행을 직접 결합해 행이 곱으로 늘어나게 하지 않는다.
- Group 1에는 shape이 없고, shape은 Group 2·3·4의 자재코드에서 확인한다.
- 회사 데이터는 외부로 전송하거나 Git 커밋·푸시에 포함하지 않는다.

## 원본 파일과 그룹

| 그룹 | 공정 | 파일 |
|---|---|---|
| Group 1 | 혼련 | `1_혼련_B7 3호.xlsx`, `1_혼련_B7 4호.xlsx` |
| Group 2 | 성형 모니터링 | `2_성형_B7_모니터링.xlsx` |
| Group 3 | 성형 검사실적 | `3_성형_B7_검사실적.xlsx` |
| Group 4 | 후공정 검사 | `4_검사_B7 1호.xlsx`, `4_검사_B7 3호.xlsx`, `4_검사_B7 4호.xlsx` |

원본 무결성 기준은 [SOURCE_HASHES.sha256](SOURCE_HASHES.sha256)에 기록했다.

## 완료된 작업

### 1. 그룹 공통 로트 확인

- 4개 그룹에 모두 존재하는 로트: **242개**
- 같은 그룹의 여러 파일 중 한 파일에만 존재해도 해당 그룹에 존재하는 것으로 판정했다.
- 생성 파일: `4개그룹_공통로트_242개.xlsx`, `로트별_파일별_행수_242개.xlsx`

### 2. Group 2 구조·품질 진단

- Excel 마지막 행: 92,788
- 실제 데이터 행: 92,354
- 열: 27
- 고유 로트: 303
- 전체 공정 수치가 0인 행: 186
- 전체 0행은 보존하되 일반 수치 통계에서 제외한다.
- `NG구분`은 불량률이 아니라 기록 건수와 비율로 표시한다.

### 3. Group 2·3·4 shape 대응

- Group 2 원본 코드 68개, 표준 shape 66개
- Group 3·4 모두에서 근거가 확인된 Group 2 코드 63개
- Group 3에서만 근거가 확인된 Group 2 코드 5개
- 모호한 Group 2 코드 0개
- Group 2에 없는 Group 3 코드 51개, Group 4 코드 0개
- `/`, `-`, `_` 차이는 근거가 있을 때만 동일 shape으로 통합한다.

### 4. Group 2 재사용 코드와 시범 재현 검증

- `analysis_pipeline/lot_feature_pipeline.py`
- `analysis_pipeline/export_workbook.mjs`
- `analysis_pipeline/verify_raw_pilot.py`
- 첫 대표 로트 5개와 추가 로트 5개를 독립 재계산하여 행 수, shape, 전체 0행, 검사 연결, 채취시각 이전 행 수, 측정값·설정값 통계를 재현했다.
- 두 검증 모두 PASS였다.

### 5. Group 2 전체 303개 로트 분석

- 결과: `outputs/full_lot_analysis_20260908/Group2_전체303개_로트특성_Group3_4연결.xlsx`
- 특성 행: 303행, 59열
- 공통 242개 여부: Y 242개 / N 61개
- Group 3 연결: 302개 로트 / 2,882행
- Group 4 연결: 287개 로트 / 622행
- Group 3·4 모두 연결: 287개 로트
- 검사 데이터가 있는 연결 키 589개, 검사 데이터가 없는 대상 키 17개
- 검증: 요약 키 303, 연결 키 606, 측정값 통계 3,333, 설정값 통계 2,121, 수식 0 — PASS

### 6. Group 1 원본 구조 진단

- 값이 있는 원본 행: 3,826
- 단일 유효 로트 행: 3,735
- 쉼표로 구분된 복수 로트 행: 67
- `성형LOT미정`: 22행
- 공란 계열: 2행
- 단일 로트 기준 고유 로트: 275개
- Group 2 연결 253개, 미연결 22개
- 단일 로트 중 여러 설비에 존재하는 로트: 9개
- 유효 행의 시간 역전·시간 누락: 0개

### 7. Group 1 첫 시범 분석

선정 로트: `251208P0020`, `260106P0042`, `251126P0023`, `260316P0015`, `251126P0013`

- 결과: `outputs/group1_pilot_20260908/Group1_혼련_시범5개로트_특성검증.xlsx`
- 5개 로트, 로트·설비 특성 7행, 원본 상세 143행, 통계 147행
- 당시 스키마에 대한 독립 원본 검증 PASS

### 8. Group 1 전체 분석용 코드 확장

`analysis_pipeline/group1_feature_pipeline.py`와 `analysis_pipeline/export_group1_workbook.mjs`에 다음 기능을 구현했다.

- `--pilot-lots`와 `--all-lots` 실행 모드
- 로트 상태: 단일로트, 복수로트, 성형LOT미정, 공란, 기타형식
- 복수 로트 행을 각 로트 토큰과 연결하는 bridge
- 공정 통계는 연결된 각 로트에 반영
- 전용 수량·중량과 공유 미배분 수량·중량 분리
- 원본 상세에는 각 원본 행을 한 번만 저장
- 미연결 행 보존
- 출력 시트 `혼련_로트연결표`, `미연결_혼련기록` 추가

구문 검사, CLI 도움말, 로트 파싱 단위 확인은 통과했다.

### 9. Group 1 새 스키마 재현 검증 (2026-09-08)

- 원본 해시 7개 모두 [SOURCE_HASHES.sha256](SOURCE_HASHES.sha256)와 일치.
- `analysis_pipeline/verify_group1_pilot.py`를 새 스키마(38열 특성표, `혼련_로트연결표`, `미연결_혼련기록`, 전용/공유 분리)에 맞춰 재작성. 검증 대상 로트는 `--lots`로 지정. G2 시간열은 원본 성형 Excel의 작업일자를 독립적으로 다시 읽어 대조(파이프라인은 검증된 full_lot_analysis 요약을 사용).
- 기존 시범 5개 로트(`251208P0020`, `260106P0042`, `251126P0023`, `260316P0015`, `251126P0013`) 재실행: 11개 검증 항목 전부 PASS. 특성 7행, 상세 143행. 구 시범 출력과 대조 시 통계 147행 및 공통 열 값 차이 0(수량·총중량만 `전용`으로 분리, 공유 0).
  - 결과: `outputs/group1_pilot_reproduction_20260908/`
- 복수 로트 사례 5개(`250930P0036`+`250930P0037`, `250930P0043`+`251014P0035`, `260602P0020`) 검증: 11개 항목 전부 PASS.
  - `250930P0037`: 전용수량 0, 공유 11행, 공유수량 미배분 13,956.4 (= `250930P0036`의 공유 합계와 동일).
  - 공유 혼련 행의 공정 통계가 연결된 두 로트에 모두 반영됨.
  - bridge 68행 / 원본 51행(17행이 2개 로트에 연결), 상세 51행 중복 0.
  - 미연결 24행(성형LOT미정 22, 공란 2) 보존·특성 집계 제외 확인.
  - 결과: `outputs/group1_multilot_verification_20260908/`
- 발견된 파이프라인 결함은 [CODE_STATUS.md](CODE_STATUS.md) "알려진 결함" 6~8 참조. 검증을 막는 수준은 아니며 `--pilot-lots` 5개 정확 사용 시 정상.

### 10. Group 1 전체 분석 (`--all-lots`, 2026-09-08, 사용자 확인 후 실행)

- 대상: 연결 로트 276개(단일 275 + 복수 전용 토큰 `250930P0037`). 특성 285행(로트+설비), 38열.
- 원본 상세 3,802행(값있는행 3,826 − 미연결 24), 완전 중복 없음.
- `혼련_로트연결표` 3,869행 = 상세 3,802 + 복수 로트 67행의 2번째 연결 67.
- 복수 로트 12쌍 → 24개 로트·설비 그룹에 공유 혼련 행. 수량·총중량은 `공유 미배분`으로 분리, 공정조건 통계는 연결된 각 로트에 반영.
- 미연결 24행(성형LOT미정 22, 공란 2) 보존.
- G2 연결: 특성 285행 중 255행 연결 / 30행 미연결.
- 공정시간순서: G2 생산기간 중 혼련 포함 178, G2 종료 후 혼련 있음 71, G2 미연결 30, G1 선행 완료 6.
- 로트 내 혼련 설비 2개인 로트: 9개(특성 18행).
- 유효 행 시간 역전·공란: 0. Pallet No 반복 사용 행: 2,699(중복 제거 안 함, `확인필요`에 기록).
- 독립 재현 검증 11개 항목 전부 PASS (특성 285키, 통계 5,985키, 연결 285키, 상세 3,802행 중복 0, bridge 3,869키, 복수 로트 67건 공유·상세 1회).
- 결과물: `outputs/group1_full_analysis_20260908/` (`group1_full.json`, `Group1_혼련_전체분석_276개로트.xlsx`, 수식 오류 0).

### 11. Group 1 파이프라인 결함 6~8 수정 (2026-09-08, 사용자 요청)

- `--pilot-lots` selection 5개 하드코딩 제거 → 로트 수만큼 `시범 로트 N` 행 생성 (5개 미만 크래시, 5개 초과 누락 해결).
- selection 근거 라벨 일반화(기본 시범 5개에만 근거 문구, 그 외 `사용자 지정 시범 로트`).
- 미사용 `import math`, `aggregate()` 인자 `original_headers`, 상수 `PILOT_DEFAULT` 제거. `--pilot-lots` 중복 제거(순서 유지).
- 회귀: 시범 5개·전체 276개 재현 결과가 `selection` 시트를 제외하고 이전과 값 차이 0. 시범 3개/7개 실행 정상, 검증 PASS.
- 세 결과물(`group1_pilot_reproduction_20260908`, `group1_multilot_verification_20260908`, `group1_full_analysis_20260908`)을 수정 코드로 재생성·재검증(전부 PASS).

### 12. Streamlit 대시보드 + 날씨 연계 기획, 재사용 인프라 (Step 0) — 2026-09-08

목표 확대: `개발화면 첫화면 이미지_1.png` 를 Streamlit으로 구현. 온·습도는 기상청 포항(지점 138) 시간자료 CSV(사용자 직접 다운로드)를 G1 혼련·G2 성형 시점에 연결. 순서 P1(통합 Dataset)→P2(날씨)→P3(대시보드)→P4(모델). 세부 결정 6건은 [HANDOFF.md](HANDOFF.md).

원본 갱신 시 토큰 최소로 재실행하기 위한 **재사용 인프라(Step 0)** 를 먼저 구축:

- `run_pipeline.py` (+`.ps1`): 해시확인 → G2 집계·검증 → G1 집계·검증 → Excel → `outputs/run_<ts>/manifest.json` → `outputs/current.txt`.
- `analysis_pipeline/config.json`: 경로·기간·제품필터·지점.
- `analysis_pipeline/schemas/{group1..4,weather}.json`: 원본 기대 구조를 **이름**으로 명시. 열 이동은 자동 대응, 이름 변경 시 위치를 짚어 하드 실패.
- `analysis_pipeline/core/`: 공용 로더(`sources.py`)·해시·이력.
- `rebaseline_hashes.py`: 원본 정상 갱신 시 SOURCE_HASHES.sha256 재작성. 날씨 CSV 2개를 기준선에 추가(원본 Excel 7개 해시 불변).
- 기존 `group1_feature_pipeline.py`·`lot_feature_pipeline.py`·`verify_group1_pilot.py`·`verify_raw_pilot.py` 를 core 로 이관(열 위치 하드코딩 제거). 검증 재계산 로직은 독립 유지.
- **회귀 검증**: 이관 후 전체 재실행 결과가 `group1_full.json` 과 **값 차이 0**, `full_lot_analysis.json` 의 `lot_feature_pipeline` 출력 부분(첫 34열)과 **일치**. G2 독립검증 303키/606링크/3333측정/2121설정 PASS, G1 11개 항목 PASS.
- `finalize_full_analysis.py` 는 하드코딩 상수(92354/303/242/186) 때문에 오케스트레이터에서 제외 → Step 2에서 데이터 기반 재구현.
- 절차 문서: [analysis_pipeline/SCHEMA.md](analysis_pipeline/SCHEMA.md).

### 13. Step 1 — 날씨 연계 (2026-09-08)

기상청 ASOS 시간자료 CSV 2개(포항 지점 138, cp949, 사용자 직접 다운로드)를 혼련·성형 시점에 연결.

- `weather/load_weather.py`: 두 CSV → 병합 시간별 테이블. **2025-07-01 00:00 ~ 2026-09-01 00:00, 10,249행, 간격 이상 0, 기온·습도 결측 0** (두 파일이 겹침·공백 없이 이어짐). 강수량은 9,091행 blank(관측상 무강수).
- `weather/attach_weather.py`: 공정 시각을 정시로 내림 → 그 시각 관측값 매칭.
  - G1: 혼련시작시각 기준, 로트+혼련설비 단위(복수 로트 행은 각 토큰). **3,802 혼련행 → 매칭율 100%**, 집계 285행(= G1 특성표 행수).
  - G2: 성형 작업일자(샷) 기준, 로트+설비코드+표준shape 단위. **92,354 샷 → 매칭율 100%**, 집계 303행(= G2 특성표 행수).
  - 기온·습도는 평균·최소·최대·범위, 그 외는 평균. shape 은 G2 특성 JSON 의 mapping 사용.
- `weather/verify_weather_link.py`: 별도 cp949 csv.reader 로 기상 테이블 재구성 + G1/G2 원본 재읽기 + 로트 단위 집계 독립 재계산 → 대조. **7개 항목 전부 PASS** (기상 10,249행 재현, 표본 시각 CSV 일치, G1 285키·G2 303키 모든 값 일치, 매칭율 100%).
- `weather/export_weather.py`: 검토용 xlsx (openpyxl, node 불필요).
- `run_pipeline.py` 에 weather-load/attach/verify/export 단계 추가. 전체 실행 manifest 11단계 전부 PASS.
- 출처 태그: 기상청 지점값 = ESTIMATED. Step 2 에서 G3/G4 기록 온습도(MEASURED, 성형 시점 공장 환경)와 병기.
- 결과물: `outputs/run_<타임스탬프>/weather/`.

### 14. Step 2 — G3·G4 집계 + 통합 Dataset (2026-09-08)

- `group3_feature_pipeline.py`: 성형검사 7,596 유효행 → **685 로트+shape**. 소지비중(평균·표준편차·최소·중앙값·P95·최대), 성형시점 공장 온·습도(기록값, MEASURED — 다수 결측), 평가(합격 5,572 / 불합격 2,024, 건수·비율).
- `group4_feature_pipeline.py`: 후공정검사 622 유효행(3파일) → **287 로트+shape**. 부피비중·기공률·압축강도·열간곡강도, 소지비중Max·건조시간, 화학성분(690키, 보조), 평가(합격 570 / 불합격 52), 재검사 건수. **공장 온·습도는 전 행 결측** → 기상청 값 사용.
- `build_lot_dataset.py`: 층1 5조각 → **로트+표준shape 통합 Dataset 686행 × 81열** (universe = G2 303 + G3-only 383).
  - G1은 로트 단위 합산(다설비 9개는 원본행수 가중평균) 후 각 shape 행에 반영.
  - 온·습도: MEASURED(G3 기록) 165 / ESTIMATED(기상청) 303 / MISSING 218.
  - 연결상태: COMPLETE 243 / PARTIAL 81 / MINIMAL 362. 4그룹완비 243.
  - 소지비중 있는 행 685, 최종품질 있는 행 287, 공통(4그룹) 242.
  - 데이터품질점수 = Traceability·Completeness·Consistency·Timeliness 4축 평균.
  - `config.period`(생산시작 기준)·`config.product_filter`(shape·recipe·lots) 적용 — 필터 테스트 PASS(2026Q1 + shape 2종 → 4행).
- `verify_lot_dataset.py`: universe(686 재계산 일치), 소지비중 재현(G3), 부피비중·기공률·CCS 재현(G4), 혼련물온도 재현(G1 로트단위), 성형시점 기온 재현(기상+G2), 온습도 출처·종합값 규칙, **검사행 곱 방지(G3 7,596 / G4 622 원본행수 보존)**, 연결상태·품질점수 — **10항목 전부 PASS**.
- `run_pipeline.py` 에 group3/4·dataset-build/verify·dataset-export 단계 추가. 전체 manifest **16단계 전부 PASS**.
- `finalize_full_analysis.py` 의 하드코딩 검증은 통합 Dataset 검증으로 대체.
- 결과물: `outputs/run_<타임스탬프>/{group3,group4,dataset}/`.

### 15. Step 3 — Streamlit 대시보드 (2026-09-08)

- 사용자 확인 후 `streamlit` 설치 (`pip install streamlit` → altair·pyarrow 등 포함, PyPI, 회사 데이터 전송 없음). 분석 파이프라인은 여전히 pandas·numpy·openpyxl 만 사용.
- `dashboard/streamlit_app.py` + `dashboard/data_access.py`: `outputs/current.txt` → `analysis_dataset.json`(686행 × 81열) 만 읽음. 원본 재접근·외부 전송 없음.
- `개발화면 첫화면 이미지_1.png` 정적 분석 영역 구현:
  - 좌측 공통 필터: 기간(생산시각)·Shape·Recipe·Lot 상태(COMPLETE/PARTIAL/MINIMAL)·데이터 품질 점수·품질 목표(사이드바에서 조정, 기본값은 예시).
  - 상단 KPI: 분석 686 Lot·shape / COMPLETE 35.4% / 평균 품질 점수 65.8 / 모델 미구축.
  - 주요 품질 지표(부피비중 2.95·기공률 2.45·압축강도 409·소지비중 2.97) + 월별 스파크라인.
  - 품질 목표 대비(달성률, 목표선 100%, 적합/미달), 품질 Trend(14개월 라인), 변수 상관 Heatmap(12개 변수 Pearson), 최근 Lot 요약(15행), 데이터·검증 정보(연결상태·온습도 출처·검증 항목·집계 기준).
  - 변수 중요도·Lot별 예측·AI 권장조건 패널은 "모델 준비중"(Step 4·5) 표기. 미수집 가설변수는 별도 표에 "미수집" 표기.
- 포트 **8502** (8501은 다른 프로젝트 streamlit 사용 중). `run_dashboard.ps1` / `.claude/launch.json` (name: dashboard).
- 브라우저 렌더 확인: 전 섹션 정상, 필터·차트·테이블 동작. 파이프라인 검증 상태(✅ 전부 PASS)를 사이드바에 표시.
- 압축강도(CCS)는 원본 단위(kgf/cm² 계열 추정) — 규격·단위 확정 후 정리 필요. 품질 목표는 예시값(임의 고정 안 함).

### 16. Step 4 — 기초 예측 모델 (2026-09-08)

- 사용자 확인 후 `scikit-learn` 설치 (scipy 포함, PyPI, 회사 데이터 전송 없음). 분석 파이프라인은 여전히 pandas·numpy·openpyxl.
- `models/train_models.py`:
  - **Model A**: 혼련·성형·환경 조건 → 소지비중. n=254.
  - **Model B**: 위 + 소지비중 → 부피비중 / 기공률 / 압축강도 (각각 별도). n=243.
  - Ridge / RandomForest / GradientBoosting 비교. KFold(5, shuffle, random_state=42) — 각 행이 고유 로트+shape 이라 로트 단위 CV. 시간순 홀드아웃(최근 20%).
  - feature: 성형(고압측정·진공도·성형치수·충진깊이·성형시간) + 환경(공장온도·습도 종합, 기온·습도 범위) + 소지부피 + 혼련(혼련물온도·총혼련시간·Mixer전류) + NG비율 + 전체0행수 + 배합(one-hot, min_frequency=10). 표준shape(117종)는 소지부피로 대체.
- 결과 (CV R²): **소지비중 0.46 / 기공률 0.38 / 압축강도 0.29 / 부피비중 0.28**. best: 소지비중·부피비중 RandomForest, 기공률·압축강도 GradientBoosting.
- **홀드아웃(시간 일반화) R² 는 대부분 낮거나 음수** (부피비중 -0.70, 압축강도 -0.31). 소데이터 + 기간별 제품·배합 분포 변화. 기획서 리스크(데이터량 부족·과적합)와 일치. → 탐색적으로만 해석, 정확도 목표 고정 안 함.
- Feature importance 상위: 성형압력(고압측정)·Mixer모터전류·총혼련시간 — 혼련·성형 조건이 품질에 관여한다는 기획서 가설을 데이터가 지지.
- 예측 신뢰구간 = 예측 ± 1.96·CV RMSE (경험적, 정식 예측구간 아님). OOF 예측을 로트별로 저장.
- `artifacts/*.joblib` 저장 (Step 5 최적화·대화형 예측용).
- `verify_models.py`: target 누출 없음 · feature ⊆ 컬럼 · n_train 재계산 · 잔차=측정−예측 · 구간=예측±반폭 · 홀드아웃 시간순 · **결정성 재현**(재학습 시 CV R² 동일) — **8항목 PASS**.
- `run_pipeline.py` 에 model-train/verify 단계 추가 (sklearn 없으면 SKIP). manifest **18단계 전부 PASS**. 모델 학습 약 3~5분.
- 대시보드: "변수 중요도"(target 선택 → permutation importance 막대), "Lot별 품질 예측"(target 선택 → CV R²·MAE·홀드아웃 R², 측정 vs 예측 산점도, 로트별 표) 패널 연결. KPI "모델 버전" = 2026-09-08. "AI 권장 조건"은 모델 신뢰도 낮음을 안내하며 Step 5 대기.

### 17. 대시보드 표시형 화면 5개 + 데이터 확장 논의 (2026-09-09)

**8개 사이드바 메뉴 중, 기존 검증 데이터만 표시하는 5개 화면을 구현** (사용자 확인 "1번 진행해"). 원본 재접근·파이프라인 재실행·데이터 변경·Git 커밋 없음. `dashboard/streamlit_app.py`(라우터 구조로 재구성) + `dashboard/data_access.py` 두 파일만 수정.

- **Lot 조회**: 로트번호(문자열, 앞자리 0 보존) 부분일치 검색 → 선택 Lot·shape 의 G1(혼련)·G2(성형)·G3(성형검사)·G4(후공정)·공장환경·품질점수 4축을 접이식 섹션(`LOT_GROUPS`)으로 표시. 해당 Lot 이 모델 학습셋(COMPLETE)에 있으면 예측값·오차·경험적 구간도.
- **데이터 관리**: 686행×81열 개요, 그룹 연결 커버리지(G1~G4 Y비율), 연결상태 분포(COMPLETE 243/PARTIAL 81/MINIMAL 362), 온습도 출처 분포(MEASURED 165/ESTIMATED 303/MISSING 218), 컬럼별 결측 현황, 통합 Dataset 검증 10항목, 집계 기준, 미수집 가설변수 4개.
- **통계 분석**: 요약통계(describe), 단일변수 히스토그램, 두 변수 산점도(+색 구분), 상관 Heatmap(변수 선택), 그룹별 비교(배합/shape/상태/월). **기술통계만** — 새 통계검정·가설분석 없음(사용자 사전 합의).
- **모델 성능**: target 4개 탭별 CV/홀드아웃 R²·MAE·RMSE, 3개 모델 비교표, permutation 중요도 전체, 측정 vs 예측 산점도, 잔차 분포 히스토그램, 모델 검증 8항목, 노트. 홀드아웃 R² 음수 경고 문구.
- **시스템 관리**: 실행 정보(run_at·python·platform), 원본 해시 상태(manifest hash_report + `SOURCE_HASHES.sha256` 파싱, 9개 일치), 파이프라인 18단계 상태, `config.json` 내용, 산출물 경로.
- 남은 3개(품질 예측 대화형·불량 원인 분석·최적 조건 추천)는 "준비 중" 안내 + 사유.

**품질 Trend 차트 개선**: 4개 지표 다중선택 + 정규화(0~1) 토글 추가. 압축강도(~400)와 나머지(~2~5)의 스케일 차이로 나머지가 납작하게 깔리던 문제 해결. 실제 데이터 8개 케이스 검증 통과.

**테스트 중 수정**: (a) `공장온도_종합`·`공장습도_종합` 이 `NUMERIC_HINT` 에 "종합" 이 없어 수치 인식 안 됨 → 힌트 추가. 기존 대시보드 상관 Heatmap 도 이제 두 변수를 포함. (b) `model_results.json` 의 `cv` 가 문자열인데 dict 접근 → 방어 처리. (c) 통계 화면 상관변수 기본값을 옵션 목록으로 가드.

**`data_access.py` 추가**: `run_paths()`(산출물 경로), `read_source_hashes()`(해시 파일 파싱, 원본 미접근), `meta["numeric_cols"]`·`meta["datetime_cols"]`.

**데이터 확장 방침 논의** (구현 안 함, HANDOFF "다음 작업" 참조):
- 원본 갱신(기간 확장 등)은 **Excel 전체 재조회 → 같은 파일명 덮어쓰기**, 날씨만 증분 append.
- **건조 공정**(G3↔G4): 건조로 = 고정설비·6포인트·1시간 간격 온도 로그 → 로트번호 없는 시간축 로그(날씨와 동일 구조). 로트 건조구간으로 매칭. 6번째 Layer-1 테이블. 확인 대기 항목 있음.
- **원료 품질**(G1 앞): 원료 로트 단위 차원 테이블 + 투입 이력 다리 필요. 확인 대기 항목 있음.
- 두 공정 추가 시 미수집 가설변수 4개 중 2~3개 해소.

### 18. 기간 확장 2023-08~2026-08 (E0~E6, 2026-09-09)

`git` 커밋·푸시 허용으로 CLAUDE.md 개정(비공개 저장소 origin/main 직접 커밋 가능, node_modules·대용량 덤프 제외). 전체 프로젝트를 GitHub `Charlie8202/futurem_project`(private) 에 최초 푸시.

- **E0**: 보조 파일 glob 충돌 정리. `1_혼련_입도.xlsx`→`1b_혼련_입도.xlsx`, `4_건조_B7 로온도.xlsx`→`3b_건조_로온도.xlsx`. config sources `N_*.xlsx`→`N_<공정>_B*.xlsx`.
- **E1**(사용자): 원본 7개 Excel 2023-08-01~2026-08-31 전체 재조회·덮어쓰기 (`4_검사_B7 3호.xlsx` 는 데이터 적어 불변). 날씨 CSV 5개 연속(2023-08~2026-09, 27,049시간 갭 0).
- **E2**: `rebaseline_hashes.py` → SOURCE_HASHES 12개(변경 6·신규 3·불변 3).
- **E3 + 사전점검 도구**: `expansion_check.py` + `vocab_baseline.json` 신규. 스키마 드리프트 0, 신규 G2 자재코드 14·shape 14(전부 정확 매핑), 배합 어휘 시기별 상이(옛 데이터에 `2/2A/3/8/9/10/11` 사용).
- **E4**: `run_pipeline.py` 18단계 전부 PASS. **버그 4건 수정** (확장된 옛 데이터의 불완전 레코드 vs 검증기의 완비 전제):
  1. `group1_feature_pipeline.py:173` — 혼련시각 공란 7행 → `and`-in-`sum` None 반환 → 명시적 조건.
  2. `verify_group1_pilot.py:519` — 고정 수치(3826/3735/67/275) → 데이터 무관 구조 불변식.
  3. `verify_weather_link.py` — G1 매칭율 100% 요구 → `miss_hour==0`(커버리지 밖 0). 시각공란은 원본 속성.
  4. `run_pipeline.py` — node mjs 워크북 OOM(4GB) → `--max-old-space-size=6144`. + **codex-runtime python 으로 실행해야 sklearn 인식**(bash `python` 은 sklearn 없어 model-train SKIP).
- **결과**: 통합 Dataset **686 → 1,783행**, COMPLETE **243 → 590**, 표준shape 117→134, 배합 31→52, 온습도 MEASURED 165→832. 10항목 검증 PASS.
- **모델 재학습**: n 254→600 / 243→590. CV R² 소지비중 0.46→0.33·부피비중 0.28→0.22·기공률 0.38→0.35·압축강도 0.29→0.29 (소폭 하락 = 3년치로 정직해짐). **홀드아웃 R² 개선**: 소지비중 0.11→**+0.25**, 부피비중 −0.70→−0.24, 압축강도 −0.31→−0.21, 기공률 −0.06→−0.09. 8항목 검증 PASS.
- 현재 run: `outputs/run_20260909_175520`. 원본 7개 수정시각은 파이프라인 실행 전 그대로(읽기 전용 유지).

### 19. 혼련물 입도(PSD) 연계 — P (2026-09-09)

`1b_혼련_입도.xlsx` (혼련 관리절목 검사실적). 결정(객관식): TEST 포함+검사유형 구분 / 5관리점 그대로 / B6 포함(로트번호 같으면 B6혼련→B7성형 연결) / 평가 컬럼 추가 / 생산LotNo 없는 행은 미연결 보존(추측 연결 안 함).

- 신규: `schemas/knead_psd.json`(2행 헤더), `knead_psd_feature_pipeline.py`, `verify_knead_psd.py`, `export_knead_psd.py`(openpyxl). config sources `knead_psd`, SOURCE_HASHES 13개.
- 집계: 재질코드=MM-25FR 필터(SPC 요약 9행 제거) → 생산LotNo 단위 1,440 로트. 연결행 3,463 / 미연결 1,041(보존). 5관리점(3.35mm+·2.80mm+·1.00mm+·0.300mm-·0.075mm-, 누적%) 유효행수·평균·표준편차. 검사유형(일반검사 2,346 / TEST 2,152 → 일반/TEST/혼재), 평가(합격 3,584 / 불합격 920), 대표배합·혼재, 설비라인(B6 2,604 / B7 1,900).
- **B6 확인**: B6전용 입도로트 828 중 826이 현 Dataset 로트와 일치, 그중 814는 G1연결=N → B6혼련→B7성형이 정상 경로. 로트번호로 연결.
- **통합 Dataset 81 → 99열** (혼련입도 18개). 로트 단위 조인 → 각 표준shape 행 복제(G1 패턴). `혼련입도연결` 1,438/1,783(81%). 연결상태는 4그룹 기준 유지. **미수집변수 4 → 3**(혼련물 입도 제거).
- `run_pipeline.py` 18 → **21단계** (knead-psd 집계·검증·export). **전부 PASS.** Dataset 검증 11항목(신규 "혼련물 입도 재현 (로트 단위)"), knead_psd 4항목, 모델 8항목.
- 모델: NUMERIC_BASE 에 `혼련입도_1.00mm이상_평균`·`혼련입도_0.075mm이하_평균` 추가. **미분율(0.075mm-)이 소지비중·기공률 예측 4위 변수**(importance 0.12 / 0.085). 홀드아웃 R² 3/4 개선: 부피비중 −0.24→**+0.13**, 압축강도 −0.21→−0.08, 기공률 −0.09→−0.01, 소지비중 0.25→0.19. **단 입도 결측 로트가 학습에서 제외돼 n 600→465(22%↓)** — 개선이 새 변수 효과인지 표본 변화인지 완전히 분리되지 않음. 입도 커버리지 향상 시 명확해짐.
- 현재 run: `outputs/run_20260909_191306`. 원본 읽기 전용 유지.

### 20. CFMG 원료 품질 연계 — C (2026-09-09)

`0_원료_CFMG.xlsx` (원부재료 입고검사 실적, 전융마그네시아 4등급). 결정(확인됨): 시간창 `[t−90일, t−30일)`(직전 1개월 제외) / BOM 가중 미정규화(흑연 0.19 결측 → 합 0.78, 대표값 = 배합 기여분) / 대표값 1세트 / PSD 제외 / 화학+물리만.

- 신규: `schemas/material_cfmg.json`(2행 헤더), `material_cfmg_feature_pipeline.py`, `verify_material_cfmg.py`, `export_material_cfmg.py`(openpyxl). config sources `material_cfmg`, SOURCE_HASHES 14개.
- 집계: 원료 Lot No + 자재코드(등급) 단위 1,127 로트, 검사번호 서브샘플 평균. 화학 MgO(94%)·SiO2·CaO·Fe2O3·Al2O3·IgLoss, 물리 부피비중(52%)·기공율·흡수율. 등급 매핑 TCFMG_5-3→5-3 등. 4등급 전부 2023-08~2026-08 연속.
- `build_lot_dataset.py`: 혼련 시각 t(혼련최초시작→생산시작→G3최초채취) 의 `[t−90일, t−30일)` 창에서 등급별 평균 → Σ(BOM비율×등급평균). 미정규화(결측·흑련 등급 몫 빠짐). **99 → 112열** (원료 13개: 연결·창내등급수·창내로트수·공급사수 + 화학6·물리3 가중). 원료 연결 **1,703/1,783 (96%)**, 미연결 80은 2023 초기(원료 파일 시작 이전). **미수집변수 3 → 4**(흑연·바인더·산화방지제 품질 추가).
- `run_pipeline.py` 21 → **24단계** (material-cfmg 집계·검증·export). 전부 PASS. Dataset 검증 12항목(신규 "원료(CFMG) 대표값 재현 (시간창 표본)"), material_cfmg 4항목, 모델 8항목.
- 모델: NUMERIC_BASE 에 `원료_MgO_가중`·`원료_SiO2_가중`·`원료_Fe2O3_가중` 추가. **원료 화학이 상위 변수** — 소지비중 `원료_SiO2_가중` 2위(0.17)·CV R² 0.32→**0.40**, 부피비중 `원료_Fe2O3_가중` **1위**(0.175), 압축강도 Fe2O3 4위. **홀드아웃은 혼재**: 소지비중 0.19→0.12, 부피비중 +0.13→+0.04, 기공률 −0.01→+0.05, 압축강도 −0.08→−0.06. 시간창 근사(ESTIMATED) 노이즈 + n 465→448.
- 소지비중 궤적: baseline CV 0.46/홀드 0.11 → E 0.33/0.25 → P 0.32/0.19 → C 0.40/0.12.
- 현재 run: `outputs/run_20260909_195122`. 원본 읽기 전용 유지.

## 현재 중단점

Step 0~4 + 대시보드 표시형 화면 5개 + 기간 확장 + 혼련물 입도(P) + CFMG 원료 품질(C) 완료. `run_pipeline.py` **24단계 PASS** (codex-runtime python 실행 필수).

다음: **D. 건조 공정** (`3b_건조_로온도.xlsx` — 건조로 1대·TI-01~06·1시간 간격·26,988행 연속, 로트번호 없음 → 날씨 구조. 확인 대기: 로트별 투입/배출 시각·batch/연속로·TI=공간위치·G4 건조시간 관계) → **분석형 화면 3개** → **Step 5**. Step 5 는 홀드아웃 R² 아직 압축강도 ≤0 → "과거 우수 로트 조건 범위(경험적)" 제한 버전 먼저. 스키마 확장은 착수 전 사용자 확인.

상세 인수인계 절차는 [HANDOFF.md](HANDOFF.md), 파일별 상태는 [CODE_STATUS.md](CODE_STATUS.md), 실행 환경은 [ENVIRONMENT.md](ENVIRONMENT.md)를 따른다.
