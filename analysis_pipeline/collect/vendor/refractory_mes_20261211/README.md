# refractory-mes-data 스킬 사본 (2026-12-11 17:10 판)

이 프로젝트의 품질관리 · MES 수집(`analysis_pipeline/collect/`)과 배합이력 XML 풀기(`core/mix_binder` · `verify_lot_dataset`)가 쓰는 손이다.

- 출처: Claude Code 스킬 `refractory-mes-data` — 2026-12-14 03:09 자동 설치에서 이 PC 의 스킬 폴더에서 빠졌다. 그 백업
  `~/.claude/backups/install-skills-20261214-030939/refractory-mes-data/` 을 그대로 복사했다(사용자 결정 12-14 (가) — 스킬 설치와 상관없이 돌고 판을 고정).
- 이 판으로 B4 · C2 수집 · run 을 했다(12-10 ~ 11). 고치지 않는다 — 판을 바꿀 때는 새 판을 이 옆에 두고 대조한 뒤 갈아 끼운다.
- ep-login 스킬(`~/.claude/skills/ep-login/scripts`)의 `ep_session` · `ep_command` · `data_root` 는 복사하지 않고 그 자리에서 싣는다
  (EP 세션 손은 회사 스킬과 함께 쓰는 것). 그 이름이 바뀌면 `qm_client` 가 멈추고 알린다.
- 읽기 호출만 보낸다(qm_client · collect_qm_screen 가 막는다). 라이선스는 곁의 LICENSE.
