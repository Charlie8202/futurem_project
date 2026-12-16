// 평소 Edge 의 EP 로그인만 빌려 세션 파일을 짓는다 — 새로 로그인하지 않고 창 · 탭을 열지 않는다(사람의 EP 로그인을 끊지 않는다).
// 2026-12-11 사용자 결정: 수집은 이 길만 쓴다. 평소 Edge 쿠키로 안 서면 포트 Edge · 로그인 창으로 넘어가지 않고 멈춘다(종료 3).
// ep-login 스킬의 받는 손(edge_session.js)의 평소 Edge 갈래(ordinaryStanding)만 불러 쓴다 — 스킬 파일은 고치지 않는다.
//
// 부르는 꼴: node ordinary_only.js <세션 파일>
// 종료 0 = 섰다(세션 파일을 썼다 · 끝 줄 = 경로) · 3 = 평소 Edge 쿠키로 안 선다(표준 오류에 까닭 한 줄) · 1 = 도구 고장
'use strict';
const os = require('os');
const path = require('path');
const fs = require('fs');
const SKILL = path.join(process.env.FUTUREM_SKILLS || path.join(os.homedir(), '.claude', 'skills'), 'ep-login', 'scripts');
const { settings } = require(path.join(SKILL, 'ep_places.js'));
const { ordinaryStanding, keep } = require(path.join(SKILL, 'edge_session.js'));

async function main(file) {
  if (!file) { console.error('세션 파일 자리를 준다'); return 1; }
  const cfg = settings();
  const got = await ordinaryStanding(cfg, []);   // 앱 확인은 하지 않는다 — 수집이 쓰는 품질관리 · MES 는 파이썬 손이 이 쿠키로 서 본다(메일 Domino 는 수집에 안 든다)
  if (!got.jar) { console.error(`평소 Edge 의 EP 로그인으로 못 섰다 — ${got.why}`); return 3; }
  const cookies = got.jar.filter(c => keep(c, cfg));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({ cookies, origins: [] }), { encoding: 'utf-8', mode: 0o600 });
  console.log(`평소 Edge 의 EP 로그인으로 섰다 — 쿠키 ${cookies.length}개`);
  console.log(path.resolve(file));
  return 0;
}

main(process.argv[2]).then(code => process.exit(code), error => { console.error(error.message); process.exit(1); });
