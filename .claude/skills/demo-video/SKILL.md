---
name: demo-video
description: Playwright로 웹 화면 시연 영상을 자동 생성한다. YAML 시나리오 한 장으로 가상 커서·클릭 효과·하단 자막·챕터 간지·영역 하이라이트가 들어간 1920x1080 mp4(H.264)를 만든다. "시연 영상", "데모 영상", "화면 녹화", "발표용 영상" 등을 요청받을 때 사용한다.
---

# demo-video

웹 화면(로컬 대시보드, 사내 사이트 등)을 Playwright로 조작하면서 그 과정을
1920x1080 mp4 영상으로 녹화하는 스킬이다. **시나리오마다 Playwright 코드를 새로
짜지 않는다** — `scripts/player.mjs`는 고정된 범용 러너이고, 실제 시연 내용은
YAML 파일 하나로 기술한다.

## 최초 1회 설치

```bash
cd .claude/skills/demo-video/scripts
npm install
npx playwright install chromium
```

- `playwright`, `js-yaml`, `ffmpeg-static` 를 설치한다.
- Chromium 브라우저 바이너리를 받는다(약 100~300MB, 네트워크 필요).
- Playwright 번들 ffmpeg는 webm(VP8)만 만들 수 있어서 mp4 변환에는 쓰지 않는다 —
  `ffmpeg-static`(H.264 지원 정적 바이너리)로 별도 변환한다.

## 사용법

1. `scripts/example.scenario.yaml`을 복사해 원하는 시나리오를 작성한다.
2. 대상 화면(로컬 대시보드 등)이 실행 중인지 확인한다.
3. 실행:

```bash
cd .claude/skills/demo-video/scripts
node player.mjs my.scenario.yaml --out my_demo
```

결과는 `.claude/skills/demo-video/out/my_demo.mp4` 로 저장된다.
중간에 스텝이 실패하면 그 시점 스크린샷이 `out/my_demo-fail.png` 로 남고
webm 원본은 지워지지 않는다(ffmpeg 변환 실패 시에도 동일).

옵션:
- `--out <name>`: 출력 파일명(시나리오의 `output` 값보다 우선)
- `--headed`: 브라우저 창을 띄운 채 실행(디버깅용, 기본은 headless. GUI 없는 서버 환경에서는 실행 자체가 실패할 수 있음)
- `--debug`: 페이지 console/에러를 터미널에 그대로 출력(오버레이가 안 보이는 등 이상 동작 진단용). 시나리오에 `{action: debug_probe}` 스텝을 추가하면 그 시점의 `window.__demo` 상태(가상 커서 DOM 존재 여부·좌표 등)를 콘솔에 찍어준다.

## YAML 시나리오 스키마

```yaml
output: my_demo                 # 생략 시 파일명에서 유추
base_url: http://localhost:8502 # url 이 http(s)://로 시작 안 하면 이 값과 합쳐짐
out_dir: out                    # 생략 시 스킬 폴더의 out/ (스킬 루트 기준 상대경로)
viewport: { width: 1920, height: 1080 }

steps:
  - action: chapter        # 전체화면 타이틀 카드(챕터 간지)
    title: "1. 제목"
    subtitle: "부제(선택)"
    duration: 2200          # ms, 기본 2200

  - action: navigate
    url: /some/path          # base_url과 결합됨. http(s):// 로 시작하면 그대로 사용
    settle_ms: 500            # 로드 후 대기(선택, 기본 500)

  - action: click
    selector: "text=버튼 텍스트"   # Playwright locator 문법(CSS/text=/role= 등)
    caption: "이 버튼을 클릭합니다"  # 클릭 전 표시할 하단 자막(선택)
    caption_ms: 1200              # 클릭 후 자막 유지시간(선택)
    force: false                  # true면 actionability(가려짐) 체크를 건너뛰고 강제 클릭

  - action: type
    selector: "input#name"
    text: "사람처럼 입력"
    caption: "입력 예시"
    press: Enter                  # 입력 후 누를 키(선택)

  - action: hover                 # click과 동일하지만 클릭하지 않고 커서만 이동
    selector: ".card"

  - action: highlight              # 특정 영역에 강조 박스
    selector: "#kpi-row"
    caption: "핵심 지표 영역"
    duration: 2000
    padding: 10

  - action: caption                # 독립적인 자막(특정 요소와 무관)
    text: "자유 텍스트 자막"
    duration: 1800

  - action: scroll
    dy: 600                        # selector 없으면 마우스 휠, 있으면 해당 요소로 스크롤
    selector: "#footer"

  - action: wait
    ms: 1000                       # 또는 selector + state(visible/hidden 등) + timeout

  - action: screenshot             # 임의 시점 스크린샷 저장(디버깅/썸네일용)
    name: checkpoint1
```

## 동작 원리(참고)

- **가상 커서/자막/간지/하이라이트**: Playwright 녹화 영상에는 OS 마우스 커서가
  찍히지 않으므로, `scripts/overlay.js`를 `page.addInitScript()`로 모든 페이지에
  주입해 `window.__demo.*` 함수로 DOM 위에 직접 그린다(고정 위치, 매우 높은
  z-index). `player.mjs`가 `page.evaluate()`로 이 함수들을 호출해 좌표/텍스트를
  갱신한다.
- **곡선 이동**: 두 좌표 사이를 2차 베지어 곡선으로 여러 스텝으로 나눠
  `mouse.move()` + 가상 커서 갱신을 반복해서 사람 손처럼 보이게 한다. 실제
  OS 마우스도 같은 경로로 움직이므로 hover 상태도 정상적으로 발생한다.
- **사람처럼 타이핑**: 한 글자씩 `keyboard.type()` 후 55~140ms 랜덤 대기.
- **녹화 → mp4**: Playwright `recordVideo`는 webm(VP8)만 생성한다. 스텝이 모두
  끝나면 `context.close()`로 webm을 확정한 뒤, `ffmpeg-static` 바이너리로
  `-c:v libx264 -pix_fmt yuv420p -movflags +faststart` 옵션으로 mp4 변환한다.
- **실패 처리**: 각 스텝은 하나의 try 블록 안에서 순차 실행되며, 예외 발생 시
  그 시점 화면을 스크린샷으로 남기고 종료 코드 1로 종료한다.

## Streamlit 대상일 때 팁

- `key="..."` 를 지정한 위젯은 컨테이너에 `.st-key-{key}` 클래스가 붙는다. 같은
  라벨(예: "정규화(0~1)")의 위젯이 화면에 여러 개 있을 때는 `nth=` 인덱싱보다
  `.st-key-{key} label`/`.st-key-{key} input` 처럼 **key 기반 선택자가 훨씬
  안정적**이다(코드에서 `key=` 값만 보면 바로 알 수 있음).
- Streamlit 체크박스는 실제 `<input type=checkbox>` 가 시각적으로 숨겨져 있고
  (`clip-path` 트릭) 감싸는 `<label>` 이 실제 클릭 대상이다. `input`을 직접
  클릭 타깃으로 넣으면 "다른 요소에 가려짐"으로 30초 타임아웃이 난다 —
  **`label` 을 클릭해야 한다.**
- 멀티셀렉트 태그는 `button[aria-label="Remove {라벨}"]` 로 개별 제거 가능.
  옵션 추가는 입력창 클릭 → 검색어 타이핑 → 나타난 `text={옵션명}` 클릭.
- `st.slider`(native `<input type=range>`)는 Streamlit이 그 위에 스타일용 wrapper
  div를 겹쳐 놓는 경우가 있어, 일반 클릭이 actionability 체크(다른 요소에 가려짐)
  에 걸려 30초 타임아웃이 날 수 있다 — 이때는 `click` 스텝에 `force: true`를
  추가한다(가려짐 체크만 건너뛰고 클릭 자체는 그대로 수행).
- `st.date_input` 이 범위(tuple) 값이면 달력 팝업이 아니라
  `[aria-label="year, {라벨} start date"]` 식의 년/월/일 스핀버튼 3칸으로
  렌더링된다 — 클릭 후 숫자만 타이핑하면 바로 반영된다(달력 네비게이션 불필요).

## 주의

- 로컬 대시보드를 대상으로 할 때는 `base_url`을 해당 서버 주소(예:
  `http://localhost:8502`)로 맞추고, 녹화 전 서버가 이미 떠 있는지 확인한다.
- `out/`에 쌓이는 mp4·webm·스크린샷은 용량이 클 수 있으므로 필요 없는 결과물은
  주기적으로 정리한다(`.gitignore`에 이미 제외돼 있어 커밋되지는 않는다).
