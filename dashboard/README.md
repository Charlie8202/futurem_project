# POC 대시보드

`개발화면 첫화면 이미지_1.png` 레이아웃의 Streamlit 대시보드. 통합 Dataset(`analysis_dataset.json`) + 예측 모델 결과(`model_results.json`) + 실행 매니페스트(`manifest.json`) 만 읽는다. 원본 재접근·외부 전송 없음.

## 실행

```powershell
# 최초 1회 (네트워크 필요)
C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe -m pip install -r dashboard\requirements.txt

# 실행
.\run_dashboard.ps1          # http://localhost:8502
```

파이프라인(`run_pipeline.py`)을 먼저 한 번 실행해 `outputs/current.txt` 가 통합 Dataset을 가리켜야 한다.

## 로그인 (2026-11-25)

사람은 http://192.168.214.57:8502 로 들어와 「EP 로그인」(회사 SSO)으로 확인받는다. 관리자가 승인한 사번만 열람한다. 이 PC 의 localhost 는 로그인 없이 열람.
`run_dashboard.ps1` 이 대시보드(8502)와 SSO 중계 서버(8503, `sso_relay.py`)를 함께 띄운다 — 8503 이 꺼져 있으면 로그인이 안 된다.
관리자(시작 220446)는 「관리자」 메뉴에서 승인 · 차단 · 관리자 지정과 사람별 접속 기록을 본다. 사용자 · 세션 · 접속 기록은 `logs/`(커밋 제외).

## 구성

| 파일 | 역할 |
|---|---|
| `streamlit_app.py` | 화면 라우터 + 메뉴별 render 함수 |
| `data_access.py` | `outputs/current.txt` → `dataset/`·`models/`·`manifest.json` 로드, 타입 정리, 해시 파싱 |
| `requirements.txt` | streamlit·altair·scikit-learn (분석 파이프라인과 분리) |

## 메뉴

| 메뉴 | 상태 | 내용 |
|---|---|---|
| 대시보드 | 구현 | KPI · 주요 품질 지표 + 스파크라인 · 목표 대비 현황 · Trend · 상관 Heatmap · 변수 중요도 · 최근 Lot · Lot별 예측 |
| Lot 조회 | 구현 | 로트번호 검색 → G1~G4·환경·품질점수 상세, 해당 Lot 모델 예측 |
| 제품검사 조회 | 구현 (2026-12-01) | 제품검사 시료 1건 = 1행(로트 미연결 포함). 탭 「시료 조회」(검색 · 이탈/미연결/불합격 필터 · 항목별 요약 · 표 · CSV · 규격 이력 · 「고객제출」 열) · 「시료 통계」(연결 여부 · 채취 부위 · 검사유형 · 공장별 n · 평균 · 표준편차 · 이탈률 — 로트 통계와 다름). 「공장 미상 시료 포함」 체크(기본 꺼짐) |
| 데이터 관리 | 구현 | 그룹 커버리지 · 연결상태/온습도 출처 분포 · 컬럼별 결측 · 검증 결과 · 집계 기준 · 미수집 변수 |
| 통계 분석 | 구현 | 요약통계 · 분포 히스토그램 · 산점도 · 상관 Heatmap(변수 선택) · 그룹별 비교 (기술통계만) |
| 모델 성능 | 구현 | target 탭별 CV/홀드아웃 지표 · 모델 비교 · 변수 중요도 · 측정 vs 예측 · 잔차 분포 · 모델 검증 |
| 시스템 관리 | 구현 | 실행 정보 · 원본 해시 상태 · 파이프라인 18단계 · config · 산출물 경로 |
| 품질 예측(대화형) | 준비 중 | 모델 입력 변수(건조·원료) 보강 후 |
| 불량 원인 분석 | 준비 중 | 건조·원료 변수 확정 후 |
| 최적 조건 추천 | 준비 중 | **Step 5** — 홀드아웃 R² 실무 수준 도달 후 |

좌측 공통 필터(기간·Shape·Recipe·Lot 상태·품질 점수·품질 목표)는 모든 화면에 적용된다.

## 예측 모델 패널 (Step 4, 연결됨)

- **변수 중요도**: target(소지비중/부피비중/기공률/압축강도) 선택 → permutation importance 막대 + best 모델·n·CV R².
- **Lot별 품질 예측**: target 선택 → CV R²·MAE·홀드아웃 R², 측정 vs 예측 산점도, 로트별 표(측정·예측·오차·경험적 구간).
- 데이터: `outputs/run_*/models/model_results.json`. `run_pipeline.py` 가 생성.

## 미구현

- AI 권장 조건 → **Step 5** (최적화). 현재 모델 신뢰도(CV R² 0.3~0.5)를 고려해 데이터·변수 보강 후 진행 예정.
- 미수집 가설변수(혼련물 입도·원료/Binder 온도·건조온도)는 "미수집" 표기만.

## 주의

- 압축강도(CCS) 값은 원본 단위(kgf/cm² 계열로 추정). 규격 확정 후 목표·단위 정리.
- 품질 목표는 예시값이며 사이드바에서 조정. 기획서 원칙상 임의 목표를 고정하지 않음.
