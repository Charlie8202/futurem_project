# 재사용 파이프라인 구조

원본(Excel/CSV)이 갱신될 때 최소 노력으로 다시 돌리기 위한 구조.

## 한 줄 실행

```powershell
python run_pipeline.py --config analysis_pipeline/config.json
```

동작: 원본 해시 확인 → G2·G1 집계·검증 → 기상 연계·검증 → G3·G4 집계 → **통합 Dataset 생성·검증** → Excel 생성 → `outputs/run_<타임스탬프>/` 에 결과와 `manifest.json` 기록 → `outputs/current.txt` 갱신.

## 파일 갱신 시나리오

| 변경 | 방법 | Claude |
|---|---|---|
| 행만 추가 (기간 연장, 로트 추가) | 파일 덮어쓰기 → `rebaseline_hashes.py` → `run_pipeline.py` | 0 |
| 조회기간·제품 범위 변경 | `config.json` 수정 → 재실행 | 0 |
| 새 날씨 CSV 추가 | 폴더에 넣기 → `rebaseline_hashes.py` → 재실행 | 0 |
| 열 순서 변경 | 자동 재매핑(이름 기준) + 경고 → 재실행 | 0 |
| 열 이름·구조 변경 | 파이프라인이 중단하며 위치를 알려줌 → `schemas/<name>.json` 한 줄 수정 | 최소 |

## 구성 요소

```
analysis_pipeline/
  config.json            # 경로·기간·제품필터·지점. 값만 바꾼다.
  schemas/
    group1.json          # 혼련 원본 기대 구조 (역할 → 헤더 이름)
    group2.json           # 성형 모니터링
    group3.json           # 성형 검사실적
    group4.json           # 후공정 검사
    weather.json          # 기상청 시간자료 CSV (cp949)
  core/
    config.py            # config.json 로드
    sources.py           # 스키마 계약 로더 (combine_headers, Table, load_source)
    hashing.py           # 해시 확인 / 재기준선
    manifest.py          # 실행 이력
  rebaseline_hashes.py   # 원본 갱신 확정 시 SOURCE_HASHES.sha256 재작성
  group1_feature_pipeline.py   # 혼련 특성 집계 (core 사용)
  lot_feature_pipeline.py      # 성형+G3/G4 특성·shape 대응 집계 (core 사용)
  verify_group1_pilot.py       # 혼련 독립 재현 검증 (core 사용, 재계산 로직은 독립)
  verify_raw_pilot.py          # 성형 독립 재현 검증 (core 사용, 재계산 로직은 독립)
  weather/
    load_weather.py            # 기상 CSV(cp949) 병합 → 시간별 테이블
    attach_weather.py          # 혼련시작·성형 작업일자를 정시 매칭 → 로트 단위 집계
    verify_weather_link.py     # CSV·Excel 독립 재계산 검증
    export_weather.py          # 검토용 xlsx (openpyxl)
  group3_feature_pipeline.py   # 성형검사 → 로트+shape (소지비중·성형시점 온습도·평가)
  group4_feature_pipeline.py   # 후공정검사 → 로트+shape (부피비중·기공률·CCS·화학성분·평가)
  build_lot_dataset.py         # 층1 5조각 → 로트+표준shape 통합 Dataset (층2)
  verify_lot_dataset.py        # 통합 Dataset 원본 독립 재현 검증
  export_dataset.py            # 통합 Dataset 검토용 xlsx
  product_inspection_pipeline.py  # 제품검사 시료 단위 · 규격 이력 · 공장(성형설비 → 로트 → 성형검사 의뢰 → 원 의뢰)
  spc_alarm_pipeline.py        # 3σ 조기경보(R1 · 경보선 d 규칙 · 기준선 365일/20점) → run/alarm/spc_alarm.json
  verify_spc_alarm.py          # 3σ 조기경보 독립 재현 검증
  models/
    train_models.py            # 소지비중·부피비중·기공률·압축강도 회귀 (Ridge/RF/GB 비교, 5-fold CV + 시간순 홀드아웃)
    verify_models.py           # 결정성 재현 + 구조 무결성 검증
run_pipeline.py          # 오케스트레이터 (프로젝트 루트)
```

## 스키마 계약 (`schemas/<name>.json`)

- `header_rows`: 헤더가 있는 행 번호들 (1-based). 여러 행이면 결합.
- `data_start_row`: 데이터 시작 행.
- `roles`: `{역할이름: {header, expected_index?, required?}}`
  - 로더가 실제 헤더에서 `header` 를 **이름으로** 찾는다.
  - 위치가 `expected_index` 와 다르면 자동 반영 + 경고.
  - 못 찾고 `required` 이면 중단, 실제 헤더 목록과 수정 위치 출력.
- `assert_headers`: 역할은 아니지만 존재해야 하는 헤더 목록 (통계 열 등).
- `stat_columns` (group1): 로트·설비별 통계를 낼 헤더 순서.
- `measure_columns` / `setting_columns` (group2): 측정·설정 통계 대상.

헤더 비교는 공백·줄바꿈을 단일 공백으로 정규화한 뒤 수행하므로, 서식 차이에는 견딘다.

## 검증

각 집계 뒤 독립 재현 검증 스크립트가 원본에서 다시 계산해 결과와 대조한다.
`run_pipeline.py` 는 검증 실패 시 exit code 로 중단하며 `manifest.json` 에 단계별 결과를 남긴다.

## 회귀 기준선

이관 시점(2026-09-08)의 검증된 산출물:
- `outputs/group1_full_analysis_20260908/group1_full.json`
- `outputs/full_lot_analysis_20260908/full_lot_analysis.json` (첫 34열까지가 `lot_feature_pipeline.py` 출력)

재실행 결과가 이와 값이 일치하면 이관이 정상이다. (검증 완료)

## 날씨 연계 (Step 1, 완료)

- 원본: 기상청 ASOS 시간자료 CSV(cp949). 사용자가 직접 다운로드. 지점 138 = 포항.
- 커버리지: 2025-07-01 00:00 ~ 2026-09-01 00:00, 시간 단위, 간격 이상 0, 기온·습도 결측 0.
- G1: 혼련시작시각을 정시로 내림 → 그 시각 관측값. 로트+혼련설비 단위(복수 로트 행은 각 토큰). 285행. 매칭율 100%.
- G2: 성형 작업일자(샷 단위)를 정시로 내림. 로트+설비코드+표준shape 단위. 303행. 매칭율 100%.
- 집계: 기온·습도는 평균·최소·최대·범위, 그 외(강수·풍속·증기압·이슬점)는 평균. 강수 blank = 관측상 무강수(None 유지).
- 출처 태그: 기상청 지점값 = ESTIMATED. Step 2에서 G3/G4 기록 온습도(MEASURED)와 병기.
- 산출: `outputs/run_*/weather/weather_hourly.json`, `weather_linked.json`, `Weather_연계.xlsx`.

## 통합 Dataset (Step 2, 완료)

- 층 1: G1(로트+혼련설비), G2(로트+설비+shape), G3·G4(로트+shape), 기상 — 각각 별도 JSON, 각자 원본에서 검증.
- 층 2: `build_lot_dataset.py` 가 층 1을 **로트+표준shape 1행**(universe = G2·G3·G4 키 합집합, 686행 × 81열)으로 조인.
  - G1은 로트 단위로 합쳐(다설비는 원본행수 가중) 각 shape 행에 반영.
  - 공장 온·습도: G3 기록값(MEASURED) 우선 → 없으면 기상청 성형시점(ESTIMATED) → 없으면 MISSING.
  - `연결상태`: COMPLETE(4그룹)/PARTIAL(2~3)/MINIMAL(1). `데이터품질점수`: Traceability·Completeness·Consistency·Timeliness 4축 평균.
  - `config.period`(생산시작 기준) / `config.product_filter`(shape·recipe·lots) 적용.
- `verify_lot_dataset.py`: universe·소지비중·최종품질·혼련물온도·성형기상·출처규칙·검사행 곱 방지 등 10항목 원본 독립 재현. **전부 PASS.**
- `finalize_full_analysis.py` 의 하드코딩 검증(92354/303/242/186)은 대체됨 — 통합 Dataset 검증이 데이터 기반.
- 결과물: `outputs/run_*/dataset/analysis_dataset.json`, `통합_Dataset.xlsx`.

## Streamlit 대시보드 (Step 3, 완료)

- `dashboard/streamlit_app.py` — `analysis_dataset.json` + `model_results.json` 만 읽음. 원본 재접근·외부 전송 없음.
- `이미지_1` 화면: 공통 필터, KPI, 주요 품질 지표+스파크라인, 품질 목표 대비, 품질 Trend, 상관 Heatmap, **변수 중요도**, 최근 Lot 요약, **Lot별 품질 예측**, AI 권장 조건(Step 5 안내), 데이터·검증 정보.
- 실행: `.\run_dashboard.ps1` (포트 8502). 설치: `pip install -r dashboard/requirements.txt` (streamlit·altair·scikit-learn).

## 예측 모델 (Step 4, 완료)

- `models/train_models.py`: Model A(소지비중), Model B(부피비중·기공률·압축강도). Ridge/RandomForest/GradientBoosting 비교, KFold(5) CV + 시간순 홀드아웃(최근 20%). `random_state=42` 고정.
- 결과: `outputs/run_*/models/model_results.json` (모델 비교, best, feature importance, OOF 예측+경험적 구간) + `artifacts/*.joblib`.
- 현재 CV R²: 소지비중 0.46 / 기공률 0.38 / 압축강도 0.29 / 부피비중 0.28. 홀드아웃(시간 일반화) R²는 대부분 낮거나 음수 → 소데이터 + 분포 변화. 탐색적으로 해석.
- Feature importance 상위: 성형압력(고압측정)·Mixer모터전류·총혼련시간 — 혼련·성형 조건이 품질에 관여(기획서 가설 지지).
- `verify_models.py`: target 누출 없음 · feature ⊆ 컬럼 · 잔차/구간 재계산 · 홀드아웃 시간순 · **결정성 재현** — 8항목 PASS.

## 아직 아닌 것 (다음 단계)

- Step 5: 제조조건 최적화 (Control 변수 권장 범위). 모델 신뢰도가 낮아 데이터·변수 보강 후 진행 권장.
