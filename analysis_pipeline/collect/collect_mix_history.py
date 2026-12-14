"""품질관리 재질별배합이력(q110202150 &find=1) — config.products 재질마다 조회 하나. 읽기 전용.
원본 응답 → raw/qm/mix_history/q110202150_<재질>_<날짜>.xml.gz · 조회 기록 → raw/qm/mix_history/fetch_log.json

2026-12-11: outputs/_b1/ 에서 옮김(매일 수집에 넣는다). EP 는 사람의 평소 Edge 로그인만 빌린다(collect/ep_guard —
로그인 창으로 새로 로그인하지 않는다 · 안 서면 종료 3 으로 멈추고 알린다). 앱 쿠키(MEQM)가 살아 있으면 EP 를 다시 안 받는다.
fetch_log.json 은 재질마다 최신 판만 둔다 — 같은 날 다시 받으면 그 재질 줄을 바꾼다(지난 날 판의 원본 응답 파일은 남는다)."""
import sys, json, gzip, hashlib, datetime as dt, time
from pathlib import Path
sys.path.insert(0, '.')
from analysis_pipeline.collect import qm_client as C
cfg = json.load(open('analysis_pipeline/config.json', encoding='utf-8'))
prods = list(cfg['products'])
out = Path('raw/qm/mix_history'); out.mkdir(parents=True, exist_ok=True)
from analysis_pipeline.collect import ep_guard as G
q = C.Qm()
try:
    G.stand(q)
except G.EpNotStanding as exc:
    print(f"STOP 세션: {exc}", flush=True); sys.exit(3)
log = []
for p in prods:
    params = {"v_strMtrlQltCd": p, "p_strUserId": q.user.get("USER_ID", "")}
    for attempt in range(2):
        try:
            got = q.read("q110202150-service&find=1", params, "q110202150")
            break
        except Exception as e:      # noqa: BLE001
            if attempt: raise
            time.sleep(3)
            try:
                q.user = q.NO_USER; G.stand(q)       # 앱 쿠키가 죽었으면 평소 Edge 로그인으로만 다시 선다
            except G.EpNotStanding as exc2:
                print(f"STOP 세션: {exc2}", flush=True); sys.exit(3)
    raw = got["raw"]
    f = out / f"q110202150_{p}_{dt.date.today():%Y%m%d}.xml.gz"
    f.write_bytes(gzip.compress(raw, mtime=0))
    n = {k: len(v.get("rows") or []) for k, v in got["datasets"].items()}
    log.append({"재질": p, "파일": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "건수": n,
                "조회시각": dt.datetime.now().isoformat(timespec="seconds"), "조건": {"v_strMtrlQltCd": p}})
    print(p, n, flush=True)
old = json.loads((out / "fetch_log.json").read_text(encoding="utf-8")) if (out / "fetch_log.json").exists() else []
mine = {r["재질"] for r in log}
merged = [r for r in old if r["재질"] not in mine] + log
(out / "fetch_log.json").write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
