# Claude Code 인수인계

## 먼저 읽을 파일

1. [CLAUDE.md](CLAUDE.md) — 데이터 취급과 분석 규칙
2. [CODE_STATUS.md](CODE_STATUS.md) — 코드별 완료·검증 상태
3. [LOG.MD](LOG.MD) — 작업 이력과 확정 수치
4. [analysis_pipeline/SCHEMA.md](analysis_pipeline/SCHEMA.md) — 재사용 파이프라인 구조·갱신 절차
5. [dashboard/README.md](dashboard/README.md) — 대시보드 실행·구성
6. [ENVIRONMENT.md](ENVIRONMENT.md) — 로컬 런타임

원본이 바뀌지 않았는지는 `python run_pipeline.py` 가 자동 확인한다.

## ★ 지금 이어서 할 일 (2026-12-17 · 05:30 예약 띄우기 실패 → 고침 · 보완 넣음 — 다음 = 12-18 05:30 예약 확인 · 커밋은 요청 때)

- **12-17 05:30 예약 = 1초 만에 끝남(작업 스케줄러 결과 0 · 수집 · run · 메일 없음 · current 는 run_20261216_054026 그대로)**. 까닭 = `analysis_pipeline/daily/daily.ps1` 줄 끝이 CR CR LF 로 깨져(12-16 09:48 다시 쓰임 · 커밋 f84c7aa 에도 깨진 판) 줄 잇기(`)가 안 듣고 `-RedirectStandardOutput` 줄이 따로 떨어져 오류. 오늘 갱신은 사용자 결정으로 건너뜀.
- 고침: 이 PC · 꾸러미 daily.ps1 줄 끝 정상화(다른 .ps1 은 이상 없음). **보완(사용자 승인 12-17)**: daily.ps1 이 줄 잇기 없이 인자를 표(splat)로 넘김 · 끝난 뒤 daily_status.json 이 오늘 이 실행에서 새로 쓰였나(그리고 결과 「진행」 으로 멈추지 않았나) 확인 → 아니면 `outputs/daily/<날짜>/launch_fail.json` · daily_status「띄우기 실패」 · msg 알림창 · 관리자 메일(admin.txt · daily_mail --status) · 종료 1(작업 스케줄러 결과에 드러남). 가짜 프로젝트로 작업 스케줄러 시험 = 실패 경우 rc 1 · 상태 · 기록 · 정상 경우 rc 0 확인. 꾸러미 app 에도 복사.
- 대시보드(12-17 사용자): 「규격 부적합 상세」 → 관리자 「규격 적합 분석」 맨 위(기본 = 핵심 최종) · 8502 · 꾸러미 반영 · 커밋 안 함.
- 대시보드(12-17 사용자): 일반 사용자 메뉴 = 품질분석 · Lot 조회 · 제품검사 조회(CSV 내려받기 포함) · 8502 · 꾸러미 반영 · 커밋 안 함.
- 메일 EP 세션(12-17): daily_mail 이 ep_guard 세션(MAILBOX_COOKIES)을 씀 — 수집과 같은 길 · 커밋 안 함. 12-17 로그아웃 시험으로 무인 자동 로그인 실제 섬(15초) — 옛 쿠키 빈틈 고침(ep_guard.bind · daily_mail auto_session).
- 정리(12-21 사용자 승인 · 「지워도 됨」만 · D 14 → 32GB): outputs/_c3pre/db_before · outputs/_c2/*.db(스크립트 · 결과 JSON · config 백업은 남김) · 옛 run 9개(12-09 ×5 · 12-10 ×2 · 12-11 ×2) · _c3pre_*.png · _c3pre_sigma/ · %TEMP% 시험 파일. 목록 outputs/daily/20261221/cleanup_20261221.txt. **남김(다음 확인 때 다시 볼 것)**: run_20261215_043003(③ 전체 PASS 기록) · 09-29 ~ 11-25 옛 run 약 30개(1.6GB) · run_20261207_165721.
- **메일 받는 사람 바뀜(12-21 사용자)**: 수신 5 = 기초소재연구그룹 조직 주소(dept_02_G000_05) + 김동한 · 김하진 · 장명훈 · 이지현(품질섹션 과장) · 참조 없음 · 옛 명단 ~/.futurem/daily_mail/_before_20261221/. 20명 경고는 daily_mail 만 자동 「예」(DRAFT_SEND_ACCEPT_BULK · 스킬 고친 판 = packaging/skill_patches — 스킬 다시 깔면 다시 놓는다). 12-22 05:30 이 첫 자동 발송.
- **12-22**: 스킬 company-mail 갱신 때 20명 경고 「예」 판이 사라진다 — 메일이 임시보관함에 남으면 `grep -c ACCEPT_BULK ~/.claude/skills/company-mail/scripts/draft_send.js` 부터 본다(0 = 사라짐 → packaging/skill_patches 판 다시 놓기 · 새 판이면 그 위에 다시 넣기). 시작 가상 여유 기준 12GB · 자동 로그인에 domino.
- 메일 받는 사람(12-16 사용자): ~/.futurem/daily_mail/ to 12 · cc 10 · admin.txt(실패 메일 = 김철의만) · 제목 고정 「[불소성 MgO-C] 품질 분석 및 조기 경보 (규격 및 3σ 이탈)」 · 본문 첫 제목 옆 대시보드 링크 — daily_mail.py(커밋 안 함). 12-18 예약이 이 명단 첫 가동.

## ★ 지금 이어서 할 일 (2026-12-16 · 사내 PC 단독 구동 꾸러미 만듦 — 다음 = 다른 PC 에 설치 · 12-17 05:30 예약 확인)

- 꾸러미 `D:\Futurem_Offline_build\Futurem_Offline`(9.9GB) = runtime(python 3.14 + 패키지 · node) · app(코드 · DB 8 · raw · 지금 run · vendor\skills 3 · _committed) · keys · 설치.bat 등. 다시 만들기 = `packaging/build_offline.py --with-keys`.
- 저장소 코드: FUTUREM_PYTHON · FUTUREM_NODE · FUTUREM_SKILLS 환경변수 · git 없으면 `_committed`(snapshot · verify_product_inspect) · run_dashboard.ps1 · daily.ps1 이 `futurem_env.ps1` 있으면 불러씀. 이 PC 동작 그대로. 커밋 안 함.
- 백업 · 복원 원클릭(12-16): 백업.bat · 복원.bat · 복원_골라서.bat(backup.ps1 · restore.ps1) — data · raw · 지금 run · daily · 설정 · ~/.futurem(EP 세션 뺌) · 최근 2개 · backup_dir.txt 로 자리 · 복원 전 데이터 _복원전_ 보관. 작은 시험 폴더로 백업 → DB 망가뜨림 → 복원 = 해시 같음 확인.
- C 정리(12-16 사용자): npm 캐시 7.3GB 지움 · 옛 C 사본 `C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project`(13.2GB · 12-08 이전 판 · D 와 GitHub 에 다 있음) 지움 → C 여유 12 → 31GB.
- 꾸러미 갱신(12-16 저녁): 다른 창의 품질분석 메뉴 · 재생원료 수불(recycle_ledger_view · recycle_daily) 반영 — 바뀐 코드 5 · 스킬 bi-matrix-data · cryptography(+cffi · pycparser) · outputs/recycle_ledger · raw/sap. build_offline.py · futurem_env.ps1(FUTUREM_SKILL_PYTHON) 도 고침(커밋 안 함). 꾸러미 파이썬만으로 화면 8507 확인.
- 시험: 꾸러미 파이썬만(PATH 에서 시스템 python · node · git 뺌)으로 run 짧은 검증 45단계 PASS 30 · SKIP 15 · Dataset 7,879 · 대시보드 8506 정상. 예약 등록 · 수집 · 메일은 이 PC 예약을 덮어써 시험 안 함.

## ★ 지금 이어서 할 일 (2026-12-16 오전 · 3σ 로트 중심 셈 (나) 넣음 — 다음 = 12-17 05:30 예약 가동 확인 · 커밋은 요청 때)

- **사용자 결정 12-16**: (나) 로트 중심 · 부위(비고 글에서 읽음) 넣음 · 로트 전체 의뢰 = 기간 상관없음. 판정(점 = 의뢰 1·2차 평균 · 묶음 · 건)은 그대로.
- 코드(커밋 안 함): `spc_alarm_pipeline`(`lots` · `lot_view` · `lot_counts` · `lot_plant_month` · monthly 에 `로트_*`) · `verify_spc_alarm`(로트 셈 1항목 · 16항목) · `dashboard/streamlit_app.py`(큰 숫자 = 규격 이탈 로트 · 그중 3σ 이탈 · 3σ 경보 로트(규격 이탈 로트 뺌) · 첫 탭 「로트별」 + 로트 누르면 전체 의뢰 표 · 관리도 · 월별 로트) · `data_access`(lots) · `daily_mail`(로트 메일 — 제목 「규격 이탈 로트 n(3σ 이탈 n) · 3σ 경보 로트 n」) · `daily_update.spc_summary`(로트 숫자).
- 지금 run 에 넣음: run_20261216_054026/alarm/ = 새 판(옛 판 `*.before_lot` · `*.before_lotview`) · 검증 16 PASS · 8502 다시 띄움 PID 23792. 12월: 규격 이탈 로트 7(3σ 이탈 4) · 3σ 경보 로트 11 · 규격 이탈 의뢰 11 · 3σ 건 이탈 5 · 경보 6.
- 메일은 이번엔 안 보냄(내일 05:30 자동 메일부터 로트 꼴). 미리보기 %TEMP%\spc_new\mail_lot.html.

## ★ 지금 이어서 할 일 (2026-12-16 아침 · 첫 예약 가동 정상 · 3σ 표 로트번호 (A) 넣음 · 메일 다시 보냄 — 다음 = 12-17 예약 가동 확인 · 커밋은 요청 때)

- 12-16 05:30 첫 예약: 수집 9화면 0 · run_20261216_054026 PASS(33.5분 · 최소 여유 0.14GB) · 관문 4 PASS · 교체 · 8502 PID 15628 · 메일 보냄. 자동 로그인 안 쓰임(평소 로그인 섰음).
- 정리 대기 지움(12-16 사용자): outputs/_spc · daily/20261215_try1~3 · raw/qm/daily/20261215_try1~2 · run_20261214_082205.
- 로트번호 (A)안(12-16 사용자): spc_alarm_pipeline 이 alarms · cases · r3 · chart 에 `로트번호` · `로트연결` · verify 에 로트 대조 1항목(16항목) · 대시보드 두 표에 로트번호 칸(연속추정 「(추정)」 · 없으면 「미연결」) · 메일 이탈/경보 표에 로트번호. 시험 = %TEMP%\spc_new(로트 칸 빼면 기존과 같음 · 검증 PASS · 8504 화면 확인 · 메일 미리보기). 커밋 안 함.
- **지금 run 에 넣음(12-16 사용자)**: run_20261216_054026/alarm/ 두 파일 = 새 판(옛 판 *.before_lot) · 검증 다시 PASS · 8502 다시 띄움(PID 1164) · 두 표 로트번호 칸 확인. 메일 다시 보냄 「… (로트번호 추가)」(기록 outputs/daily/20261216/resend_lot/). 내일 05:30 예약은 새 코드로 그대로.

## ★ 지금 이어서 할 일 (2026-12-15 저녁 · 대시보드 정리 끝 · 커밋됨 — 다음 = 12-16 05:30 첫 예약 가동 확인)

- **12-16(수) 05:30 첫 예약 가동**(`Futurem_Daily` → `analysis_pipeline/daily/daily.ps1` → `daily_update`). 확인할 것: `outputs/daily_status.json` · `outputs/daily/20261216/`(collect.json · run.log · status.json · mail_body.html) · 메일(「[Futurem 3σ] 12월 누적 …」) · current.txt · 8502.
  - **12-15 저녁 사용자 결정**: 예약 실행에서 평소 Edge EP 로그인이 안 서면 자동으로 직접 연결(`collect/ep_guard.auto_login` → ep-login `ep_login.js --unattended` · daily.ps1 의 `FUTUREM_EP_AUTOLOGIN=1`). 기록 `~/.futurem/ep_autologin.log`. 통합 인증으로도 안 서면(종료 4) 수집은 종전처럼 종료 3 멈춤. 실제 로그인은 아직 안 돌려 봄(가짜 응답 시험만) · 커밋 안 함.
  - 그래도 멈춤(EP 로그인 끊김 · 종료 3)이면 사용자에게 평소 Edge EP 로그인을 청하고 `python -X utf8 -m analysis_pipeline.daily.daily_update` 를 손으로 다시(수요일 = 짧은 검증). login.sh 는 부르지 않는다.
  - run 실패 · 관문 막힘이면 까닭(manifest · status 의 관문)을 보고 — 교체하지 않은 채.
- LOG 91: 일반 사용자 메뉴 2개(대시보드 · Lot 조회) · 대기시간 → 상대충진(Heatmap 옆) · 최근 Lot 요약 내림. 8502 PID 15100.
- current = `run_20261215_144814`.
- 정리 대기: `outputs/_spc/` · `outputs/daily/20261215_try1 ~ 3` · `raw/qm/daily/20261215_try*` · 이전 run `run_20261214_082205` · `D:\tmp_kma.log`(사용자가 지움).

## 이전 중단점 (2026-12-15 오후 · 3σ 등급 · 메일 꼴 바꿈 끝 — 다음 = 커밋 · 12-16 첫 자동 가동 확인)

- **LOG 90**: 등급 이탈 · 경보 둘 · 28일 · 등급별 % · 건(대표 의뢰로 합침) · 이번 달 누적 · 제품 × 공장 · 월별 · HTML 메일. 검증 14항목 PASS.
- current = `run_20261215_144814` · 8502 PID 15404 · 메일 자동 보내기 성공(12-15 15:06).
- **12-16(수) 05:30 첫 예약 가동** — 아침에 메일 · `outputs/daily_status.json` 확인.
- **커밋 안 함**: `analysis_pipeline/daily/*` · `spc_alarm_pipeline.py` · `verify_spc_alarm.py` · `run_pipeline.py` · `dashboard/*` · `.gitignore` · CLAUDE.md · 문서.
- 정리 대기: `outputs/_spc/`(v2 · fs_test · 그림) · `outputs/daily/20261215_try1 ~ 3` · `raw/qm/daily/20261215_try*` · `D:\tmp_kma.log`.

## 이전 중단점 (2026-12-15 · ④ C3 끝 — 예약 켬 · 다음 = 커밋 · 첫 자동 가동 확인)

- **C3 켬(LOG 89)**: 예약 `Futurem_Daily` 월 ~ 금 05:30 → `analysis_pipeline/daily/daily.ps1` → `daily_update`(수집 → run → 관문 → 교체 · 8502 → 정리 → 메일). 상태 `outputs/daily_status.json` · 기록 `outputs/daily/<날짜>/`. **첫 자동 = 12-16(수) 05:30** — 그날 아침 결과(메일 · 상태 파일) 확인.
- 시험 3차로 current = `run_20261215_090144`(짧은 검증 · 기준일 12-14) · 8502 PID 26124.
- 메일 자동 보내기의 확인 열쇠 읽기를 고쳤지만 자동으로는 아직 한 번도 안 보냄 — 12-16 아침 확인.
- **커밋 안 함(C3 뒤 커밋하기로 — 사용자 12-15)**: `analysis_pipeline/daily/*` · `run_pipeline.py` · `dashboard/streamlit_app.py`(표 높이 auto · 통계제외 글) · `.gitignore` · CLAUDE.md(커밋 규칙 = 실제 모델) · 문서.
- 정리 대기에 더함: `outputs/daily/20261215_try1` · `_try2` · `raw/qm/daily/20261215_try*` · `D:\tmp_kma.log`(사용자가 지움).

## 이전 중단점 (2026-12-15 · ④ C3 구현 중 — 1 ~ 3 코드 끝 · 다음 = 시험 1회 승인)

- **사용자 결정 12-15**: 짧은 검증 날에도 3σ 검증 남김 · 자동 run 정리 = 이 도구가 만든 run 중 current 아닌 것 · 최근 3개 넘는 것만 · 커밋은 C3 끝난 뒤.
- **코드(커밋 안 함)**: `analysis_pipeline/daily/collect_daily.py`(다시 받기 기간에 걸린 달의 progress 열쇠 지우고 수집 코드 그대로 부름 · 지우기 전 판 `raw/qm/daily/<날짜>/progress_before/` · EP 안 서면 종료 3) · `daily_update.py`(수집 → run(`--no-current` · 화 ~ 금 `--quick-verify` · 월 전체) + 메모리 안전장치 → 관문(PASS · 행 1% · 기준일 · 제품×공장 30로트↑ 20% 급감) → 교체 · 8502 다시 띄움 → 정리 3개 → msg 알림 · `outputs/daily_status.json`) · `daily.ps1`(예약이 부름) · `run_pipeline.py --quick-verify`(독립 재현 12개 SKIP · 3σ 검증 · 원본 확인 남김 · manifest `verify_mode`) · `.gitignore`(outputs/daily · daily_status.json · raw/qm/daily).
- 확인: collect_daily `--dry-run` = 제품검사 11 ~ 12월 · 그 밖 12월 다시 받음 · 관문 = 새 vs 옛 통과 · 옛 vs 새 기준일 FAIL(맞음).
- **사용자 결정 12-15(2)**: 시험도 관문 통과 시 교체까지 · 짧은 검증 · 아무 일 없는 날도 「문제없음」 짧은 메일.
- **메일** `analysis_pipeline/daily/daily_mail.py`: 교체 + 새 경보 · 주의 → 목록 · 교체 + 없음 → 「문제없음」 · 멈춤 · 실패 → 까닭. 받는 사람 = `~/.futurem/daily_mail/to.txt`(주소록 --me). company-mail draft new → preview-send → send-draft(평소 Edge 로그인 빌림). `daily_update.MAIL_MODE = "draft"`(임시저장만) — **첫 판 승인 뒤 "send"**.
- **시험 1차(08:08)**: 수집 중 MES 성형 모니터링에서 멈춤(평소 Edge EP 로그인 끊김 · 종료 3) — 멈춤 처리 설계대로(run 안 함 · 알림 · 상태 파일) · 기록 `outputs/daily/20261215_try1/`. 사용자 재로그인 → **시험 2차 08:41 시작**.
- **남은 것**: 시험 2차 결과 보고 → 메일 첫 판 승인(MAIL_MODE send) → 예약 `Futurem_Daily` 켜기 → 커밋(C3 + CLAUDE.md 커밋 규칙 + 3σ 표 높이 auto).

## 이전 중단점 (2026-12-15 · ③ 끝 · 교체됨 — 다음 = ④ C3, 커밋은 요청 때)

- **③ 끝(LOG 88)**: `run_20261215_043003` 전체 PASS(45단계) · **current.txt 교체 · 8502 다시 띄움(PID 23184 · 8503 23796)** · 데이터 기준일 12-13 · 3σ 패널 새 run 산출물. 이전 current = `outputs/_spc/current.before_spc.txt`.
- 메모리 최소 여유 0.22GB(안전장치 안 멈춤) — C3 시각 정할 때 다른 큰 작업과 겹치지 않게.
- **커밋 `2bcb788` · 푸시(12-15 사용자 요청)** — 코드 8 · 문서 4(LOG 85 ~ 88 · 대시보드 규격 표시 포함). `outputs/` · 원본 Excel · 날씨 CSV 는 뺌(DRMONE 0 확인).
- **다음 ④ C3**: LOG 86 계획 그대로(월 ~ 금 05:30 · 다시 받기 기간 · 화 ~ 금 짧은 검증 + 월 전체 · 교체 관문 · run 3개 보관 · 메일 (나)) — 구현 계획 보고 · 승인부터.
- 정리 대기에 더함: `outputs/_spc/`(시험 산출물 · 화면 그림) · `run_20261214_082205`(이전 run · 임시 `alarm/` 포함) · `%TEMP%\liq\wd\old_1214_b4\`.

## 이전 중단점 (2026-12-14 · ② 3σ 구현 끝 — 다음 = ③ 3σ 대조 run 승인)

- **② 끝(LOG 87)**: 공장 연결 ①② · `spc-alarm` · `spc-alarm-verify` · 첫 화면 패널. run 없이 시험 = LOG 86 성적 재현 · 검증 PASS · 화면 8504. 커밋 안 함. 시험 서버 8504 는 확인 뒤 끔.
- **③ 예약됨(사용자 결정 12-14)**: **2026-12-15 04:30**(12-14 사용자 변경 · 처음 05:30) 1회 예약 `Futurem_SPC_Run_1215`(깨우기 켬 · 로그온 상태에서만) → `%TEMP%\liq\wd\spc_run_launch.ps1` = state.json 초기화(`--no-current` · 재시작 0) · 감시 예약 Futurem_Stage1_Watchdog(10분) · watchdog 실행 · 메모리 안전장치 `mem_guard.ps1`(0.4GB 미만 30초 → 감시 예약 지우고 run 멈춤 · 기록 `mem_guard.log`) · 1회 예약 스스로 지움. 원본 = 12-13 까지 수동 수집 DB(새 수집 없음). 이전 감시 기록 `%TEMP%\liq\wd\old_1214_b4\`.
  → 출근 뒤 할 일: `watchdog.log` · `run.log` 확인 → 새 run 과 `run_20261214_082205` 비교(행 수 · 공장 미상 · 경보 · 주의) 보고 → 승인 뒤 current.txt 교체 · 8502 다시 띄움. 그 뒤 ④ C3.
- **3σ 패널 임시 반영(12-14 사용자 요청 — run 승인 전)**: 시험 산출물 `outputs/_spc/alarm/spc_alarm*.json` 을 현재 run `run_20261214_082205/alarm/` 에 복사(README_임시.txt — 이 run 이 만든 것 아님 · 공장 연결 ①② + 12-13 까지 DB 기준) · 8502 다시 띄움(PID 14372 · 8503 17668) · 패널 보임 · 콘솔 오류 0. ③ run 교체되면 이 폴더는 안 쓰임.
- 결과 보고: 이 대화의 1회 알림이 12-15 06:07 에 run 결과 확인 · 보고(대화가 닫히면 사라짐 — 그때는 새 대화에서 위 「출근 뒤 할 일」).
- **8502 다시 띄움(12-14 · 사용자 요청)**: 이전 PID 29120 → 새 30592(8503 19692 · 런처가 새로 띄움) · 화면 코드 반영(품질 Trend 이름 · 3σ 패널 코드 — 지금 run 엔 산출물이 없어 패널 숨김) · 콘솔 오류 0. 8504 끔.
- 정리 대기에 더함: `outputs/_spc/`.

## 이전 중단점 (2026-12-14 저녁 · 3σ 설계 · C3 계획 확정 · 수동 수집 12-13 까지 — 다음 = ② 3σ 구현, 새 대화)

**순서(사용자 승인 12-14, LOG 86)**: ① 수동 수집(**끝남 12-14 15:43** · 2026-12-13 까지 · 중간에 EP 세션 끊김 → 사용자 재로그인 → 이어 받음 · 결과 LOG 86 · run 은 아직 안 함) → **② 3σ 구현(새 대화에서 시작)** → ③ 3σ 대조 run → 승인 · 교체 → ④ C3.
- **② 3σ 구현**: 설계는 LOG 86 그대로(R1 만 · 경보선 d 규칙 · 경보/주의 둘 다 첫 화면 · 이후 42일 이탈 가능성 % · 기준선 365일/최소 20 · R3 별도 목록 · 상위 10 재질 × 공장 × 규격 항목). 같이 넣을 것 = **공장 연결 ①②**(`product_inspection_pipeline.py` 216행 — `R4P7_RQST_NO` → 성형검사 성형기 · `REREQ_SRC_RQST_NO` → 원 의뢰 공장 · 근거 칸에 남김 · ③④ 안 넣음). 새 단계 `spc-alarm` → `run/alarm/spc_alarm.json` + 독립 검증 단계 + 첫 화면 패널(경보 · 주의 · 규격 이탈 · 관리도). 사후 시뮬레이션 코드 `outputs/_c3pre_sigma/review_365.py` 를 출발점으로. 스키마 확장 승인됨.
- **③ 3σ 대조 run**: `--no-current` · 전체 검증 · watchdog + 예약 Futurem_Stage1_Watchdog(10분) + 메모리 안전장치 → 현재 run 과 비교(행 수 · 공장 미상 감소 · 경보 · 주의 건수) 보고 → 승인 뒤 교체 · 8502 다시 띄움. 약 75 ~ 80분(B4 실측 73분).
- **④ C3**: LOG 86 계획 그대로(월 ~ 금 05:30 · 다시 받기 기간 · 화~금 짧은 검증 + 월 전체 · 교체 관문 · run 3개 보관 · 메일 (나) — 첫 판 승인).
- 정리 대기에 더함: `outputs/_c3pre/db_before/`(수집 전 DB 사본 7.6GB · ③ 교체 승인 뒤) · `outputs/_c3pre_sigma/` · `outputs/_c3pre_*.png`.

## 이전 중단점 (2026-12-14 오후 · 대시보드 정리 끝 — 다음 = 3σ 설계 → C3 → 3σ 구현)

- **끝남(LOG 85)**: 품질 Trend 규격 표시(제품 1개 = 규격선 + 이탈 점 자동 · 여러 제품 + 분리 「제품」 = 이탈 점만 · 지표 1개만 · 속 빈 점 = 평균 안 · 시료 이탈 · 범위 밖 규격 글자 · 지표 1개면 정규화 해제) · 첫 화면 모델 칸 내림(KPI = 데이터 기준일). 8502 PID 29120. 커밋 안 함.
- **결정(사용자 12-14)**: MY-H43 넣지 않음 · MES 스킬 vendor 사본 계속(별도 지시까지) · 회귀 · ML 조기경보는 첫 화면에서만 내림(관리자 화면 · 파이프라인 그대로).
- **다음 순서(승인)**: ① **3σ 조기경보 설계안 + 2026 경보 건수 시뮬레이션 보고 → 승인** — 첫 대상 = 2026-01-01 이후 로트 수 상위 10 재질(M-25FR · M-25F · MY-G10R · MY-G3 · MY-G9 · M-24 · MY-H54 · M-25G · MY-G6 · M-25R) · 근거 Al2O3 보고서 4절 · LOG 72 · `outputs/analysis_20261203_b6_al2o3/weekly_alarm.py` ② **C3 매일 수집 → run 자동 갱신**(계획안 보고 · 승인부터) ③ 3σ 구현(파이프라인 단계 + 검증 + 첫 화면 경보 패널).
- 정리 대기에 더함: `outputs/_c3pre_*.png`(화면 확인 그림 4개).

## 이전 중단점 (2026-12-14 · B4 끝 — run 교체 · 커밋됨 · 다음 = C3 매일 수집, 새 대화)

**B4 = 수집 사본 전 기간(2023-01-01 ~ 2026-12-10)**(사용자 결정 12-11 (가) · Parquet 확인 합침). 대시보드 첫 화면 기간은 **2026-01-01 그대로**(사용자 결정 12-11). 커밋 안 함 · 본 config 바꿀 것 없음(범위는 코드).
- 범위 코드: `db_source.SCOPE_FROM` · `db_raw._in_scope` · `qm_g4.LONG_FROM/OTHER_FROM` = 2023-01-01, 날씨 끝 = 받은 마지막 시각. 설비 범위 그대로.
- 메모리(이 PC 15.4GB): G2 본체 `_g2_rows`(7.3 → 2.5GB · 해시 같음) · 검증 `db_raw._gen_rows`(1c 10.2 → 6.8GB · 해시 같음 · 하나씩 냄). 1c 집계 · 성형 1타 검증은 여유 0.3 ~ 0.7GB 까지 내려가지만 통과.
- 대조 run 1 ~ 3차 FAIL → 고침: ① 사용자재 검증 = 입고검사 대상(CFMG · CFMH · CFMR) Lot 만 전수 매칭(그 밖 = 1c 에 Lot 적힌 비대상 원료는 흑연 CGRP98_100- 3 Lot 710줄뿐 · 기록) ② `lot_specs.apply` = 제품 빈칸(대상 밖 재질 MY-H43 로트 230214P0055)엔 MES 규격 · 판정 안 붙임 ③ 1c 검증 메모리(안전장치가 끔 → watchdog 이 「중단」으로 보고 다시 시작 — 안전장치는 이제 감시 예약을 먼저 지우고 run 전체를 멈춤).
- ⚠ 12-14 03:09 자동 설치에서 스킬 `refractory-mes-data` 가 빠짐 → 사용자 결정 (가): 12-11 판을 `analysis_pipeline/collect/vendor/refractory_mes_20261211/` 로 복사(README) · `qm_client` 가 그것을 쓰고 ep-login 은 스킬 자리에서 · 이름 바뀌면 멈춤. **왜 빠졌는지 사용자 확인 중 — C3 수집 방식은 그 뒤 정함.**
- EP: 수집은 평소 Edge 로그인만 빌림(`collect/ep_guard.py` · `ep/ordinary_only.js`) · 안 서면 멈추고 알림(login.sh 안 부름 — 메모리 ep-no-new-login). SAP 도 같은 규칙(대화에서 지킴).
- 배합이력 12-11 다시 받음(`collect/collect_mix_history.py`) — 12-09 판과 47재질 바이트 같음.
- **대조 run `outputs/run_20261214_082205` = 전체 PASS**(43단계 40 + 3 SKIP · 원본 사본 지움 · run 1.0GB). 결과 비교는 LOG 84(쓸 것). 실패 run `run_20261211_112615` · `_120305`(qm/ 지움 · 기록만) · `run_20261214_082205` 이전 시도 폴더 없음.
- **교체(12-14 사용자 승인)**: current.txt → `run_20261214_082205`(이전 `outputs/_b4/current.before_b4.txt`) · 8502 다시 띄움(PID 11864 · 8503 2076). 화면 정상(LOG 84). 비교 수치는 LOG 84.
**다음 = C3 매일 1회 수집 → run 자동 갱신**(새 대화에서 계획 보고 · 승인부터). 정할 것: ① 스킬이 빠진 까닭 확인 결과로 MES 손을 vendor 사본으로 계속 쓸지 ② 수집 시각(평소 Edge EP 로그인이 살아 있을 때 — 안 서면 멈추고 알림) ③ run 메모리(1c · 성형 1타 검증이 여유 0.3GB 까지 — 다른 큰 작업과 겹치지 않는 시각) ④ 배합이력도 매일. 그 뒤 정리(아래 목록 + 실패 run `run_20261211_112615` · `_120305` · `outputs/_b4/` · `_c1/` · `_c1p/` · `_c2/`(갱신 전 DB 사본 9개 포함)).
- 남은 결정: MY-H43 을 config.products 에 넣을지(12-07 「넣지 않음」 · B4 에서 로트 1개 들어옴).

## 이전 중단점 (2026-12-11 오전 · 수집 사본 12-10 까지 갱신 · Parquet 코드 끝)

- **수집 사본 갱신(12-11)**: 8 원본 2026-12 를 12-01 ~ 12-10 으로 다시 받음(LOG 83 — 늘어난 줄 · 값 바뀜 0 · 원본 응답 같음 · DRMONE 0). 갱신 전 DB `outputs/_c2/*.db`. **대시보드엔 아직 반영 안 됨**(run 다시 돌려야).
- ⚠ ep-login 이 EP 로그인용 창으로 로그인함 → 사용자 평소 Edge 의 메일 · 일정 · EP 포털 앱 띄우기가 끊긴 상태. 작업 끝나고 사용자에게 「EP 돌려줘」 여부 물어 `login.sh --give-back`.
- **성형 1타 Parquet 코드 끝**(대조 run · 교체 전): 시험 `outputs/_c1p/` · 158조합 같음 · 대조 `outputs/_c1p/c1p_compare.json`. 현재 run 은 SQLite 라 대시보드는 JSON 길.
- 배합이력: 12-09 판. C3 매일 수집에 넣기로 제안(collect 로 옮김).
**다음 = B4 계획 보고 · 승인**(범위 2023-01-01 ~ 2026-12-10 · 대시보드 기본 기간 2023-01 · 대조 run 이 Parquet 도 확인할지 · 배합이력 다시 받을지).

## 이전 중단점 (2026-12-11 · C2 끝 — run 교체됨)

**C2 = 날씨를 기상청 API허브 DB 로**(사용자 승인 12-10 — 범위 (가) 지금 CSV 범위 2023-08-01 ~ 2026-11-23, 넓히는 것은 B4). 커밋 안 함.
- 수집 `analysis_pipeline/collect/collect_kma_weather.py`(읽기 · kma_sfctm3 · 지점 138 · 한 달 한 번 조회) → 원본 응답 `raw/kma/sfctm3_138/<연도>/*.txt.gz` 48개 · DB `data/kma_weather.db`(fetch_log SHA-256 · rows = 시각 하나). 2023-01 ~ 2026-12-10 18시 34,555시간 · 빠진 시간 0. 키 = `%USERPROFILE%\.futurem\kma_api_key.json`(저장소 · 로그 · 원본에 키 글자 없음 확인).
- 대조 `outputs/_c2/c2_compare.py`: CSV 29,041시간 7칸(기온 · 습도 · 강수 · 풍속 · 풍향 · 증기압 · 이슬점) 모두 같음 — 풍향 API 36방위 ×10 = CSV, 기온 · 이슬점 −9.0 ℃ 는 실제 값(결측 = −99).
- 파이프라인: `db_source` 키 `weather`(`_weather_table` · `weather_rows` — CSV 17칸 꼴 · 풍향 ×10 · 결측 빈칸) · 검증 `db_raw.weather_csv_rows` · `open_csv_rows`(verify_lot_dataset · verify_weather_link). run 없이 대조 `c2_load_compare.py` load_hourly 29,041시간 같음.
- 대조 run `outputs/run_20261210_193525` 전체 PASS(40 + 3 SKIP) · C1 run 과 JSON 12개 바이트 같음 · 날씨 2개는 출처 이름만 · 모델 · 조기경보 같음 · 원본 해시 「DB 로 바뀜」 16 → 21(날씨 CSV 5).
- **교체(12-11 사용자 승인)**: 본 config `db_sources.weather` · `db_raw_dirs["kma_weather.db"]`(이전 `outputs/_c2/config.before_c2.json`) · current.txt → `run_20261210_193525`(이전 `outputs/_c2/current.before_c2.txt`) · 8502 다시 띄움(29984 → 23052, 8503 30292 → 30036). 화면 오류 0 · 대기시간 블록 같음 · 일 기온 1,211일.
- 날씨 CSV 6개는 원본으로 그대로 둠(분석 입력에서만 빠짐).
**다음**: 성형 1타 (가) Parquet(사용자 승인 12-10 — 약 2시간 · 대조 run 1회) → B4 (나) DB 전체 2023-01~ → C3 매일 수집. 커밋은 요청 때(C2 코드 + raw/kma 48개, DB 제외).

## 이전 중단점 (2026-12-10 저녁 · C1 끝 — run 교체됨)

**C1 = 성형 1타 조회용 SQLite + G4 ② 방식 + run 끝 `qm/` 사본 정리**(사용자 승인 12-10 — 대조 (가) 전 제품 · 사본 정리 함께 · G4 (나) C1 과 함께). 커밋 안 함 · 본 config 안 바꿈 · 8502 그대로.
- 새 코드: `analysis_pipeline/shot_db_build.py`(JSON 둘 → `shot_fill/shot_points.db`, 상대충진(타) · 이상치 미리 계산) · `verify_shot_db.py`(독립 — 줄 · 칸 · 해시 · 상대충진 다시 계산).
  대시보드 `data_access.load_shot_points_db` · `load_knead_wait_db`(고른 로트만, DB 없으면 JSON 길) · `streamlit_app._shot_points_for` · `_knead_wait_block`. 시험 때만 환경변수 `FUTUREM_SHOT_DB`.
- G4 ②: `db_source` 키 `group4`(`_g4_table` = S3 와 같은 함수로 All → G4 양식 Table, xlsx 안 씀) · `g4_all_rows` · `db_raw.g4_all_sources`(검증용) · `product_inspection_pipeline._all_sources` · `verify_lot_dataset` · `run_pipeline`(db_sources.group4 면 S3 블록 건너뜀 · 원본 응답은 db-source-check).
- `run_pipeline`: 단계 `shot-db-build` · `shot-db-verify` 더함 · 마무리에 `qm/` 사본 SHA-256 을 manifest `qm_copies` 에 적고 전부 PASS 면 지움(FAIL 이면 남김).
- 시험 config `outputs/_c1/config_c1_test.json` = 본 config + `db_sources.group4` + `db_raw_dirs["quality.db"]`.
- 결과(outputs/_c1/): ⓐ 시험 DB 247.6MB · 검증 6/6 PASS · ⓑ 대조 158조합 같음(`c1_compare.json`) · 화면 측정(시험 서버 8504 DB · 8505 JSON, 끔) · ⓒ G4 대조(`g4_compare.json`) — Table 머리글 · 역할 · 행 19,858 · 행 번호 같음, 칸 차이 = 비고 180칸 줄바꿈뿐(xlsx 를 거치면 서버 `\r\n` 이 `\n\n` 으로 바뀌던 것 — DB 길은 서버 글자 그대로), 제품검사 산출 19,858시료 칸 차이 0(원본파일 칸 이름만 `DB:product_inspect`).
- ⚠ DRM: 사내 DRM 이 run 의 xlsx 7개 · `outputs/_source_snapshot/` 54개 · `outputs/_b1/` 92개를 다시 감쌌다(12-10 확인). 분석 입력은 DB · JSON 이라 영향 없음. `_source_snapshot` 은 run 마다 새로 지음.
**다음**: ⓔ 보고 → 승인 뒤 ⓕ 대조 run(`--config outputs/_c1/config_c1_test.json --no-current`, watchdog · 감시 예약) → ⓖ 승인 뒤 본 config 반영 · run 교체 · 8502 다시 띄움.
**12-10 18:28 ⓕ 대조 run = 완료 · 전체 검증 PASS** — `outputs/run_20261210_182820`(43단계: 40 PASS + 3 SKIP — `shot-db-build` · `shot-db-verify` 더함, `qm-product-inspection`(S3) 빠짐) · current.txt 그대로. 대조 `outputs/_c1/c1_runs_compare.py` → `c1_runs_compare.json`.
- Dataset JSON 바이트까지 같음 · G4 집계 · 1c · 모델 · 조기경보 값 같음(생성 시각만 다름). 다른 것 = 출처 이름 칸만: 제품검사 원본파일 · 샘플연계 G4_파일 · G2 연결 검사파일(`4_검사_QMDB_All_불소성.xlsx` → `DB:product_inspect`).
- `qm/` 사본 7개 해시를 manifest `qm_copies` 에 적고 지움 → run 0.58GB(현재 run 7.84GB). D 남은 공간 37GB. `shot_fill/shot_points.db` 247.6MB.
**→ ⓖ 승인 대기**: 본 config 에 `db_sources.group4` · `db_raw_dirs["quality.db"]` 반영 · current.txt → 새 run · 8502 다시 띄움(PID 확인 뒤 그 PID 만).
**12-10 19:0x ⓖ 끝(사용자 승인)**: 본 config 반영(이전 판 `outputs/_c1/config.before_c1.json`) · **current.txt → `outputs/run_20261210_182820`**(이전 `outputs/_c1/current.before_c1.txt`) · 8502 다시 띄움(옛 PID 22160 만 끔 → 새 PID 29984 · 8503 은 런처가 새로 띄움 30292). 화면 확인: 첫 화면 4.3초 · 성형 1타 M-25FR 74,624점 4.1초 · 제품검사 조회 정상 · 오류 0. 감시 예약은 완료 확인 뒤 스스로 지워짐(18:58).
- 12-10 이전 run `run_20261209_132533` 의 `qm/` 7.5GB 지움(사용자 승인 · D 남은 45GB) · 커밋 · 푸시(사용자 요청). 남은 것 · 전 제품 성형 1타가 2.3초 느린 것 개선안(C1 뒤 따로) · 그 뒤 C2 날씨 API.

## 이전 중단점 (2026-12-09 오후 · B3 끝)

**B2 · B3 끝(LOG 79)**: 원본을 엑셀 대신 MES · 품질관리 직접 조회 DB 에서 읽는다(G1 · G2 · G3 · 1b · 원료 · 1c · 건조로 + 바인더 = 품질관리 배합이력). 본 `config.json` 반영 · **현재 run `outputs/run_20261209_132533`**(39 PASS + 3 SKIP · Dataset 6,706 × 257 · 통계제외 18) · current.txt 바꿈 · 대시보드 8502 다시 띄움(PID 17828, 이전 run 은 `outputs/_b1/current.before_b3.txt`).
- 이전 엑셀 run `run_20261207_165721` 은 비교용으로 남김. 대조 run 1 ~ 4차(`run_20261209_083645` · `_084443` · `_104622` · `_124506`)는 정리 대기 목록에 더함(아래).
- **커밋 `91c562d`**(main · 푸시 안 함 — 사용자 요청 때) · 코드 · 문서 · 대응표 · 배합이력 원본 응답 76파일, DRMONE 0.
- 아직 파일: 날씨 CSV(C2 에서 기상청 API) · G4 는 S3 길(DB → All 양식 — ② 로 옮길지 미정) · reference(회귀 대조).
- **바인더 혼재 목록 보기**(사용자 요청 — 지시하면 보여 줌): `python -X utf8 -m analysis_pipeline.tools.binder_mixed_list [--product M-25FR] [--dataset-only] [--csv 파일]` — 로트 · 제품 · 배합 · 공장 · 연결상태 · 혼련 배치 수(일액형 · 이액형 · 혼재 · 바인더 없음) · 이액형 배치비율 · 전환 횟수 · 처음/마지막 혼련 · 설비 · 통계제외. 현재 run 151로트(Dataset 129).
- 한 로트번호에 제품 둘 6로트(따로 둠 — 사용자 결정 (가)): 240507P0017 M-25FR/M-25R · 240610P0023 M-25FR/MY-H53 · 240930P0004 M-25F/M-25FR · 260713P0004 MY-H3/MY-H53 · 260713P0015 M-24/M-25FR · 260819P0003 MY-G10R/MY-H51.
**다음(계획 순서, 단계마다 보고 · 승인)**: C1 성형 1타 결과(shot_fill 166MB · shot_wait 60MB)를 조회용 SQLite 로 → C2 날씨 기상청 API(키는 저장소 밖) → B4 (나) DB 전체 2023-01~ run · 대시보드 기본 기간 2023-01 → C3 S4 매일 수집. G4 를 ② 로 옮길지도 그때 묻는다.
**최종 완료 후 지울 파일(마지막에 승인받고 지움)**: 아래 「B · C 계획 승인」 절 목록 1 · 2 + 대조 run 1 ~ 4차(남은 결과 약 0.35GB씩) + `outputs/_b1/`(측정 · 대조 스크립트 · 평문 사본 `snap/` · 시험 config — 기록은 LOG 79).
**12-09 디스크 정리(사용자 승인 — D 남은 공간 6.5GB → 39GB)**: 원인 = run 마다 원본 DB 7개(7.5GB)를 `qm/` 로 복사. 지운 것: 대조 run 1 ~ 4차의 `qm/`(30.0GB — `data/` 와 SHA-256 같음 확인) · 목록 3 · 4(`data/qm_mes_knead_usage_badkey_20261207.db` · `_before_dupfix_20261208.db`) · 목록 5(`outputs/run_20261201_172656`). 현재 run 의 `qm/` 은 둠(`--resume-group2-verify` 용). 다시 쌓이지 않게 run 끝에 `qm/` 사본을 지우는 코드 변경은 C1 에서 승인받고 함.

## ★ 프로젝트 폴더 C → D 이전 (2026-12-08 14:3x ~ 14:5x · 사용자 승인)

새 위치 **`D:\GitHub\futurem_project`** (이전 `C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project` — 확인 뒤 사용자가 직접 지움, 그때까지 그대로 둠).
- robocopy 2회(2차 = 대시보드 끈 뒤 바뀐 것 0) · 9,546파일 · 13,654,108,738바이트 C = D · git HEAD `9cb82f5` · status 197줄 같음 · 큰 DB 3개 해시 같음 · 원본 27개 C = D.
- D 드라이브 DRM 시험(xlsx · csv · json · db · xml.gz 새로 만듦 · 복사) — 표식 안 생김. **원본 27개는 C 에서와 같이 지금 DRM 상태**(`SOURCE_HASHES` 와 다름 — 이전 탓 아님).
- `.venv` D 에서 새로 지음(패키지 44개 C 와 같음). 고친 경로: `config.project_dir` · `outputs/current.txt` · `raw/qm/run_mes_chain*.sh` · CLAUDE.md · 이 파일 ·
  저장소 밖 `%TEMP%\liq\wd\watchdog.ps1` · `mes_chain_launch.ps1`(BOM 붙임, 백업 `*.backup_c_1208.ps1`) · 작업 스케줄러 `Futurem_Dashboard`(D 경로).
- 대시보드 D 에서 뜸(8502 · 8503) · Dataset 7,104행 읽음. `Futurem_Dashboard_Watch` 다시 켬. `Futurem_Stage1_Watchdog` 작업은 지금 등록돼 있지 않다(파이프라인 실행 때 다시 건다).
- 옮기지 않은 것: 보고서 공유 서버(8765 · `%TEMP%\liq\share` · C 의 `.venv` · `outputs/share`) — 감시 스크립트가 12-08 까지라 C 에 둠.
- 보고서 공유 서버 재개(12-09 사용자 요청 · **2026-12-30 까지**): `%TEMP%\liq\share\share_server.py` 가 `D:\GitHub\futurem_project\outputs\share` 를 8765 로 내줌(첫 화면 = M-25FR 추이 보고서) · 감시 작업 `Futurem_Share_Watch` 10분마다 · 12-31 0시에 410 으로 닫힘. 링크 `http://192.168.214.57:8765/`
- Claude Code 메모리를 `~/.claude/projects/d--GitHub-futurem-project/memory/` 로 복사(새 대화에서 실제 폴더 이름 확인).
- **다음**: 새 대화에서 B(MES DB 직접 읽기) · C(날씨 API · 기간 확대 · 매일 수집) **계획안을 다시 보고하고 승인받는다**(사용자 지시 12-08).

## B · C 계획 승인 (2026-12-08 · 사용자 승인) — B1 · B2 · B3 진행 기록
**조합**: 원본 읽기 **②**(`core/sources.py` `load_db` — DB → 지금과 같은 `Table` 객체, 엑셀 양식 변환 없음) · 범위 **(가-1) 엑셀이 덮던 범위로 먼저 맞추고 → (나) DB 전체 2023-01~** · (나) 전에 **성형 1타 결과(shot_fill 166MB · shot_wait 60MB)를 조회용 SQLite 로**(대시보드 속도는 원본 읽기 방식이 아니라 run 결과 크기에 달림).
**순서**(단계마다 보고 · 승인): B1 열 대응표 · (가-1) 경계 · 1c 배치 규칙안(읽기만) → B2 `load_db` · 원본 직접 열던 곳 옮김 · 검증은 SQLite 직접 읽는 별도 경로 · G4 도 ② 로 · 「읽는 코드 확인」(DB 표 ↔ 엑셀 표 칸 대조) → B3 (가-1) run · 교체 → C1 성형 1타 조회용 DB → C2 날씨 기상청 API → B4 (나) run · 대시보드 2023-01 → C3 S4 매일 수집.
**결정**: ③ 바인더 (가) 1c 실투입 판정만(배합-바인더 엑셀 안 읽음) · ④ 기상청 API 키 사용자 보유(저장소 밖에 둠) · G1 혼련 조건은 1c DB 로 대체 · **원본 확인 규칙을 `SOURCE_HASHES` → 수집 원본 응답 해시(`fetch_log`) 대조로 바꿈**(B2 에서 코드와 CLAUDE.md 함께 고침) · 1c 배치 규칙은 B1 안을 보고 사용자가 정함.
**B1 진행(12-08)** — 측정 스크립트 · 결과 `outputs/_b1/`(커밋 안 함, 평문 사본 `outputs/_b1/snap/`). (가-1) 경계 실측 끝(G2 엑셀 1,414,606줄 · 1c 438,075줄).
**1c 배치 규칙 = 사용자 결정 (가)**: 배치 = (설비 · 혼련 Pallet `MTRL_NO` · 혼련시작 `LVL2_RCV_STRT_DT`) 묶음 · 공통값은 묶음에서 한 번 · 자재 중량 = `ACTL_RST_QTY_WGT`(엑셀 「사용자재 중량」과 100% 같음, `USE_MTRL_WGT` 아님) · 공통값이 줄마다 다른 3배치는 첫 줄 값 + 목록 기록 · 혼련시작 빈 79줄은 넣지 않고 건수 기록.
대조((가-1) 범위): 엑셀 37,457 · DB 37,588 · 둘 다 37,430(37,354 자재 · 중량 같음) · 자재 구성 다름 76 · 엑셀에만 27(= 서버에서 사라진 5 Pallet) · DB에만 158 — 차이는 엑셀 머리행 규칙이 배치를 잘못 가른 곳(예 B6 #1 M26A091001 · B7 #3 M26H101019), 서버 값으로 감.
1c 엑셀 겹침(M-25FR 파일 ↔ All)은 `run_pipeline.py` 의 `mu_all_dedup`(2,978배치) · 1b `psd_all_dedup`(5,620) · G2 `g2_all_dedup`(62,529타)가 거름 — DB 는 원천이 하나라 ② 에선 이 단계가 필요 없음.
**열 대응표 초안 `analysis_pipeline/schemas/db_map/<화면>.json` 6개**(12-08, 커밋 안 함): 엑셀 · DB 1:1 짝으로 칸별 대조 — 값 있는 엑셀 칸 전부 서버 열과 100% 같음.
꼴 차이: 서버는 모두 글자(정수도 `131.0` · 차수 `1.0`), 엑셀은 수 · 글자 섞임 → B2 에서 정할 것(아래 보고). G3 상하 구분 = `UPR_LOW_TP` 코드(Z 무 · U 상 · D 하). 원료 0.075+ 항목 코드 둘(CFMG · CFMH `C1P2N790` · CFMR `C1M2N195`).
엑셀과 다른 곳(서버 값으로 감): G2 MY-H53 엑셀 2024-07-13~ 87,097줄 끝 5칸(진공 · 가압 · 탈형 · 성형시간 · NG구분)이 비었는데 서버엔 값 · G3 엑셀의 소성(B5) · 제품구분 빈 TEST 4,676줄은 DB(불소성만) 에 없음 · 원료 몇 Lot 서버에만 값.
**B1 끝 · 사용자 결정(12-08)**: ① 꼴 규칙 — 열쇠 정수 칸(차수 · 검사번호 · 성형 순번)은 `1.0` → `1` · 측정값 칸은 수로 · 날짜 · 글자는 서버 글자 그대로(B2 대조로 확인) ② DBH-4-2L G3 소성 8줄은 (가) 빠진 채로 둠(불소성만 분석). → **B2 시작**.

### ▶ B2 진행 상태 (중단되면 여기서 이어감 — 12-08 저녁 갱신)
**끝난 것(커밋 안 함 · config 는 아직 안 바꿈 → 지금 파이프라인 · 대시보드는 예전 그대로)**:
- `analysis_pipeline/core/db_source.py`(새) — DB → 엑셀 로더와 같은 `Table`. 대응표 `schemas/db_map/*.json`(머리글 · 머리글_원본행 · 열 · 정렬) · 범위 (가-1) `SCOPES` · 꼴 `convert` · 1c 배치 규칙 `_usage_batches` · G1 투영 `_g1_project`(키 `group1` → 1c 에서 B7 배치 머리행만, G1 42열).
- `core/config.py` `source_files` — `cfg["db_sources"][key]` 가 있으면 `[DbSource]` 를 돌려줌(DB 자리 = 환경변수 `FUTUREM_DB_ROOT`/파일이름, 없으면 project_dir/경로).
- `core/sources.py` `load_source` — `DbSource` 면 `db_source.build_table`.
- `core/db_raw.py`(새) — 검증용 독립 읽기(`iter_rows(src)` = 엑셀 values_only 와 같은 줄 꼴, 범위 · 배치 규칙 따로 적음).
- 측정(전 화면 DB 에서 바로): 건조로 29,313 · G3 143,502 · 1b 25,334 · CFMG 7,201 · 1c 415,866줄/38,468배치(34초) · G1 28,982배치 · G2 1,388,026(52초). 1c 배치 공통값 다름 0.
**남은 것(순서)**:
1. 엑셀을 직접 여는 검증 코드를 `db_raw.iter_rows` 로: `verify_dry_furnace.py:45` · `verify_knead_psd.py:45` · `verify_material_cfmg.py:42` · `verify_material_usage.py:94,208` · `verify_lot_dataset.py:311,365,387,(513,522 G3)` — `if db_raw.is_db(fp): rows = db_raw.iter_rows(fp) else openpyxl` 꼴.
2. 1b 입도 MES 규격(위 행 하한 · 상한): `knead_psd_feature_pipeline.mes_specs_by_lot` · `verify_lot_dataset.py:605` 가 `_drm_extract` All 추출본을 읽음 → DB 의 `R3P5N…_LOW/_UPR` 로 같은 [재질 · 의뢰일시 · 설비 · 차수 · Lot · 채취일 · 관리점 · 하한 · 상한 · 측정값] 를 짓는 함수(db_source 에 `psd_spec_rows`). 관리점 코드: 3.35+ R3P5N050 · 2.80+ R3P5N090 · 1.00+ R3P5N240 · 0.300- R3P5N370 · 0.075- R3P5N410.
3. `run_pipeline.py`: DB 6개를 run/qm 로 복사 + `FUTUREM_DB_ROOT` · 원본 응답 해시 대조(qm_g4.raw_digest 꼴, raw/qm/<화면>/) · db_sources 키는 스냅숏 · SOURCE_HASHES 에서 빼기 · `g2_all_dedup` · `psd_all_dedup` · `mu_all_dedup` · `knead_from_usage` 단계는 db_sources 에 있으면 건너뜀 · 날씨(CSV)는 C2 까지 기존대로.
4. config.json 에 `db_sources`(group1 · group2 · group3 · knead_psd · material_cfmg · material_inbound · material_usage · dry_furnace) — **binder_type 은 sources 에서 뺌**(결정 ③ (가)).
5. CLAUDE.md 원본 확인 규칙 고침(사용자 승인됨: SOURCE_HASHES → 수집 원본 응답 해시 대조).
6. 「읽는 코드 확인」: 엑셀 run(현재 run_20261207_165721) ↔ DB run 의 단계별 산출물을 로트 단위로 대조 → 보고 → 승인 뒤 B3.
**측정 · 대조 스크립트**: `outputs/_b1/`(b1_map.py · b1_form.py · b1_1c_batch2.py · b1_snap.py — 평문 사본 `outputs/_b1/snap/`).
**12-08 밤 진행**: 1(검증 코드 4개 + verify_lot_dataset 5곳 `db_raw.open_rows`) · 2(입도 규격 `db_source.psd_spec_rows` · 검증은 SQLite 직접) · 3(run_pipeline `db-source-check` · 스냅숏/해시에서 db 키 뺌 · 엑셀 단계 4개 건너뜀 · `--no-current` 옵션) 끝. 시험 config `outputs/_b1/config_b2_test.json`(본 config 안 바꿈).
단계 시험(DB 원본): 건조로 · CFMG · 1b 입도 집계+검증 PASS. 엑셀 run 대비 — 건조로 값 차이 0(DB에만 11-25~12-08 324시간) · CFMG 다름 3(엑셀 빈칸 → 서버 값) · 입도 다름 2로트(2611 새 시료). 1b 범위에 **B4 혼련기**도 넣음(엑셀 All 에 B4 6줄 있었음).
**⚠ → 해결(12-09 사용자 결정 (가′))**: 1c 배치 = (설비 · 혼련시작) — Pallet 둘에 걸친 121배치를 한 배치로(목록 stats 「배치_Pallet둘」). 고친 뒤 1c 집계 38,347배치(사용 38,346 · 병합 0 · 제외 1) · 검증 9개 전부 PASS(병합 검증은 조각 0 이면 PASS 로 고침).
**CLAUDE.md 원본 확인 규칙 고침(12-09)**: DB 원본 = 원본 응답 해시 대조 · 파일 원본(날씨 · reference) = SOURCE_HASHES.
**다음**: 대조 run(시험 config · `--no-current`) — watchdog `state.json` 의 `resume_args` = `--config outputs/_b1/config_b2_test.json --no-current` 로 준비함(이전 로그는 `%TEMP%\liq\wd\old_1209\`). G4 를 ② 로 옮기는 것은 아직(S3 길 그대로).
**12-09 08:36 대조 run 1차 = 중단(source-hash)** — `outputs/run_20261209_083645`(남김) · 감시 예약 내림 · current.txt 그대로. db-source-check PASS(원본 응답 6 DB 3,596개 같음). 중단 원인: SOURCE_HASHES 기준선 27개 중 **DB 원본으로 바뀌어 이제 읽지 않는 엑셀 18개가 「누락」** 판정(데이터 변경 아님 — 코드 쪽 문제).
→ 사용자 결정 (가): 해시 확인은 파일로 읽는 원본만(기준선 중 DB 로 바뀜 16 · 읽지 않음 2 = 배합-바인더 표는 기록만, `retired_source_patterns`). 날씨는 C2 뒤 DB 로 옮기면 같은 규칙으로 빠짐.
**12-09 08:44 대조 run 2차 = 완료 · 전체 검증 PASS** — `outputs/run_20261209_084443`(39 PASS + 3 SKIP, 19분) · current.txt 그대로(`--no-current`). 대조 `outputs/_b1/b2_cmp_runs.py` → `b2_cmp_runs.json`. **결과 보고 · 확인 대기**(바인더유형 빈칸 문제 — 아래).
- 같은 로트 값 차이는 모두 원천 차이로 설명됨: G4 0 · 건조로 0 · G3 6 · 입도 2 · CFMG 3(엑셀 빈칸 → 서버) · G2 70(MY-H53 엑셀 빈 5칸 → 서버 값) · G1 77(1c 배치 경계 — 엑셀 머리행 규칙이 다른 배치 자재를 붙인 곳) · 1c 71(Pallet 둘 121배치 · 배치 경계).
- 엑셀에만 441 = 모두 제품 빈칸 로트(17재질 G3 — S3 ㉠, MINIMAL) → DB(불소성 G3)에선 안 생김. 제품 있는 로트 6,654 → 6,697.
- **⚠ 바인더유형**: 결정 ③ (가)로 배합-바인더 표를 빼자 1c 실투입이 없는 로트(B5 · B6 · 2023~25 대부분) 4,247행이 빈칸(엑셀 run 은 배합 매핑 일액형 843 · 이액형 157 · 미매핑 3,232). 모델 대상 M-25FR · MY-H53 1,014로트가 빈칸.
- 모델 확장창 R²(엑셀 → DB): 소지비중 0.172 → 0.266 · 부피비중 −0.049 → 0.008 · 기공률 0.334 → 0.312 · 압축강도 −0.030 → 0.030 · 학습 610 → 628행. 조기경보 recall@30% 0.391 → 0.382.
**12-09 바인더 — 사용자 결정 (나) + 품질관리 배합-바인더 수집**: 화면 = 품질관리 「배합정보관리 › 재질별배합이력」 `q110202150`(`&init=1` 재질 목록 358 · `&find=1` v_strMtrlQltCd → findMixCode · findMixInfo(배합마다 원료 · 배합비 · 구분 M/S/B) · findMixInfoRow). config.products 48재질 조회 끝(읽기만) — 원본 응답 `raw/qm/mix_history/q110202150_<재질>_20261209.xml.gz` + `fetch_log.json`. 수집 스크립트 `outputs/_b1/collect_mix_history.py` · 판정 `outputs/_b1/b2_mix_binder.py` → `outputs/_b1/mix_binder_table.json`(1,366 재질·배합: 이액형 922 · 일액형 253 · 바인더없음 188 · 혼재 3). 판정 = 배합비 > 0 인 KRM-328(일액형) · PN_L/PN_P(이액형). 기존 엑셀 표와 대조: MY-H53 34/34 같음 · M-25FR 28 같음 · 2T3 다름(혼재) · 2T4/2T5 엑셀 표에 없음. 배합표 판정 ↔ 1c 실투입 6,067 같음 / 150 다름. 결과 보고 · 확인 대기(메뉴 표 `outputs/_b1/qm_menu.json`).
**사용자 결정(12-09)**: ① (가) 바인더유형 원천 = 품질관리 배합이력 표(엑셀 표 2개 대신 · 원본 응답 해시 확인) ② 바인더 칸이 시험 원료(`SANX_L2` · `SANX_P_CA-SA` · `1002698`)인 배합은 **시험 제조 → 분석에서 아예 제외, 생산 시기만 기록** ③ 판정 순서 1c 실투입 먼저 → 없으면 배합표(그대로).
확인한 범위: 시험 원료 배합 24(DBH-4-2L 18 · MY-G10R 2T · MY-G8 28T1 · MY-H29 26T3 · MY-H31 50T2 · MY-H44 27CT · MY-H54 4BT) · Dataset 로트 14행(2024-03 ~ 2025-01, 모두 MINIMAL · 판정 미상) — 이 중 3로트(240311P0069 「28 | 28T1」 · 240826P0059 · 241223P0037 「50A2 | 50T2」)는 시험 배합과 일반 배합이 함께 적힘 → 제외 범위 사용자 확인 중. 그 밖 「바인더 없음」 164배합(PN_CB8030 · PN_HMP-P-1 119 · PN_HV 10 · 1001576 6 · 바인더 칸 없음 25 등)은 분류 미정.
**DBH-4-2L = 소성 벽돌 제품(불소성 아님 — 사용자 확인 12-09)**. 품질관리 서버는 제품검사 408시료를 「불소성」으로 내주고 config.products 48개에도 있다(서버 구분 · 목록이 실제와 다름). Dataset 에는 지금 0행(G3 · G2 연결 없음). 배합 18개 전부 바인더 = `SANX_L2` → 시험 원료 배합 24 중 18 은 이 소성 제품의 정상 배합. config.products 에서 뺄지는 사용자 결정 대기.
**사용자 결정(12-09 오후)**: ① 시험 제조 제외 = 불소성 6제품의 시험 원료 배합 6개(MY-G10R 2T · MY-G8 28T1 · MY-H29 26T3 · MY-H31 50T2 · MY-H44 27CT · MY-H54 4BT) — DBH-4-2L 배합은 넣지 않음 ② **DBH-4-2L 을 config.products 에서 뺌**(48 → 47) ③ 그 밖 「바인더 없음」 배합(PN_CB8030 · PN_HMP-P-1 · PN_HV · 1001576 · 바인더 칸 없음 등)도 **분석에서 뺌**. 대상 Dataset 18행(시험 14 + 그 밖 4: 240115P0033 M-26F 「32 | 37」 · 240304P0024 M-26G 「11 | 23」 · 240826P0051 M-25J 「1 | 10」 · 261022P0001 MY-G9 「18 | 24A」 — 4개 모두 바인더 없음 배합 + 일반 배합이 함께 적힘). 모델 대상 0행. 17행 MINIMAL · 판정 미상, 261022P0001 만 PARTIAL · 부피비중 적합 · 1c 이액형.
→ 사용자 결정: 섞인 7로트도 (가) 로트째 제외 · 제외 방식 = 행 보존 + 통계제외 Y + 새 칸 「분석제외_사유」(Dataset 열 추가 승인).
**12-09 반영(커밋 안 함 · 시험 config 만)**: `core/mix_binder.py`(새 — 원본 응답 해시 대조 `check_raw` · 표 `load_table` · 판정 `classify`) · `build_lot_dataset`(MIX 표 · 통계제외/분석제외_사유) · `verify_lot_dataset._check_mix_binder`(원본 응답 독립 풀기) · `run_pipeline` db-source-check 에 mix_history. 시험 config: products 47(DBH-4-2L 뺌) · `mix_binder.raw_dir` · `retired_source_patterns` = 배합-바인더 엑셀.
**12-09 10:46 대조 run 3차 = 완료 · 전체 검증 PASS** — `outputs/run_20261209_104622`(39 PASS + 3 SKIP · 20분) · current.txt 그대로 · 감시 예약 지움. Dataset 6,706 · 통계제외 18(시험 제조 14 · 그 밖 바인더 4). 바인더 빈칸 0 — 일액형 3,807 · 이액형 2,761 · 혼재 94 · 미상 21 · 미매핑 6(제품 빈칸 4 · MY-G6 22). 모델 대상 바인더 = 엑셀 run 과 거의 같음(일액형 1,788 → 1,810 · 이액형 313 → 315). 확장창 R² 엑셀 → DB: 소지비중 0.172 → 0.273 · 부피비중 −0.049 → 0.045 · 기공률 0.334 → 0.346 · 압축강도 −0.030 → 0.022 · 학습 610 → 628. 조기경보 recall@30% 0.391 → 0.397. **결과 보고 · B3(run 교체) 승인 대기**.
**12-09 사용자 요청 — 배합 · 바인더 혼재 로트 조사(읽기만)**: 통계 대상 6,679행 중 배합 여러 개 329(모델 대상 115) · 바인더 혼재 94(모델 대상 31).
- 배합 여러 개: G3 시료 단위로 보면 209로트는 로트 안에서 배합이 시간 순서로 한 번 바뀜(앞 배합 시료가 모두 뒤 배합보다 먼저), 120로트는 섞임. 최다 배합 시료 비율 중앙 0.79(≥0.9 82로트).
- 바인더 혼재: 1c 판정 33은 범위 안 · 배치마다 한 바인더(90/93 배치 단위 판정) → 실제로 두 바인더 배치가 한 로트에 섞임. 배합매핑 61 중 60은 1c 가 (가-1) 범위 밖에 있음 — 그 1c 로 보면 일액형만 24 · 이액형만 15 · 둘 다 21.
제안 보고 중(통일 근거 · 방법).
→ **사용자 결정(12-09)**: ① 바인더 39로트(배합매핑인데 1c 가 (가-1) 범위 밖에 있음 — 일액형만 24 · 이액형만 15)는 **1c 로 정함**(바인더 판정에 한해 1c 범위 밖까지 봄) ② 실제 혼재 로트는 **「혼재」 그대로**(이액형_배치비율로 봄, 대표 바인더 칸 안 만듦) ③ 배합 여러 개 로트는 **그대로**(시료 단위 분석은 따로 승인).
- 제품별 혼재(통계 대상): 27제품에 있음 — 배합 여러 개 329(M-25FR 92 · MY-G10R 35 · MY-H54 31 · MY-H53 23 · M-25F 20 · M-24 19 …) · 바인더 혼재 94(M-25FR 26 · M-25F 9 · M-26F 7 …). 비율 높은 제품: MY-H53 13.5% · MY-H54 12.6% · MY-G10R 11.5%. 20제품은 혼재 없음.
- 한 로트번호에 제품 둘: 6로트(240507P0017 M-25FR/M-25R · 240610P0023 M-25FR/MY-H53 · 240930P0004 M-25F/M-25FR · 260713P0004 MY-H3/MY-H53 · 260713P0015 M-24/M-25FR · 260819P0003 MY-G10R/MY-H51) — 대부분 한쪽은 G3 만 · 다른 쪽은 G4 만(입력 차이로 보임). 보고 · 확인 대기.
→ **사용자 결정(12-09)**: 세 결정은 **모든 제품에 적용** · 두 제품 6로트는 (가) 지금처럼 따로 두고 목록만 기록.
반영(커밋 안 함): `db_source` 에 키 `material_usage_binder`(1c 전체 — 혼련시작 있는 모든 줄) · `material_usage_pipeline.read_batches(key=)` · 바인더 실투입 판정만 그 범위로(원료 비율 등은 (가-1) 그대로) · `verify_lot_dataset` 바인더 재현도 같은 범위. 시험 config `db_sources.material_usage_binder`. 시험 집계: 바인더 판정 로트 2,466 → 7,532 · 원료비율 로트 2,618 그대로.
**12-09 12:45 대조 run 4차 시작**(PID 6444 · 감시 예약 걸림 · `--no-current`).
**→ 4차 = 완료 · 전체 검증 PASS** — `outputs/run_20261209_124506`(39 PASS + 3 SKIP) · current.txt 그대로 · 감시 예약은 완료 판정 뒤 지워짐(13:15 회차). 바인더 근거 실투입(1c) 2,437 → **6,364** · 배합매핑 4,242 → 315. 통계 대상 바인더: 일액형 3,907 · 이액형 2,629 · 혼재 130 · 미상 13 · 미매핑 0. 모델 대상: 일액형 1,800 · 이액형 307 · 혼재 50 · 미상 5. R² 소지비중 0.279 · 부피비중 0.046 · 기공률 0.350 · 압축강도 0.023 · 학습 628. 경보 recall@30% 0.397.
- 3차 → 4차 바뀐 행: 이액형 → 일액형 114(M-25F 112 — **배합 「96」**: 별칭 96 → 9 가 M-25FR 오타 규칙인데 M-25F 에도 적용돼 배합매핑이 M-25F 「9」(이액형)로 읽음. M-25F 에는 배합 96(일액형 KRM-328 3.5)이 실제로 있고 1c 실투입도 일액형 → 1c 가 바로잡음) · 혼재 → 일 · 이 39(계획대로) · 일 · 이 → 혼재 73(1c 로 보니 실제 두 바인더 배치가 섞임 — 이액형 배치비율 중앙 27%, ≤5% 17 · ≥95% 10).
- ⚠ 남은 것: 별칭 96 → 9 를 M-25FR 에만 적용하도록 고칠지(배합매핑 M-25F 96 1행이 아직 이액형) — 사용자 확인. DB 에서 한 배치(같은 설비 · 혼련시작 · 총중량)가 Pallet 두 개로 나뉜 곳 121배치(엑셀은 머리행 하나 = 한 배치). 결정 (가) 열쇠(설비 · Pallet · 혼련시작)로는 조각 둘이 돼 기존 쪼개진 배치 병합 규칙에 걸림(병합 24 → 99) · 로트 6개 합계비율 90% 밑 → verify_material_usage 「합계비율 구간」 FAIL. Pallet 을 빼고 (설비 · 혼련시작)으로 묶으면 121배치 모두 90~110%. 성형 Lot 이 두 Pallet 에서 다른 배치 21.
**최종 완료 후 지울 파일(마지막에 다시 승인받고 지움 — 그 전엔 지우지 않음)**:
1 `raw/qm/product_inspect/`(= `product_inspect_allprod_20261207/` 와 파일 모두 같음 확인) · 2 `outputs/_drm_probe/`(DRM 시험 파일) · ~~3 · 4 · 5~~ 12-09 지움(디스크 정리 — 위 「★」 절).

## 이전 중단점 (2026-12-08 · B 시작 전, 기록용)

**공장 공정 원본 직접 조회 수집 끝(품질관리 3 · MES 3화면, 2023-01 ~ 2026-12) · 제품검사는 파이프라인 연결까지 끝(S3)**(LOG 74 · 75 · 76절).
현재 run **`outputs/run_20261207_165721`** — 41단계 39 PASS + 2 SKIP · Dataset **7,104 × 256**. 대시보드는 이 run 을 본다. 이전 run `run_20261201_172656` 은 비교용으로 남김.
- **범위**: 불소성 전 재질만. config.products **48**(12-07 17재질 지움). CM-1 · MAC-5 · MS-10 · MY-H43 넣지 않음. 모델은 M-25FR · MY-H53.
- **S3 결정**: 범위 (가-1) M-25FR · MY-H53 2023-07-07~ · 그 밖 재질 2026-01-01~ · 겹친 시료는 DB(서버) 값 · 추가 3칸(대차번호 · 성형 조건 · 재검사).
  ㉠ 제품 빈칸 445로트 그대로(보고 때 제품 있는 로트 6,659 로 따로 적음) · ㉡ 연속추정 26시료 미연결 그대로(전 재질 한 파일이라 묶음이 끊김).

### 원본 화면별 상태 (설비 = B7 · 1c 는 B6 · B7 혼련기)
| 원본 | 수집 · 검증 | 파이프라인 입력 |
|---|---|---|
| G4 제품검사(품질관리 · 불소성) | 끝 34,384행 · 누락 0 | **DB 로 바꿈(S3)** |
| G3 성형 검사실적(품질관리 · 불소성) | 끝 165,410행 · 누락 0 | 엑셀(다음 차례) |
| 혼련 입도 1b(품질관리 · 불소성) | 끝 25,505행 · 실제 누락 0 | 엑셀 |
| 원료 입고 CFMG/H/R(품질관리 · P100) | 끝 11,373 Lot · 누락 0 | 엑셀 |
| G2 성형 모니터링(MES · B7 #1~#4) | 끝 4,248,293행 · 누락 0 | 엑셀 |
| 1c 사용자재(MES · 7대) | 끝 1,461,427행 · 서버에서 사라진 5 Pallet(283줄) — **서버 값 기준(사용자 결정)** | 엑셀 |
| 건조로(MES · B7) | 끝 34,352행 · 누락 0 · 값 차이 0 | 엑셀 |
- 코드 `analysis_pipeline/collect/collect_qm_screen.py <화면>` · 원본 `raw/qm/<화면>/`(커밋됨) · DB `data/qm_<화면>.db`(커밋 안 함 — 원본에서 다시 지음).
- 받지 못한 것: 제품검사 2024-10-15 MY-G10R · 2023-01-02 M-25G(서버 ORA-01427).

### 다음 할 일(승인됨 — 순서: 다른 공정을 하나씩 → S4)
1. **다른 공정을 하나씩 파이프라인 입력으로 DB 화** — S3 와 같은 방식(화면마다 설계 → 실행 → 현재 run 과 비교 보고 → 승인 뒤 run 교체 · 커밋). 권장 순서: G3 성형검사 → 1b 입도 → 원료 입고 → G2 성형 모니터링 → 1c(+G1 혼련 조건) → 건조로.
2. **대시보드 기간을 2023-01 로 넓히기 전에 필요한 것**(LOG 76): ① G1 혼련 조건 2023 ~ 2026-08 을 1c 에서 지을 수 있는지(옛 혼련 엑셀과 대조) ② 배합-바인더 대응표 출처 · 2023 상반기 배합 ③ 날씨 2023-01 ~ 07(기상청 CSV — 사용자 다운로드).
3. 그 뒤 **S4 매일 1회 수집**(승인 요청) · **대시보드 기본 기간 2023-01~**(다른 공정 다 반영 뒤).
- 정리 대기(사용자 확인 뒤 지움): `raw/qm/product_inspect/`(전 재질 원래 폴더) · `outputs/_drm_probe/` · `data/qm_mes_knead_usage_badkey_20261207.db` · `data/qm_mes_knead_usage_before_dupfix_20261208.db` · 이전 run.

### ⚠ 실행 · 운영
- 파이프라인은 watchdog(`%TEMP%\liq\wd\watchdog.ps1`)로 띄우고 `Futurem_Stage1_Watchdog`(10분)로 감시. FAIL 이면 멈추고 알림. 실패 run 을 단계부터 잇는 옵션 `run_pipeline.py --run-dir <run> --resume-group2-verify`(watchdog 은 `state.json` 의 `resume_args`).
- **run 을 바꾸면 대시보드 서버를 다시 띄운다** — Dataset 은 current.txt 시각으로 다시 읽지만 실행 기록 · 모델 · 조기경보 · 규격은 서버를 띄울 때 한 번만 읽는다(12-07 확인 · 코드 고치기는 미정). PID 확인 뒤 그 PID 로만 끄고 `schtasks /Run /TN Futurem_Dashboard`.
- 프로세스 종료는 **PID 를 확인한 뒤 PID 로만**(12-07 사용자 지시 — 이름으로 일괄 종료 금지).
- 품질관리 · MES 직접 조회는 EP 세션을 쓴다 — 끊기면 `ep-login`. 같은 계정으로 화면을 써도 수집 세션은 안 끊긴다(12-07 확인).
- 수집을 다시 돌릴 때(기간 늘림 · 매일 수집): `python -X utf8 -m analysis_pipeline.collect.collect_qm_screen <화면> --years <연도…>` — `progress.json` 의 끝난 달은 건너뛴다(다시 받으려면 그 달을 지운다).
  오래 걸리는 MES 는 Claude Code 와 따로 띄운다(`%TEMP%\liq\wd\mes_chain_launch.ps1` 꼴). **두 번 띄우지 않는다**(같은 DB 에 둘이 쓰게 됨) — netstat 연결의 PID 로 먼저 확인.
  감시는 「새 줄」만 보고, 만료되면 바로 다시 건다(12-07 밤 만료된 사이 멈춰 알림이 늦었다).
- 받지 못한 날: 2024-10-15 MY-G10R · 2023-01-02 M-25G(서버 ORA-01427 — 서버 담당 부서에 알릴 거리).

## 이전 중단점 (2026-12-04 — QM 수집 전, 기록용)

**「제품검사 조회 + 규격 일원화」 ③단계 A~D 완료**(A · B LOG 57절, 새 데이터 LOG 58절, C · D LOG 59절). 다음 작업은 사용자 지시를 받는다.
각 단계가 끝나면 결과를 보고하고 **다음 단계 진행 여부를 사용자에게 확인받는다**(사용자 지시). 확인이 필요한 결정은 임의로 정하지 않고 묻는다.

### 현재 상태
- 현재 run `outputs/run_20261201_172656` — 40단계 38 PASS + 2 SKIP. Dataset **7,083 × 256**. 대시보드는 이 run 을 본다.
- C · D 와 12-01~03 화면 · 문서 변경은 **b891f0c 에 커밋됨**(12-04). 분석 산출물 두 폴더는 **코드 · json · png 만 커밋**(12-04 사용자 결정 (가)) — DRM 이 다시 걸린 4개(`analysis_20261201_bulk_density/` 의 보고서 .docx · 상관분석 .xlsx · `monthly.csv` · `bom_combo.csv`)는 빼 둠(스크립트로 다시 만들 수 있음, 보고서는 `make_report.js`). 커밋하지 않는 것: DRM 걸린 파일 · 원본 데이터(xlsx · csv) · `logs/`. 커밋 전 매번 DRMONE 확인.

- **품질 Trend 「그래프 그리기」 버튼 · 사이드바 기간 기본 2026-01-01~ · 기본 지표 변경**(12-01 저녁, LOG 60절) · **사이드바 제품 칸 「제품 (로트 수)」 많은 순**(LOG 61절) · **기간 초기화 고침 · 월 눈금선 · 클릭 기준선 5개**(LOG 62절) · **극단값 그래프에서만 빼기(3×IQR)**(LOG 63절) · **제품 칸이 비던 버그 고침**(LOG 64절) · **범례 개수 표시**(LOG 65절) · **그래프 2 기본 = 압축강도 · 부피비중 · 기공률**(LOG 66절) · **점 툴팁 복구**(LOG 67절) · **상관분석: M-25FR 부피비중 하락**(LOG 68절 · 워드 보고서 포함, 산출물 `outputs/analysis_20261201_bulk_density/`) · **M-25G Al2O3 MES 220 vs 대시보드 79 원인**(LOG 69 — 누락 아님) · **B6 #2 Al2O3 상승 분석**(LOG 70~73, 산출물 `outputs/analysis_20261203_b6_al2o3/`) — 코드 · 문서는 b891f0c, 분석 산출물(DRM 4개 제외)은 12-04 커밋

### 다음 할 일
- 사용자 지시 대기. 후보(승인 필요): 아래 「남은 사용자 확인 · 기록 사항」.
- **사용자 답 대기(12-01~03 분석)**: ① M-25FR 부피비중 하락 — 12-09 재검증 · 공장 질문지 작성(LOG 77). 바인더 · 측정 방법 변경 없음(사용자 답), 파연와 「건조 전」 고침. **공장 답 대기**(질문지 A ~ E) — 답이 오면 보고서 해석(차례로 바뀐 변경 · CRM96 착시)을 고칠지 묻는다 ② B6 #2 Al2O3 — 8월 말 ~ 10월 금속 Al(TAL_P) 실제 계량 · 입고 Lot · 공장 「AL 성분 테스트」(11-06) 결론 · 설비 정비 이력 (LOG 71 · 73).
- **조기경보 아이디어(LOG 72, 미구현)**: 시료 성분 주간 SPC(+3σ · 주평균 · 연속 8점) — B6 M-25FR 은 09-14 에 잡혔을 것(규격 판정보다 3주 빠름). 구현하려면 승인 · 이동 기준선 설계 필요.

### 이번 세션 확정 결정 (2026-11-30 ~ 12-01)
- 로트 연결: 생산 LotNo(P형) → 비고 로트번호 → 비고 의뢰번호 → **연속추정**(같은 파일 · 같은 자재코드 연속 묶음 · 알려진 로트 1개 · **같은 날**) → 그 밖 미연결(날짜로만 그래프 · 통계). S형 LotNo 는 로트 제외
- **사내 판정**(`판정_*`) = 연결 시료 전체 최악값 — 주 분석 · 조기경보 · 모델. **고객사 판정**(`고객판정_*`) = LotNo 칸 시료 · TEST 제외 · 재검사는 1차 부적합 뒤 의뢰 — Lot 조회에만
- 대시보드 판정 = Dataset 판정 열(화면에서 다시 판정 안 함). quality_specs 새 재질 32종은 **지우지 않는다**(지우면 기준 규격을 물려받음)
- **입도 판정 = MES 규격 행**(입도 All 위 행). 겹침은 입도만 새 파일 우선, 그 밖은 커밋본 우선(값 차이 0)
- 품질 예측 모델 = **참고용**(관리자 메뉴 · 안내 문구) — 검증은 유지
- 접속: EP 로그인하면 승인 없이 열람 · 차단 유지 · 이 PC 접속 로그인 없음 · 주간(월요일)/월별 통계 · 시험 기록은 `logs/dashboard_access_test.log`
- 품질 Trend: 10만 점 초과 칸 집계 · 「모든 점 그리기」 50만까지 · 툴팁에서 의뢰번호 · 원본파일 · 엑셀행 제외

- **공장 근거(12-01 저녁 사용자 확인)**: ① 성형 모니터링(G2)과 연결되는 로트는 **모두 B7**(현재 G2 는 B7 만 수집 — 다른 공장 G2 가 들어오면 사용자가 알려 준다) ② `4_검사_B7_All_*` · 커밋본 `4_검사_B7_*` 는 이름이 B7 이어도 B5 · B6 · B1 시료가 섞여 있다 — 파일 이름으로 공장을 정하지 않는다 ③ 1c 혼련 사용자재 로트와 맞아도 혼련물이 다른 공장 성형기로 갈 수 있다 — 혼련 연결로 공장을 정하지 않는다.
  기록만: G2 연결인데 Dataset 공장 칸이 빈 로트 **13개**(규칙상 B7) — 고치지 않음(사용자 「기록해둬」).
- **C단계 범위(12-01 저녁 사용자 지시)**: 제품검사 조회 표 · CSV 에 「고객제출」 열만 붙임(완료, 화면 시험 10조합 오류 0). 연결근거 열 · 필터는 붙이지 않음. 「시료 통계」는 제품검사 조회 안 탭(「시료 조회」 · 「시료 통계」)으로 — 구현(나누는 기준: 연결 여부 · 채취 부위 · 검사유형 · 공장). 「공장 미상 시료 포함」 체크 = 넣고 **기본 꺼짐**(사용자 (가)) — 구현. 꺼짐일 때 빠진 미상 건수 · 이탈 건수 안내. 시험: 제품검사 조회 10조합 + 체크 켬/끔 × 기준 4 × 재질 2 = 16조합 오류 0.

### 남은 사용자 확인 · 기록 사항
- **`4_검사_M-25G_260101261122.xlsx`(12-03 수령, DRM · 추출본만 있음)는 따로 반영하지 않는다** — 다음 전 재질 검사 All 업데이트 때 함께(사용자 결정, LOG 69). 기존 All 은 의뢰번호 261119142 까지만 있다(11-20 이후분 미수령)
- M-25FR · B7 잔바리 시료 이탈시료율 59.1 %(22시료) — 기록만(표본 작음, LOG 59)
- 2023-08~2026-07 검사 All 추가 수령 예정 — 받으면 커밋본 미연결 시료(대부분)가 정식 연결될 수 있다
- 입도 검사 건수 2026-07 부터 약 1/5 — 기록만(원인 미확인)
- MY-H53 입도 quality_specs 규격(2.80mm 10~18)이 MES(14~24)와 다름 — 기록만(판정은 MES)
- 형상 대응표에 없는 재질(M-27SB · MY-G6LD · M-25FS) — 규격 미확정, 「확인 필요」로 둠
- 조기경보 단일 홀드아웃 PR-AUC 0.19 원인 분석(모델 — 승인 범위 밖)

### ⚠ 주의 (실행)
- 파이프라인은 `%TEMP%\liq\wd\watchdog.ps1` 로 띄우고 작업 스케줄러 `Futurem_Stage1_Watchdog`(10분)로 감시한다. **중단이면 다시 시작, 검증 FAIL · 오류면 멈추고 알린다**(12-01 사용자 지시 — 문제가 생기면 확인받고 재개). 한 번 실행 약 60분(데이터 증가).
- **대시보드 서버(8502)가 세션 종료 때 함께 꺼진다**(종료 코드 -1073741510, 3번). 감시 `Futurem_Dashboard_Watch`가 **10분마다**(2026-12-01 밤 20분 → 10분, 사용자 부재 대비 요청) 응답을 보고 꺼졌으면 다시 띄운다 — 끝 날짜 없음 · 배터리여도 실행 · 놓친 실행은 곧바로 실행 · 한 번 5분 제한 · 겹치면 새 실행 무시. 강제로 끈 뒤 감시를 돌려 약 40초 만에 다시 뜨는 것 확인(LAN 주소 200). PC 절전은 AC · DC 모두 꺼짐(0). 단 **로그온 상태에서만 돈다**(Interactive) — 로그오프 · 재부팅 뒤 로그온 전에는 둘 다 돌지 않는다. 기록 `%TEMP%\liq\wd\dash_watch.log`. 바로 필요하면 `schtasks /Run /TN Futurem_Dashboard`.
- 새 원본은 DRM 이라 `analysis_pipeline/drm_extract.ps1` 로 추출한다. **추출본이 원본보다 오래되면 쓰지 않는다** — 파일을 다시 받으면 다시 추출.
- 받은 파일에 다른 조회 결과 · 클립보드 내용이 섞인 적이 있다(12-01 두 번). 추출 뒤 작업일자 · 첫 칸 이상 행을 확인한다.
- 화면 시험 도구는 `DASH_ACCESS_LOG=off` 로 접속 기록을 남기지 않는다.
- run 폴더를 지우기 전에 `manifest.json` · `current.txt` 를 확인한다. WMI(`Get-CimInstance`)는 수 분씩 멈춘다 — `ps -W` · `taskkill` 을 쓴다.

## 이전 중단점 (2026-12-01 낮 — 새 데이터 반영 전, 기록용)

**진행 중 작업: 2026-01~ 새 데이터 반영(사용자가 폴더에 넣는 중).** 「제품검사 조회 + 규격 일원화」 ③단계는 A · B 완료 · 커밋됨, C · D 남음(데이터 반영 뒤). 상세 LOG 57절.
각 단계가 끝나면 결과를 보고하고 **다음 단계 진행 여부를 사용자에게 확인받는다**(사용자 지시). 확인이 필요한 결정은 임의로 정하지 않고 묻는다.

### 다음 순서 (사용자 결정 2026-12-01 — 데이터 업데이트 먼저, C단계는 그 뒤)
1. **새 파일 확인 · 보고** — 그룹 · 기간 · DRM 상태 · 양식(기존 변환기 `core/g4_all` · `g2_all` · `material_all` · `knead_from_usage` 와 맞는지)
2. **겹침 규칙 확인(사용자에게 묻는다)** — 2026-01~07 은 커밋본과 겹친다. 승인된 규칙 = 측정값은 커밋본 값 · 규격은 MES 규격 행(검사 All). 새 파일 우선인지 확인
3. DRM 추출(`analysis_pipeline/drm_extract.ps1`) → config → 파이프라인 재실행(watchdog) → 이전 run 대비 보고(연결률 · 미연결 · 사내/고객 판정 · 모델 · 조기경보)
4. **C단계(제품검사 화면 보완)** — 「고객제출」 · 연결근거 열 · 필터 / 「공장 미상 시료 포함」 체크(기본 켜짐) / 「시료 통계」 탭(연결 여부 · 부위(비고: 가동 · 비가동 · 중간 · 잔바리) · 검사유형)
5. **D단계** — 화면 시험 120조합 · LOG · HANDOFF · CODE_STATUS 정리

### 사용자 확정 결정 (2026-11-30 ~ 12-01, ③단계)
- **로트 연결 규칙**: ① 생산 LotNo 칸(P형) ② 비고 로트번호 ③ 비고 의뢰번호 ④ **연속추정** — 같은 파일 · 같은 자재코드가 끊기지 않는 묶음 안에 알려진 로트 1개 + **같은 날**(채취일 달력 날짜)만(`core/lot_infer.py`, 시험 정답률 99.41%). 그 밖은 미연결(날짜로만 그래프 · 시료 통계에 표시)
- **S형 LotNo(260722S0013 등)는 로트에서 제외**(비고로도 잇지 않음)
- **사내 판정 = 주 분석**(`판정_<항목>`): 로트에 연결된 시료 전체(고객제출 · TEST · 비고 · 연속추정 · 잔바리 · 1차 부적합 포함) 최악값. 조기경보 · 모델도 이것
- **고객사 판정**(`고객판정_<항목>` · `_종합` · `_근거의뢰` · `_재검사`): 생산 LotNo 칸 시료 중 TEST · 실로 TEST 제외. 1차 부적합 뒤 재검사가 있으면 그 뒤 의뢰만, 재검사가 아닌 여러 의뢰(집중 분석)는 최악값. Lot 조회에만 표시
- 대시보드 판정 = Dataset 판정 열(화면에서 다시 판정하지 않음). 제품 전체 보기 수치 교정(80.4 → 87.9 %)은 맞는 값으로 둠
- **quality_specs 새 재질 32종은 삭제하지 않고 둔다**(B-4 (나)) — 지우면 기준(M-25FR) 규격을 물려받아 소지비중 · 입도가 잘못 판정된다
- 대시보드 서버 자동 재시작 감시는 붙이지 않음 — 꺼져 있으면 `schtasks /Run /TN Futurem_Dashboard`

## 이전 중단점 (2026-11-30 — ③단계 A · B 로 완료, 기록용)

**진행 중 작업: 「제품검사 조회 + 규격 일원화」 ③단계(화면) — ①② 완료 · 커밋됨, ③ 미착수.** 상세 LOG 54~56절.
각 단계가 끝나면 결과를 보고하고 **다음 단계 진행 여부를 사용자에게 확인받는다**(사용자 지시). 확인이 필요한 결정은 임의로 정하지 않고 묻는다.

### ③단계 할 일 (승인됨 — 설계는 LOG 56절)
1. **「제품검사 조회」 메뉴 신설** — 일반 사용자 메뉴 5개: 대시보드 · Lot 조회 · **제품검사 조회** · 통계 분석 · 불량 원인 분석 (관리자는 + 6개 + 관리자).
   시료 목록 표(MES 「제품 검사실적조회」 처럼) · 사이드바 공통 필터(제품 · 공장 · 기간) + 「규격 이탈만 · 로트 미연결만 · 불합격만」 · 이탈 칸 빨간 글자 · 미연결 행 표시 · 요약 · CSV.
   원천 = run 의 `product_inspection/product_inspection.json`(시료 16,046 · 규격 이력표 `spec_history`).
2. **품질 Trend 「점 · 제품검사 1시료」 단위** — 물성 · 열간곡강도 · 화학 8종 · 가로축 채취일 · 로트 미연결 시료는 속 빈 점.
   **「규격선 표시」 체크(기본 꺼짐)** — 재질 1개 선택일 때만, 하한 · 상한 빨간 점선, 이탈 점 빨강, 기간 중 규격이 바뀌면 계단선(규격 이력표). 다른 단위(로트 · 벽돌 1매)에도 같은 체크.
3. **대시보드 판정 17곳 → Dataset 판정 열**(`판정_<항목>` · `규격_<항목>_하한/상한/출처`, `core/lot_specs.py`). `spec_verdict`·`spec_verdict_worst` 호출 자리(streamlit_app.py). 규격 표시 문구도 이 열로.
4. **quality_specs.json 의 by_product 새 재질 32종 삭제**(일원화 마무리 — 3번 뒤에). M-25FR · MY-H53 의 소지비중 · 입도는 남긴다.
5. **화면 시험** `%TEMP%\liq\s0\apptest.py`(메뉴 × 재질·공장 10조합, 지금 110 → 메뉴 12 × 10 = 120). 처음 화면만 연다.

### 사용자 확정 결정 (2026-11-25 ~ 30, 이번 작업)
- 분석 대상 전 재질(65종 코드 규칙 config) · MY-H53R 통계 포함 · `model_products = [M-25FR, MY-H53]` 고정
- 새 원본은 DRM 해제 없이 Excel 읽기 전용 추출(`outputs/_drm_extract/*.json`) — 기존 27개는 git 커밋본
- 공장 온·습도 = **기상청만**(성형 시각 → G3 채취일시). 검사 파일 기록 온·습도 안 씀(Dataset 에서 삭제)
- 혼련 조건 2026-09~ = 1c B7 머리행(B6 미수집) · CFMR · CFMH 정식 원료(시험원료 CFMI 만) · 실투입 원료 물성 · 사용자재 변수 Dataset 반영
- 「충진깊이/성형치수」 = MES 충진비율 — 보존 + 「계산값 일치」 검증만, 상대충진은 계산
- **제품검사 규격 = MES 규격 행 일원화** · 규격 행 없는 커밋본 시료만 quality_specs(임시) · 소지비중 · 입도 = quality_specs
- 새 재질 규격 F.C 제외(기록만) · 소지비중 · 입도 미확정 · B5 13종 · 기간 밖 16종 미확정
- 대시보드 메뉴: 일반 사용자 4개(→ ③에서 5개) · 관리자 전체

### 사용자에게 남은 결정 · 할 일 (③ 뒤)
- **2023-08~2026-07 검사 All 추가 수령 예정**(사용자) — 받으면 같은 규칙(커밋본 겹침 = 커밋본 값, 규격 = MES 규격 행)으로 넣는다(승인됨). quality_specs(임시) 근거가 사라지고 규격 미확정 16종이 풀릴 수 있다
- **2단계(입도 All 4개, `sources_new.knead_psd`)** — 미착수. 54열 2행=1검사 양식이라 변환기 필요
- 조기경보 단일 홀드아웃 PR-AUC 0.355 → 0.190 원인 분석 여부(모델 — 승인 범위 밖)
- 로트 미연결 제품검사 16시료(M-25G: 의뢰번호 261006134 · 261019043 못 찾음 8 · 비고 단서 없음 8) — MES 확인 또는 과거 All 수령 뒤 재연결

### ⚠ 주의 (실행)
- **파이프라인은 Claude Code 와 분리해 돌린다**: `%TEMP%\liq\wd\watchdog.ps1`(저장소 밖) 를 한 번 실행하면 `Start-Process` 로 띄우고, 작업 스케줄러 `Futurem_Stage1_Watchdog`(10분) 이 감시한다.
  완료 → 예약 자동 삭제 · **FAIL → `fail_report_<시각>.txt` + 화면 알림 + 재시작(최대 4회, 실패 run 폴더는 남김)** · 멈춤(로그 25분 그대로) → 재시작. 로그 `%TEMP%\liq\wd\run.log`(재시작 때 `run_<시각>.log` 로 보존).
  Claude Code 백그라운드로 돌리면 세션이 다시 시작될 때 같이 꺼진다(11-25 두 번). 한 번 실행 약 25분.
- **run 폴더를 지우기 전에** `manifest.json` · 로그 「완료. 결과:」 를 확인한다(11-25 끝난 run 을 지운 사고).
- 이 PC 의 **WMI(`Get-CimInstance`)가 수 분씩 멈춘다** — 프로세스 확인은 `ps -W` · `taskkill` 을 쓴다. `platform.platform()` 도 WMI 를 불러 고쳐 두었다.
- 대화가 매우 길면 Claude Code 가 비정상 종료되고 메모리가 바닥났다(11-25). 큰 덤프는 저장소 밖에 두고 지운다.
- 대시보드 코드는 저장하면 다음 접속 · 새로 고침에 반영(서버 재시작 불필요). 꺼져 있으면 `schtasks /Run /TN Futurem_Dashboard`.

## 현재 작업 위치

**Step 0~4 + 대시보드 9개 화면 + E·P·C·D + 제품 화학·품질 규격 + 혼련 추가 변수 + B7 혼련 4믹서 + 배합-바인더 유형 + 모델 개선(B-1·B-2) + 조기 경보 + POC 1차 마무리 + MY-H53 제품 추가 + 공장 구분(B5·B6·B7) + 혼련물 대기시간 산출물 + 원료 물성 feature + 조정품 제외 + 규격 판정 MES 교정 + 샘플 단위 연계 + 후공정 검사 원본 교체 + 혼련 사용 자재 연계 + 원료 시간창 교정 + CFMG 입도 정정 + 조건 관리범위 감시 화면 완료 (2026-10-28).**

현재 run `outputs/run_20261201_172656` (40단계, 38 PASS + 2 SKIP, 전체 검증 PASS — 2026-12-01 저녁 기준, Dataset 7,083 × 256). 원본 = git 커밋본 27개(해시 일치) + 새 MES 다운로드 50개(DRM 추출본, 셀 값 해시 manifest).
대시보드 메뉴 일반 4 · 관리자 11. 통합 Dataset **7,070 × 245열**(재질 64 · B7 3,341 · B6 2,058 · B5 1,652), COMPLETE 1,016 / PARTIAL 1,561 / MINIMAL 4,493.
(이전: 2,012 × 147 — 2026-11-24)
**최종물성 커버리지 99.6%** (2,001/2,010) — 10-21 후공정 검사 원본 교체로 40.3% 에서 올랐다.

> **작업 환경이 바뀌었다.** 경로는 `D:\GitHub\futurem_project`(2026-12-08 C → D 이전, 이전 경로 `C:\Users\POSCOFUTUREM\Documents\GitHub\futurem_project`),
> 실행은 프로젝트 `.venv` 의 python 이다 (구 codex-runtime python 아님).
> `PYTHONIOENCODING=utf-8 .venv\Scripts\python.exe run_pipeline.py ...`
> 사내 Fasoo DRM 이 원본 Excel 을 수시로 다시 잠근다 — 작업 전 DRM 상태를 확인하고,
> 잠겨 있으면 사용자에게 해제를 요청한다. DRM 파일은 커밋하지 않는다(CLAUDE.md).

### 2026-10-21 — 후공정 검사 원본 교체 + 로트 복구 (라벨 커버리지 40% → 99.6%)

사용자가 "기존 검사 데이터에 누락이 있어" 전 공장·전 기간 후공정 검사 2개 파일을 추가했다
(`4_검사_B7_M-25FR.xlsx` 11,476행 · `4_검사_B7_MY-H53.xlsx` 2,064행).

- **원본 교체**: 신규 2개가 기존 5개의 99.9% 를 포함하는 상위집합(교집합 1,640 · 신규에만
  11,900 · 기존에만 2). glob 이 7개를 모두 잡아 1,640건이 중복되므로 기존 5개를
  `_archive_g4/` 로 옮겼다 — 기존에만 있는 2건(2026-03-03, 신규 조회 기간 밖)을 잃지 않고
  이관 회귀 대조에도 쓴다. **삭제가 아니라 이동이다.**
- **B5·B6 가 들어왔다**: 신규 파일 성형설비 분포 B6 1,934 · B7 1,710 · B5 552.
  어제 진단한 병목(최종물성 미보유 1,160행의 원인이 B5·B6 데이터 미확보)이 해소됐다.
- **생산 LotNo 공백 행 복구**: 신규 파일은 LotNo 공백이 66~83% 다. 같은 로트의 추가 항목
  검사(열간곡강도·성분)가 LotNo 없이 기록되고 비고에 출처가 적혀 있다. 비고 형식 3가지 —
  로트번호 직접 **6,252건** / 하이픈 의뢰번호(`230731-011` → `230731011`, 사용자 추론)
  **624건** / 작업 메모(`'가동'`·`'잔바리 #1'`) 2,400건·공백 14건은 복구 불가.
  유효 행 1,642 → **11,088**. `lot_source` 로 출처를 남기고(원본/비고_로트번호/비고_의뢰번호/
  확인필요) 집계에 `로트복구행수` 열을 더했다. 복구 불가 2,452건은 **확인필요로 남기고 건수만 센다**.
- `group4_feature_pipeline` 을 2패스로 — 1패스에서 의뢰번호→로트 매핑을 G4 자체와 G3
  `제품검사 의뢰번호` 에서 모으고, 2패스에서 복구한다. `schemas/group4.json` 에 `memo` 역할 추가.
- **검증 스크립트도 같은 규칙을 독립 구현**: 첫 재실행이 `dataset-verify` 에서 FAIL 했다
  (G4 Dataset합 11,088 / 원본 4,212). 데이터가 틀린 게 아니라 검증이 복구를 몰라서였다.
  `verify_lot_dataset` 은 의도적으로 독립 구현이라 본체 코드를 쓰지 않으므로 복구 규칙을
  독립으로 다시 적었다. 고친 뒤 16항목 전부 PASS — 복구된 6,876행이 올바른 로트에 붙었다.
- **효과**: 최종물성 커버리지 40.3% → **99.6%** · 제품화학 15.1% → **45.5%**(294→915) ·
  열간곡강도 11.7% → **38.4%**(228→771) · 샘플 단위 연계 1,562 → **3,814매** ·
  조기경보 불량 정의 40 → **273건**(13.6%). Dataset 1,947 → 2,012행(신규 65행은 성형 기록
  없이 검사만 있는 로트라 공장이 공백 66).
- **모델은 C-2 유지(공장 변수 제거)**: 사용자 결정으로 공장을 범주형에 넣었다가(C-3) 되돌렸다.
  되돌려 보니 **공장은 성능에 영향이 전혀 없었다** — C-3 와 C-2 수치가 소수점까지 같다.
  진짜 원인은 학습 표본 8개 추가(557→565)였고 기공률 +0.192 → +0.102, 압축강도
  +0.085 → −0.037(일반화 상실). **그 8개는 전부 규격 적합한 정상 로트이고 전체 분포 P5
  안쪽이라 제외하지 않는다**(CLAUDE.md 이상값 삭제 금지). 표본 1.4% 추가에 R² 가 47%
  흔들린다는 사실이 "회귀 예측은 현 데이터로 불가" 를 강화하는 증거다.
  공장을 뺀 이유는 성능이 아니라 근거다 — 학습 표본이 B7 99%(B6 는 G1연결 1.4%·G2연결 0%,
  B5 는 20.6%·0%)인 상태에서 공장 변수는 의미가 없다. **B5·B6 의 혼련·성형 데이터가 들어와
  표본에 실제로 포함되면 그때 실측으로 다시 판단한다.**
- 함께 고친 잠재 버그: `공장`·`성형기`를 숫자 변환 제외 목록에 넣었다. 문자열인데 목록에 없어
  `pd.to_numeric` 이 전부 NaN 으로 바꾸고 있었다(`성형기`는 10-07 추가 이후 줄곧).

### 2026-10-20 — 샘플 단위 연계 신설 (벽돌 1매 단위)

사용자가 ML 로드맵을 제시하며 "내화물은 혼합물이라 샘플 연계 신뢰도를 높여야 한다" 고 지적했고,
그 4단계(후공정 검사 벽돌이 어느 소지비중 벽돌인지)를 검증하다 **데이터에 이미 키가 있는 것을
발견했다**. G3 `제품검사 의뢰번호` 가 스키마에 없어 파이프라인이 읽지 않고 있었다.

```
연결 키 = G3 (제품검사 의뢰번호 + 차수) = G4 (의뢰번호 + 차수)   ← 벽돌 1매의 식별자
```

MES 검사항목 마스터의 `표본추출수 2 · 불량허용수 0` 과 일치한다 — 같은 2매를 성형검사에서
소지비중으로, 후공정에서 물성·화학으로 측정한다.

- **왜 필요한가** (소지비중 실측으로 분산 분해): 품질 변동의 **31~33% 가 로트 '안'** 에서
  생긴다(M-25FR 32.9% · MY-H53 30.8%). 로트 내 변동폭이 **규격폭과 같다**(중앙 100% ·
  P90 175~200%). **로트의 54~69% 가 한 로트 안에서 적합·이탈이 공존**한다. 즉 로트 평균을
  라벨로 쓰면 그 절반이 부정확하다 — ML 에서 라벨 노이즈 50% 는 학습을 막는다.
- 같은 의뢰(2매) 사이 차이: 소지비중 중앙 0.000 인데 **압축강도는 중앙 20 · 최대 198**.
  소지비중 2.97 동일한 2매가 433 vs 359 인 사례가 있다 — 혼합물이라는 지적이 데이터로 확인된다.
- 신규: `sample_link_pipeline.py`(검증 6항목) · `export_sample_link.py`(Excel 5시트).
  `run_pipeline.py` 30 → 32 → **35단계**. **로트 단위 Dataset 을 대체하지 않고 따로 낸다** —
  로트 단위는 혼련·성형 조건과 품질, 샘플 단위는 중간 관문과 최종 물성의 관계를 본다.
- 현재 **3,814매**(M-25FR 3,504 · MY-H53 310) · 로트 불일치 6건 제외.
  샘플 단위 상관(소지비중→물성) M-25FR 부피비중 +0.207 · 기공률 −0.152 / MY-H53 +0.320 · −0.410.

### 2026-10-19~20 — 규격 판정 MES 기준 교정

사용자가 MES 품질시스템과 대조해 두 결함을 제기했다(로트 260210P0091 을 MES 는 1차 부적합으로
판정하는데 우리는 적합, T.C 는 반대로 이탈). 원인이 서로 달랐다.

- **평균 판정이 개별 이탈을 가렸다**: MES 는 물성 3개를 `표본추출수 2 · 불량허용수 0` 으로
  검사한다 — 2개 중 하나라도 벗어나면 로트 불합격이다. 그런데 우리는 평균으로 판정해,
  기공률 3.6/4.4 의 평균 4.0 을 '적합' 으로 봤다. 전체에서 **평균으로 가려진 이탈 31건**
  (압축강도 22 · 기공률 9). **판정을 최악값(min 규격은 최솟값, max 는 최댓값)으로 바꿨다.**
- **MY-H53 이 M-25FR 규격을 물려받고 있었다**: `by_product` 에 소지비중만 등록돼 나머지를
  공통 specs 에서 가져왔다. MES 마스터와 5건 어긋남 — T.C 16.2→**14.2** · 기공율 하한
  1.0 **삭제** · 부피비중 2.86→**2.88** · 압축강도 300→**350** · 열간곡강도·Al2O3·SiO2 는
  **MY-H53 검사 항목이 아니다**. `by_product` 항목을 `null` 로 두면 '그 제품 규격이 아니다'
  로 해석해 공통값을 물려받지 않게 했다(대시보드·`core/products.resolve_specs` 양쪽).
- M-25FR 12항목은 MES 와 전부 일치했다. CaO·Fe2O3 는 MES 에 하한·상한이 없어 **규격없음 확정**.
- 조기경보도 최악값 판정으로 재학습.
- **소지비중은 보류**: MES 에 Version 3(2.98~3.02)·5(2.97~2.99)·6(2.96~2.98) 이 모두
  `기본Version설정 Y` 로 공존하고 범위가 겹치지 않는다. 적용에 따라 MY-H53 이탈률이
  20.4%~94.4% 로 요동친다. V5 비고 '9번배합' · V6 '10번배합' 의 대응이 불명. 실측 분포
  (중앙 3.006~3.016)가 V3 에 맞으므로 **현행 V3 유지**(사용자 지시). 최악값 판정도 보류 —
  `소지비중_최소/최대`가 이미 Dataset 에 있어 즉시 적용 가능하나 이탈이 786 → 1,271 건으로
  늘어, 규격 버전 확정 후로 미룬다. 둘 다 `quality_specs.json` 의 `pending` 에 기록.

### 2026-10-19 — 조정품 제외 + 재고 상한 4h + Pallet No 규칙 + 대시보드 다중 필터


- **조정품(재료번호 공백) 통계 제외**: 주간계획번호는 있으나 재료번호(Pallet No)가 없는
  성형품 2,917행(0.59%)은 로트 전환 치수 조정 후 폐기품이다. 근거 — 96.1%가 로트 선두에
  몰리고(710로트 중 682) NG 기록률 77.7%(정상 3.6%의 21배), 치수·깊이가 양극단으로
  흩어진다(치수 P10 −7.3 ~ P90 +9.4). 수치 통계에서 빼고 `조정품행수`·`조정품비율` 로 센다.
  **비가동 0행과 다른 집단**(겹침 263행) — 0행은 로트 전체 균일·NG 2.2%·1~2매·MY-H53 多,
  조정품은 로트 선두·NG 77.7%·M-25FR 多. Dataset 138 → **139열**.
  효과: 기공률 확장창 홀드아웃 R² +0.163 → **+0.192**, 소지비중 +0.139 → +0.133(소폭 하락).
- **재고 상한 4시간 확정**: 2·3·4·5·6h 비교 후 4h. 매칭 95%(M-25FR)·94%(MY-H53)를 지키며
  6h 대비 손실 0.89%뿐. 6h 는 매칭 +0.8%p 에 95% 분위가 3.21 → 4.77h 로 벌어져 B5·B6
  이송·기록누락이 '장시간 대기'로 섞인다. **2h 는 2h초과 표본이 0 이 되어 "2시간 이상
  대기 시 바인더 마름" 가설 자체를 검증 못 한다**(MY-H53 미소비도 0.9% → 7.5%).
  `WAIT_CAP_H = 4.0`. 대시보드는 상한을 산출물 scope 에서 읽어 구간을 자동 생성한다.
- **shape 매핑 버그 수정**(10-15): G2 는 알파벳 접미(11713A), G3·G4 는 숫자 접미(11713-10).
  구분자만 치환하면 단중을 못 찾아 M-25FR 성형타 45,922개(18%)가 빠지고 있었다. 본체가
  G3·G4 공통로트 근거로 만든 매핑 테이블을 재사용해 해결. **새 규칙을 세울 필요가 없었다**
  (파이프라인이 이미 95/95 를 '정확히 대응'으로 풀어둔 상태였다).
  미소비율 23.2% → **6.2%** — 이전에 보고한 "폐기 23%"는 이 버그였다.
- **원료 feature 교체**(10-15): 화학 3개(MgO·SiO2·Fe2O3) → 물성 3개(부피비중·기공율·흡수율).
  시간창(**t−45~t 일**, 2026-10-27 교정) 추정 연결이라 같은 날짜면 값이 같고(로트 특성이 아니라 날짜 특성)
  시기와 교락한다(Fe2O3 ↔ 시간 r=−0.80). 모터전류 분석에서 Fe2O3 단순상관 +0.55 가 시간
  통제 후 −0.10 으로 소멸했다. **압축강도 −0.107 → +0.084 (미일반화 → 일반화)**.
  화면에 "시간 반영 추정 연결" 주의문구.
- **Pallet No 표기 규칙 규명**(조사만, 파이프라인 미반영):
  - 성형 `F26G10GB01` = F(성형) 26(년) G(7월) 10(일) **GB(2호기)** 01(순번)
  - 혼련 `M23L261019` = M(혼련) 23(년) L(11월) 26(일) 10(고정) 19(순번)
  - **월 문자는 I 를 건너뛴다** — A~H=1~8, J~M=9~12. 혼련 15,078건 100% 검정.
    I 를 포함하면 M 이 13월이 되어 5만여 건이 해석 불가가 된다.
  - 성형 꼬리 2자리 = 설비. GA~GD = #1~#4 성형기, **100% 대응**.
  - **성형 날짜는 '작업일' 이고 경계가 오전 8시다.** 자정 기준 65.9% → 08시 경계 **96.7%**
    (+1일 건의 72.4%가 00~06시 작업). 일별·교대조 집계를 자정으로 끊으면 야간조 실적이
    다음 날로 밀린다.
  - **G1·G2 Pallet No 교집합 0** — 접두가 M/F 로 분리돼 혼련-성형 직접 연결 불가.
    FIFO 추정을 대체할 수단이 못 된다.
  - 혼련 Pallet 은 로트 전용·하루 전용이나 하루 안에서 중앙 3회 재사용된다.
- **대시보드**: 제품 필터를 다중 선택으로(공장·Shape 와 통일). 제품별 규격이 달라
  2개 이상 고르면 규격 판정을 하지 않고 측정값만 표시한다. **바인더유형 필터 신설**
  (일액형 1,631·이액형 292·혼재 20·미상 2·미매핑 2) — 대기시간→충진깊이 관계가
  일액형에서만 나타나 유형을 갈라 보는 쓰임이 있다.
- **Excel 생성 2단계 SKIP**: Group 1·2 Excel 빌더(.mjs)가 쓰는 `@oai/artifact-tool` 은
  공개 npm 에 없다(E404, 레지스트리 접근 자체는 정상). 구 codex-runtime 내장 패키지로
  그 환경 밖에서는 설치 불가. `package.json` 도 없다. 실행 전 존재를 확인해 SKIP 하고,
  사이드바에 "전부 PASS · SKIP 2" 와 사유를 표시한다. 두 Excel 은 사람이 열어보는 용도이고
  대시보드·Dataset·모델은 JSON 을 읽으므로 분석 영향 없음. 필요해지면 openpyxl 로 재구현.
- **생산부서 공유 산출물**: `혼련물중첩_로트목록.xlsx` — 같은 로트에서 혼련 배출이 최초
  성형보다 늦은 **277건**(M-25FR 263 / MY-H53 14), 영향 성형 타 13,990개. 원본 파일명·
  엑셀 행번호·직전 로트를 함께 실어 현장에서 바로 찾게 했다. 4h 초과 76건을 강조.
  생성: `tmp_overlap_list.py` → `tmp_overlap_export.py`.

### 2026-10-02~07 — MY-H53 제품 추가 + 공장 구분 + 혼련물 대기시간

- **MY-H53 추가**: 원본 8개(혼련 2·성형 2·검사 2·입도 1·바인더 1). 제품별 집계·규격·필터,
  3중 키 확장(`config.products` 의 g34·g2·psd·knead). Dataset 1,783 → 1,947행.
  규격 M-25FR 소지비중 2.96~2.98 / MY-H53 2.98~3.02. MY-H53R 은 `excluded_products`.
- **공장 구분(B5·B6·B7)**: 성형검사 원본에 3개 공장이 섞여 있는데 Dataset 에 구분이 없었다.
  B7 은 검사 행수의 40% 뿐이고 소지비중 규격 적합률이 공장별로 갈린다(B5 50.2% / B6 55.8% /
  B7 62.4% — 규격은 공장별로 같다). `core/products.plant_of()`, Dataset +2열(공장·성형기),
  대시보드 공장 필터(기본 B7). 한 로트가 두 공장에 걸친 사례 0건.
- **혼련물 대기시간**(별도 산출물, Dataset 미포함): 선입선출 재고 모사로 타별 대기시간 산출.
  Dataset 에 넣지 않은 이유 — 변동의 35%가 로트 '안'에서 생기고 충진깊이와의 관계도 로트
  내에서만 나타난다(로트 간 +0.058 → 혼련 통제 후 +0.038 로 소멸). 로트 평균으로 누르면
  사라진다. 현재 산출 **220,014타 / 통계사용 193,722 / 4h초과 26,292 / 산출가능 로트 352·634**.
  제외: 전체0행 2,057 · 조정품 2,651 · 단중없음 45,535.
  **로트 경계 방식 유지**(2026-10-19 사용자 지시) — 로트가 다르면 연계하지 않는다.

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
- `0_원료_CFMG.xlsx` → 원료 Lot No + **입도** 단위 1,127 로트 검사번호 평균 (화학 6·물리 3). **혼련 시각 t 의 `[t−45일, t)` 창** 에서 입도별 평균 → **Σ(BOM비율 × 입도평균)** (5-3:0.15·3-1:0.30·1-:0.30·M:0.03, 흑연 0.19 미정규화 → 합 0.78, 대표값은 '배합 기여분'이지 순도 아님). `t` = 혼련최초시작→생산시작→G3최초채취 fallback.
  - **창을 2026-10-27 에 `[t−90,t−30)` → `[t−45,t)` 로 교정했다.** 사용자재의 원료 Lot No 로 실연결해 재니 시간차가 중앙 18.9일·P95 44.2일이고 구 창 적중률이 **17.9%** 였다(신 창 95.1%). 구 원료 변수는 그 로트가 실제로 쓴 원료와 거의 무관했다.
  - 자재코드 `TCFMG_5-3`·`_3-1`·`_1-`·`_M` 은 **입도 구분**이고 품질 등급이 아니다(체분석으로 확인, MgO 97.57~97.77% 동일·공급사 동일). 접두 C=혼련 소비/T=입고 시험, 접미는 공장 고유번호(B7=`_2`).
- `1c_혼련_사용자재_B7_*호_M-25FR_2308-2608.xlsx` (4개, 137,891행) → **배치 12,096** (머리행=총중량·혼련시작시각) → 자재 묶음 11개 비율 + 로트 **837**. `material_usage/` 에 별도 산출. **Dataset 미반영 — 승인 대기.** 원료 Lot 실연결 24,330건(미매칭 0).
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
- ~~**run_pipeline.py 는 codex-runtime python 으로 실행해야 함**~~ → **2026-10-01 작업 환경 이전으로 폐기.** 현재는 프로젝트 `.venv` 의 python 을 쓴다(아래 재실행 항목 참조).
- 신규 파일명 규칙: `0_원료_CFMG.xlsx`, `1b_혼련_입도.xlsx`, `3b_건조_로온도.xlsx` (공정 순서 접미어, glob 회피). config glob: `N_<공정>_B*.xlsx`.

**대시보드 표시형 화면 5개** (Lot 조회·데이터 관리·통계 분석·모델 성능·시스템 관리). 남은 3개 메뉴(품질 예측 대화형·불량 원인 분석·최적 조건 추천)는 데이터 보강 후. 품질 Trend 차트에 지표 선택 + 정규화(0~1) 토글.

- 데이터 재실행: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe run_pipeline.py --config analysis_pipeline/config.json`
  (2026-11-04 부터 원본을 **git 커밋본**에서 읽는다 — 작업 폴더가 DRM 이어도 돈다. 새 원본은 DRM 이
  풀린 상태에서 커밋해야 이 길로 읽힌다.)
  (해시확인→G2→G1→기상→G3·G4→입도→원료→건조로→통합Dataset→대기시간→샘플연계→모델→조기경보→검증→Excel,
  **manifest 35단계: 33 PASS + 2 SKIP**, 약 20분. 2026-10-27 재기준선 이후 `--allow-source-change` 는
  필요하지 않다 — 붙이면 원본이 바뀌어도 그냥 지나간다)
- 원본 갱신 전 사전 점검: `python analysis_pipeline/expansion_check.py --config analysis_pipeline/config.json` (스키마 드리프트·행수 델타·신규 범주값·shape·날씨 커버리지). 수용 후 `--write-baseline --note "..."`
- 대시보드: `.\run_dashboard.ps1` → http://localhost:8502 (streamlit·altair·scikit-learn 설치됨. `dashboard/requirements.txt`)
- config + `schemas/{group1..4,weather}.json` 로 원본 위치·구조를 관리. 열 이동 자동 대응, 이름 변경 시 하드 실패(수정 위치 안내).
- 이관 회귀: 재실행 결과가 이관 전 검증본과 값 차이 0.
- 날씨: 포항 138 시간자료 → 혼련·성형 시점, 매칭율 100%, 독립 검증 PASS.
- **통합 Dataset**: `outputs/run_*/dataset/analysis_dataset.json` — **로트+제품+표준shape 2,012행 × 139열**. 층 1(G1·G2·G3·G4·기상) + 입도·원료·건조로를 조인. 연결상태·data_source·데이터품질점수. `config.period`/`product_filter` 적용. **16항목 독립 검증 PASS.** 혼련물 대기시간과 샘플 단위 연계는 Dataset 에 없다(별도 산출물 `knead_wait/shot_wait.json` · `sample_link/sample_link.json`).
- **샘플 단위 연계**: `outputs/run_*/sample_link/sample_link.json` — **벽돌 1매 단위 3,814행**. G3 `제품검사 의뢰번호`+`차수` = G4 `의뢰번호`+`차수`. 소지비중을 측정한 그 벽돌의 최종 물성·화학이 1:1 로 붙는다. 검증 6항목 PASS. 로트 평균이 가리는 로트 내 변동(31~33%)을 보는 용도.
- **대시보드**: 포트 8502. 라우터 구조(`dashboard/streamlit_app.py` 의 `RENDERERS`), 9개 화면 동작. 사이드바 공통 필터 — **제품(다중)·바인더유형(다중)**·공장(다중, 기본 B7)·기간·Shape·Recipe·Lot상태·품질점수. `data_access.py` 에 `run_paths()`·`read_source_hashes()`·`meta["numeric_cols"]`, `NUMERIC_HINT` 에 "종합" 포함. `manifest.json` 도 읽음(시스템 관리 화면 + 사이드바 SKIP 사유 표시).
  - 메뉴별 render 함수: `render_dashboard/lot_query/data_mgmt/stats/model_perf/system/predict/defect/spec_analysis`.
  - Lot 조회 상세 컬럼 그룹은 `LOT_GROUPS` (헤더 이름 그대로). 통계 분석은 기술통계만(요약·히스토그램·산점도·상관·그룹비교).
  - 미리보기 서버는 세션에 묶임 — 사용자가 계속 띄우려면 별도 터미널에서 `.\run_dashboard.ps1`.
- **예측 모델** (현재 run, 2026-10-21): `outputs/run_*/models/model_results.json` + `artifacts/*.joblib`.
  모델 선택 기준은 **확장창 시간 홀드아웃 R²**(단일 홀드아웃은 과대평가였다).
  소지비중 RandomForest **+0.133** (폴드 0.269/0.075/0.055) · 기공률 Ridge_strong **+0.102**
  (0.109/0.213/−0.014) · 압축강도 Ridge_strong **−0.037 미일반화** (−0.157/0.066/−0.020) ·
  부피비중 Ridge_strong **−0.069 미일반화** (0.073/−0.123/−0.157). n=565. 10항목 검증 PASS.
  **일반화 2개뿐이고 폴드별 부호가 흔들린다 — 방향성 참고용이고 수치 예측 신뢰는 낮다.**
  10-21 에 표본 8개가 늘자(557→565) 기공률이 +0.192→+0.102, 압축강도가 +0.085→−0.037 로
  바뀌었다. **표본 1.4% 변동에 R² 가 47% 흔들린다** — 0.192 도 0.102 도 우연 범위다.
  학습 표본이 B7 99% 인 이유: 모델 입력(혼련·성형 조건)이 B5·B6 에 거의 없다
  (최종물성 보유 행 중 혼련물온도·모터전류·바인더온도 보유율 41.4% · 충진깊이 39.7%).
  **라벨은 2,001행인데 모델은 565행만 쓴다 — 표본을 늘리는 길은 B5·B6 의 혼련·성형 데이터다.**
- **조기 경보** (현재 run): n=2,002 · 불량 273건(13.6%) · 홀드아웃 recall@30% 0.427 ·
  확장창 [0.424, 0.394, 0.467]. 라벨이 늘어 폴드가 안정됐으나 **여전히 안전망이 아니다**.
- 회귀 기준선(이관 전): `outputs/group1_full_analysis_20260908/`, `outputs/full_lot_analysis_20260908/` 등.
- 새 실행 결과: `outputs/run_<타임스탬프>/` (`group1..4/`, `weather/`, `dataset/`, `models/`,
  `knead_wait/`, `knead_psd/`, `material_cfmg/`, `dry_furnace/`) + `manifest.json`, `outputs/current.txt`.

## 다음 작업 (2026-10-21 기준)

~~표시형 화면 5개~~ / ~~기간 확장~~ / ~~P·C·D 데이터 보강~~ / ~~분석형 화면 3개~~ / ~~모델 개선 B-1·B-2~~ / ~~조기 경보~~ / ~~규격 적합 분석 화면~~ / ~~POC 1차 마무리~~ / ~~MY-H53 추가~~ / ~~공장 구분~~ / ~~혼련물 대기시간~~ / ~~원료 물성 feature~~ / ~~조정품 제외~~ / ~~재고 상한 4h~~ / ~~Pallet No 규칙~~ / ~~규격 판정 MES 교정~~ / ~~샘플 단위 연계~~ / ~~후공정 검사 원본 교체~~ **완료.**

**POC 1차 결과는 [POC_1차_결과보고.md](POC_1차_결과보고.md) 참조**(2026-10-21 수치 반영). 핵심 결론: 회귀 예측 · 조기경보(안전망 아님) · 불량원인(소표본) 은 현 데이터로 한계. **규격 적합 분석**이 오히려 즉시 쓸 수 있는 신호.

### ★ 사용자에게 요청한 데이터 (가장 효과가 큰 순서)

1. **B5·B6 의 혼련·성형 데이터** — 지금 가장 큰 병목이다. 라벨은 2,001행인데 모델은 565행만
   쓴다. B5·B6 는 최종물성이 생겼으나 혼련·성형 조건이 없어(B6 G1연결 1.4%·G2연결 0%,
   B5 20.6%·0%) 학습에서 탈락한다. 이 데이터가 들어오면 표본이 **565 → 1,900대**가 되고
   공장 변수(C-3)도 실측으로 재평가할 수 있다.
2. ~~MES 「혼련 사용 자재」 내역~~ — **2026-10-27 수령 완료** (B7 #1~#4, M-25FR, 137,891행).
   원료 Lot No 실연결 **24,330건·미매칭 0**. 시간창도 교정했다(적중 17.9% → 95.1%).
   **남은 요청**: ① **MY-H53 사용 자재** (사용자가 추후 추출 예정) ② **B6 공장 사용 자재** —
   접미 공장번호 가설(B7=`_2`, B6=`_6`)을 실데이터로 확인해야 한다. 지금은 B7 파일만이라
   전 자재코드가 `_2` 다. ③ 원료 Lot No 는 **2025-11 부터** 입력됐다(전체 9.7%, 최근 35~37%)
   — 전 기간 실연결은 불가하고 그 앞은 시간창 추정이 계속 필요하다.
3. **MY-H53 소지비중 규격** — MES V3/V5/V6 가 모두 `기본Version설정 Y` 로 공존. V5 비고
   '9번배합' · V6 '10번배합' 이 우리 배합 코드와 어떻게 대응하는지. 현행 V3 유지 중.
4. **공장 엔지니어 문의 6항목** (사용자가 품질협의체에 제기) — **#4 혼련기 바인더온도 (1)·(2) 센서가 각각 무엇을 재는지와 2025-11 에 무엇이 바뀌었는지(11-05 추가)** · **#4 혼련 프로그램(원료투입·미분투입 혼련시간 설정)을 2025-11~2026-07 에 왜 늘렸다 되돌렸는지(11-09 추가, LOG 41절)** · 로트번호 자동입력 여부 ·
   압력 데이터 측정 기준 · 시간 역전 사유 · 원료 PO/Lot 입력 방식과 호퍼 체류 · **B5 2024Q4~2026Q1 기공률·부피비중 1매 이탈(2매 편차 3배) — 시료 채취 방식·성형기·건조 이상·2026Q2 개선 조치(LOG 48절)** · **폐배토(CRECYCLE) 투입 중단(2025-11~2026-07)·성형압 하향(2025-11~)·건조로 프로파일 변경(2025-03·2026-01) 사유 · 압축강도 2매 시료 채취 방식(11-17, LOG 47절)** · **Mixer모터전류 측정 정의(평균·최대·단계)와 #4 전류 하락(같은 중량에서도 38.6→21.4A) 원인 · 열매유 온도 기록 위치 · 긴 액상투입 몰린 날(2025-02·04·08-05~12)의 설비·바인더 로트 기록(11-09, LOG 45절)** · **바인더 Heater(기준서 25±5℃·투입 10분 이상 시 가동) 실제 운영 여부 · 하절기 저온보관(15℃↓)인데 혼련기 측정 7월 중앙 39℃ 인 이유 · #4 센서 (1) 이 열매유(45±5℃) 온도였는지(11-09 추가, LOG 43절 ③)**.

### 사용자 결정 대기

- **새 원본 12개 반영**(2026-11-24 받음, `*_2609-2611` — B6 혼련 #1~#3 · B7 혼련 #3·#4 · 1c 사용자재 B6 #1~#3 · B7 #1~#4 + CFMG). 미커밋·DRM. 기존 파일과 기간이 이어지는 추가분인지, 파일 이름 패턴·스키마(B6 공장 · All 제품)가 맞는지 확인 후 반영 — **B6 혼련·사용자재는 HANDOFF 「요청한 데이터」 1번(B5·B6 혼련)의 일부**다. 반영 전까지 저장소 config 로는 파이프라인이 Group 1 에서 실패한다(LOG 49절).
- **MES 데이터 받기 자동화** — DataBridge 에 내화물 MES 없음(신청 필요). 대안: 받은 DRM 파일을 Excel 로 읽어(해제 불필요, 11-24 대조 불일치 0) 해시·요약·파이프라인까지 잇기. 설계안 보고 전.

- ~~SOURCE_HASHES 재기준선~~ — **2026-10-27 실행 완료**. 18 → 23 → **27개**(사용자재 4개 포함).
  `--allow-source-change` 없이 돈다. 원본이 또 늘면 `rebaseline_hashes.py --dry-run` 으로
  먼저 확인한 뒤 다시 잡는다.
- ~~혼련물 온도 무효값 처리~~ — **2026-11-04 완료**(LOG 37절). 음수 → `계측실패`(행 보존·통계 제외),
  열풍로 #1·#2 → `열풍로_상태=미수집`. 혼련물온도 SD 19.89 → 4.52.
- ~~조건 관리범위의 바인더온도 권고(≥40℃) 재검토~~ — **2026-11-09 철회**(LOG 43절). 이론 권고 30~35℃ 는 하한 근거가 없고
  상한 35℃ 는 약한 신호(2026Q3 배합 13A 편중)뿐이라 감시 범위로 걸지 않는다 — 같은 계절 DOE 후보.
  사내 기준서(Heater 25±5℃) 대조: 20~35℃ 사이 품질 차이 없음, 6~9월은 63~99% 배치가 30℃ 초과(기준서 상한 이탈).
- **혼련 지표 ↔ 성형 타 짝짓기(C 방식)** — **보류**(2026-11-09 사용자 지시). 재개 시 A(로트 경계 67%) / B(자기 로트 우선 + 수명 8h, 94~95%) 결정(LOG 41절 ⑨).
- **충진깊이 0 · 성형치수 정상 16타** — 계측실패 여부 미정, 값 보존·건수만 기록(LOG 42절 ①).
- ~~바인더온도 (1) 이상값 상한~~ — **2026-11-09 150℃ 확정**(1배치). 혼련물온도 0℃·모터전류 0A 도 계측실패(LOG 40절).
  #4 의 2025-10 이전 (1) 고온(50℃ 초과 3,756배치)은 상한 안이라 남는다 — 센서 대상 차이는 공장 답변 후 판단.
- **열풍로 온도 #3(255℃) vs #4(40℃)** — 수준이 크게 달라 같은 센서·위치인지 공장 확인 필요.
- **B7 공장온도 실측 확보** — B7 성형검사 온도 칸이 전부 공란이라 공장온도가 기상청 기온이다(LOG 38절). 공장에
  실내 온습도 기록 여부·다른 시스템(PLC·환경 센서) 기록 여부를 확인. 확보 전까지 공장온도는 계절 대리값으로만 읽는다.
- **배토온도 1·2·3 `미수집 변수` 표기** — 승인됐으나 미구현(전 기간 0, 15,040행). 다음 파이프라인 손볼 때 함께.
- **조건 관리범위 1단계 검증** — 「조건 관리범위」 화면으로 **조업을 바꾸지 않고** 감시만
  하는 단계다. 벗어난 로트의 품질이 실제로 나쁜지 확인한 뒤 2단계(조건 조정)로 넘어간다.
  2단계는 **공장 엔지니어 확인이 선행**돼야 한다: ① 바인더온도가 왜 22.2~73.6℃ 로 3배
  넘게 흔들리는지(계절·설비·작업자) ② Mixer모터전류를 조업으로 조절할 수 있는지
  (측정값이라 직접 지시가 불가하다) ③ 혼련물온도 −31.95℃ 가 센서 이상인지.
- **기공률·열간곡강도는 DOE 가 필요하다** — Cpk 0.66·0.61 로 가장 취약한데 현 노브로
  중앙을 옮기지 못한다. 기공률은 양측 규격이라 '낮추기' 가 아니라 '중앙에 모으기' 다.
- **사용 자재 변수 11개의 Dataset 반영** — 현재 `material_usage/` 에 별도 산출만 했다.
  상관·분산을 보고했고(미분 변동계수 30.0% · 폐배토 18.7% · 흑연 4.4%), 승인하면 Dataset 에
  열을 추가하고 모델을 재학습한다. `원료_Lot추적_비율` 은 **모델 변수로 쓰면 안 된다** —
  압축강도와 −0.374 로 가장 강하지만 2025-11 부터 입력돼 '최근 로트' 를 가리키는 시기 교락이다.
- `vocab_baseline.json` 이 2026-09-22 자 — MY-H53 추가 이후 미갱신. `expansion_check.py` 의
  신규 범주값 탐지가 MY-H53 전체를 '신규'로 쏟아낸다.
- **소지비중 최악값 판정** — `소지비중_최소/최대`가 Dataset 에 있어 즉시 적용 가능하나
  이탈이 786 → 1,271 건으로 늘어난다(적합률 59.6% → 34.6%). MES 규칙(표본 2·불량허용 0)
  으로는 이것이 맞으나 규격 버전(V3/V5/V6) 확정 후로 미룬다.
- **B5·B6 이송분 표기** — 데이터로 '타공장 이송'과 '실제 폐기'를 구분할 수 없다. 현재 코드가
  "미소비"로 부르는데 화면·산출물 표현을 확정해야 한다(`미매칭(타공장 이송 추정)` 등).
- 미확정 규격 4개: 입도 3.35mm+/0.075mm−, 건조로 존별 관리 범위, 원료 CFMG **입도별** 입고 판정
  (제품 CaO/Fe2O3 는 2026-10-20 '규격없음' 확정). `quality_specs.json` 만 고치면 재실행 불필요.
- **제품 단위 연속 FIFO 전환** — 성형 로트의 37%가 자기 혼련보다 먼저 시작하고 그 99%에서
  직전 로트 혼련물이 이미 배출돼 있었다. 로트 경계 가정이 공정 실제와 맞지 않다.
  전환하면 산출 범위가 56%에서 크게 늘지만 "이 성형 타가 쓴 혼련물이 어느 로트 것인지"가
  확률적 추정이 되어 로트 단위 집계의 근거가 약해진다. **사용자 지시 전까지 로트 경계 유지**
  (2026-10-19). 진행 시 설계안 먼저 보고.
- **사내 서버 배포** — 전산운영팀 SR(`사무자동화 - 전사 AI 챌린지`) → GitLab → CI/CD 자동
  배포가 회사 기준이다. 결정 필요: 데이터 공급 방식(저장소 커밋 29.6MB / 서버 볼륨 / 축소),
  열람 범위(인증 없음 / SSO — streamlit 에는 붙이기 어렵다), 데이터 경로 환경변수화.
  **파이프라인은 이 PC 에서 계속 돌려야 한다** — DRM 원본은 Fasoo 에이전트가 있는 사내 PC
  에서만 읽힌다. "분석은 이 PC, 조회는 서버" 구조.

### 남은 조사·보강

- 혼련물 중첩 277건 — 생산부서 공유 자료(`혼련물중첩_로트목록.xlsx`) 전달 후 현장 확인.
- **검사 샘플링 단위 개선** — 후공정은 로트당 2건 고정이라 1건이 대표하는 물량이 30~3,089개로
  103배 벌어진다(소지비중은 물량 연동이라 45~221개, 5배). "N개당 2건" 시뮬레이션은
  `tmp_sampling_density.py`·`tmp_sampling_rule.py` 로 산출 가능.
- Group 1·2 Excel — `@oai/artifact-tool` 설치 불가로 SKIP. 필요해지면 openpyxl 로 재구현.
- 대시보드 `use_container_width` 폐기 예정 API — streamlit 을 올리면 화면이 깨진다.
- **Step 5(최적 조건 추천)는 보류 유지** — 데이터 보강 후 재평가. 회귀식 역산 자동 최적화는
  하지 않음(확정).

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
