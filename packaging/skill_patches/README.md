# 스킬 고친 판 (저장소 밖 ~/.claude/skills 를 고친 것의 사본)

- `company-mail/scripts/draft_send.js` (2026-12-21 사용자 결정)
  - 웹메일의 「메일 수신인이 (20명) 이상입니다 … 메일을 발송 하시겠습니까?」 경고를, 부르는 쪽이 환경변수 `DRAFT_SEND_ACCEPT_BULK=1` 을 둘 때만 「예」 한다.
  - 그 변수는 `analysis_pipeline/daily/daily_mail.py` 만 둔다 — 매일 갱신 메일이 그룹 주소(기초소재연구그룹)로 가서 웹메일이 그룹원을 풀어 센다.
  - 그 밖의 메일(대화에서 보내는 것)은 지금처럼 경고에서 멈춘다. 경고 문구가 바뀌면 다시 멈춘다.
  - 고치기 전 판: `outputs/daily/20261221/draft_send.before_bulk.js`
- 스킬을 새로 받거나 다시 깔면 이 고친 판이 사라진다 — 그때 이 파일을 `~/.claude/skills/company-mail/scripts/` 에 다시 놓는다.
  꾸러미(`app\vendor\skills\company-mail\scripts\`)에도 같은 판을 둔다.

## 12-22 덧붙임
- 12-21 20:41 스킬이 새 판으로 갱신되며 이 고친 내용이 사라졌다(위 경고대로). 새 판(`outputs/daily/20261222/draft_send.upstream_1221.js`) 위에 다시 넣었다.
- 실제 경고 문구는 줄바꿈(`\n`)으로 나뉜다 — 패턴은 낱말 사이 `\s*` 로 줄바꿈 · 띄어쓰기 차이를 받는다.
- 진단: 환경변수 `DRAFT_SEND_DIALOG_LOG=<파일>` 을 두면 웹메일 대화창(꼴 · 글 · 「예」 여부)을 한 줄씩 남긴다(평소엔 안 남김).
- **스킬이 갱신될 때마다 이 판이 사라진다.** 매일 메일이 「수신인 20명 이상」 으로 임시보관함에 남으면 이것부터 본다 — `grep -c ACCEPT_BULK ~/.claude/skills/company-mail/scripts/draft_send.js` 가 0 이면 사라진 것.
