# Claude Code 작업 규칙

F-25FR 데이터 작업을 시작할 때 [HANDOFF.md](HANDOFF.md)를 읽고 현재 중단점부터 이어간다. 완료 수치와 파일 상태는 [LOG.MD](LOG.MD), [CODE_STATUS.md](CODE_STATUS.md)를 기준으로 판단한다.

## 데이터 보호

- 모든 원본 Excel을 읽기 전용으로 사용한다.
- 결과는 `C:\Users\user\futurem_project` 안에 새 파일로 저장한다.
- 회사 데이터를 외부 API·클라우드·제3자 서비스로 전송하지 않는다.
- 원본 해시가 [SOURCE_HASHES.sha256](SOURCE_HASHES.sha256)와 다르면 분석을 중단하고 사용자에게 알린다.

## Git 사용 규칙

- `git add`·`commit`·`push` 는 **사용자가 요청할 때** 실행한다. 사용자 지정 비공개 저장소(`origin` = `github.com/Charlie8202/futurem_project`)의 기본 브랜치(`main`)에 직접 커밋·푸시해도 된다.
- 이 저장소는 **비공개(private)를 유지**한다. public 전환 금지. 다른 원격으로의 push 금지.
- `node_modules/`(번들 junction 포함)와 `*.xlsx.inspect.ndjson` 대용량 셀 덤프는 커밋하지 않는다(`.gitignore` 로 관리). 100MB 초과 파일은 커밋하지 않는다.
- 커밋 메시지 말미에 `Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>` 를 붙인다.

## 분석 불변조건

- 기준 제품명: `M-25FR`
- Green Density 한국어 명칭: `소지비중`
- 로트 번호는 문자열로 유지하고 앞자리 0을 보존한다.
- 원본 값, 단위, 반복값, 빈칸과 0을 보존한다.
- 임의 변환, 결측 대체, 이상값 삭제, 중복 제거를 적용하지 않는다.
- 반복 행끼리 직접 조인해 행 수를 곱하지 않는다. 각 그룹을 로트 단위로 먼저 집계한다.
- Group 1에는 shape을 만들지 않는다. shape은 Group 2·3·4의 자재코드 근거로만 표준화한다.
- 구분자가 다른 shape은 근거가 확실할 때만 통합하고, 나머지는 `확인필요`로 남긴다.
- 전체 공정 수치 0행은 보존하고 일반 수치 통계에서 제외하며 건수·비율을 기록한다.
- `NG구분`은 불량률로 해석하지 않고 기록 건수·비율로 나타낸다.

## 진행 통제

현재 진행 상황과 다음 허용 범위는 [HANDOFF.md](HANDOFF.md)를 따른다. 전체 분석, 공정 통합, 상관분석, 머신러닝, 스키마·데이터 모델 확장(신규 공정·원료 데이터 추가 등)으로 넘어가기 전에 결과를 보고하고 사용자의 확인을 받는다.
