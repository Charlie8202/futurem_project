# 실행 환경

기록일: 2026-09-08, 시간대 `Asia/Seoul`

## 시스템

- OS: Windows 11 (`10.0.26200`, 64-bit)
- 작업 폴더: `C:\Users\user\futurem_project`
- PowerShell 사용

## 런타임

| 항목 | 버전 | 실행 경로 |
|---|---|---|
| Python | 3.12.14 | `C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe` |
| Node.js | v24.19.0 | `C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe` |
| pandas | 3.0.1 | 위 Python 환경 |
| numpy | 2.3.5 | 위 Python 환경 |
| openpyxl | 3.1.5 | 위 Python 환경 |
| streamlit | 1.63.0 | 위 Python 환경 (대시보드 전용, `dashboard/requirements.txt`) |
| altair | 6.2.2 | 대시보드 차트 |
| scikit-learn | 1.9.0 | 예측 모델 (dashboard/requirements.txt) |
| scipy | 1.18.1 | scikit-learn 의존 |

분석 파이프라인(`run_pipeline.py`)은 pandas·numpy·openpyxl 만 사용한다. streamlit·altair·scikit-learn 은 대시보드·예측 모델에서만 쓴다 (`run_pipeline.py` 는 sklearn 없으면 모델 단계를 SKIP). 대시보드 포트: **8502** (8501은 다른 프로젝트가 사용 중).

`analysis_pipeline\node_modules`는 다음 번들 디렉터리를 가리키는 junction이다.

`C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\node_modules`

Excel 출력 스크립트는 이 경로의 `@oai/artifact-tool`을 사용한다. 원본 읽기와 독립 검증에는 Python 라이브러리를 사용한다.

## 환경 확인 명령

```powershell
& 'C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' --version
& 'C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe' --version
& 'C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -c "import openpyxl,pandas,numpy; print(openpyxl.__version__, pandas.__version__, numpy.__version__)"
```

## 재사용 파이프라인 실행

**반드시 codex-runtime python 으로 실행** (sklearn 이 이 환경에만 설치됨. 다른 python 은 model-train 단계 SKIP):

```powershell
& 'C:\Users\user\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' run_pipeline.py --config analysis_pipeline\config.json --allow-source-change
```

해시 확인 → G2·G1 집계·검증 → 기상 연계 → G3·G4 → 통합 Dataset → 예측 모델 → 검증 → Excel → `outputs\run_<타임스탬프>\`. 18단계, 확장 데이터 기준 약 20분. 상세는 [analysis_pipeline/SCHEMA.md](analysis_pipeline/SCHEMA.md).

원본이 정상 갱신되면 (순서):
```powershell
& '...\python.exe' analysis_pipeline\expansion_check.py --config analysis_pipeline\config.json   # 사전 점검
& '...\python.exe' analysis_pipeline\rebaseline_hashes.py --config analysis_pipeline\config.json
& '...\python.exe' run_pipeline.py --config analysis_pipeline\config.json --allow-source-change
& '...\python.exe' analysis_pipeline\expansion_check.py --config analysis_pipeline\config.json --write-baseline --note "..."   # 수용 후
```

## 원본 해시 확인 (수동)

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '1_혼련_B7 3호.xlsx','1_혼련_B7 4호.xlsx','2_성형_B7_모니터링.xlsx','3_성형_B7_검사실적.xlsx','4_검사_B7 1호.xlsx','4_검사_B7 3호.xlsx','4_검사_B7 4호.xlsx','202507-12_weather_data.csv','202601-08_weather_data.csv'
```

출력은 [SOURCE_HASHES.sha256](SOURCE_HASHES.sha256)와 일치해야 한다. 날씨 CSV(기상청 포항 지점 138, cp949 인코딩)는 사용자가 직접 다운로드한다.

분석 파이프라인 실행에는 네트워크가 필요하지 않다. 대시보드·예측 모델용 streamlit·altair·scikit-learn 은 사용자 승인 후 PyPI 에서 설치했다(회사 데이터 전송 없음). 재설치: `pip install -r dashboard/requirements.txt`.
