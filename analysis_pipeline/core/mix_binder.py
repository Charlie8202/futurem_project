"""배합 → 바인더유형 표 — 품질관리 「재질별배합이력」(q110202150) 원본 응답에서 짓는다 (2026-12-09 사용자 결정 (가)).

엑셀 배합-바인더 표 2개(`1_혼련_배합_바인더*.xlsx`, M-25FR · MY-H53 만)를 대신한다. 원본 응답
`raw/qm/mix_history/q110202150_<재질>_<날짜>.xml.gz` 를 조회 기록(`fetch_log.json` sha256)과 대조한 뒤 읽는다 — 바뀌거나 없으면 멈춘다.

판정(배합비 > 0 인 바인더 칸 원료 — 1c 실투입 판정과 같은 원료):
- KRM-328 → 일액형 · PN_L / PN_P → 이액형 · 둘 다 → 혼재
- 시험 원료(SANX_L2 · SANX_P_CA-SA · 1002698)가 든 배합 → 「시험제조」 — 분석 제외(사용자 결정 12-09)
- 그 밖(PN_CB8030 · PN_HMP-P-1 · PN_HV · 1001576 … 또는 바인더 칸 없음) → 「그밖바인더」 — 분석 제외(사용자 결정 12-09)
한 로트에 제외 배합이 하나라도 적혀 있으면 로트째 제외(사용자 결정 ① (가) 12-09). 생산 시기 · 배합은 Dataset 에 남는다(통계제외 = Y).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

ONE = {"KRM-328"}
TWO = {"PN_L", "PN_P"}
TEST = {"SANX_L2", "SANX_P_CA-SA", "1002698"}
EXCLUDE_KINDS = {"시험제조": "시험 제조(시험 원료 바인더)", "그밖바인더": "그 밖 바인더(KRM-328 · PN_L/P 아님)"}
# 배합 입력 오타 별칭 — (제품, 원래 코드) → 고친 코드. M-25FR 만(2026-09-10 확인 · 12-09 사용자 결정: M-25F 에는 배합 96 이 실제로 있다)
RECIPE_ALIASES = {("M-25FR", "96"): "9"}
_NAME = re.compile(r"q110202150_(.+)_(\d{8})\.xml\.gz$")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def check_raw(raw_dir: Path) -> dict:
    """원본 응답을 조회 기록과 대조. 바뀌거나 없으면 RuntimeError. 반환 {원본_응답_수, 원본_묶음_sha256}."""
    log = json.loads((raw_dir / "fetch_log.json").read_text(encoding="utf-8"))
    bad, h = [], hashlib.sha256()
    for e in sorted(log, key=lambda x: x["파일"]):
        p = raw_dir / e["파일"]
        if not p.exists():
            bad.append(f"없음 {e['파일']}")
            continue
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != e["sha256"]:
            bad.append(f"바뀜 {e['파일']}")
        h.update(f"{e['파일']}:{got}\n".encode())
    if bad:
        raise RuntimeError(f"배합이력 원본 응답이 조회 기록과 다르다 {len(bad)}건: {bad[:5]}")
    return {"원본_응답_수": len(log), "원본_묶음_sha256": h.hexdigest()}


def load_table(raw_dir: Path) -> dict:
    """원본 응답 → {(재질, 배합코드): {"바인더유형": …, "바인더원료": "…"}}. 같은 재질 응답이 여럿이면 가장 새 날짜."""
    from analysis_pipeline.collect.qm_client import mes   # XML 풀기만 쓴다(서버에 묻지 않음)
    newest = {}
    for p in sorted(Path(raw_dir).glob("q110202150_*.xml.gz")):
        m = _NAME.search(p.name)
        if m and (m.group(1) not in newest or m.group(2) > newest[m.group(1)][0]):
            newest[m.group(1)] = (m.group(2), p)
    out = {}
    for prod, (_d, p) in sorted(newest.items()):
        ans = mes.parse_answer(gzip.decompress(p.read_bytes()))
        binders = defaultdict(dict)
        for r in ans["datasets"].get("findMixInfo", {}).get("rows") or []:
            if r.get("MIX_COST_TP_CD") == "B":
                v = _num(r.get("MIX_COST"))
                if v and v > 0:
                    binders[r["MIX_CD"]][r["ROW_MTRL_CD"]] = v
        for mc in ans["datasets"].get("findMixCode", {}).get("rows") or []:
            b = binders.get(mc["MIX_CD"], {})
            names = set(b)
            if names & TEST:
                kind = "시험제조"
            else:
                o, t = bool(names & ONE), bool(names & TWO)
                kind = "혼재" if o and t else "일액형" if o else "이액형" if t else "그밖바인더"
            out[(prod, mc["MIX_CD"])] = {"바인더유형": kind,
                                         "바인더원료": " | ".join(f"{k} {v:g}" for k, v in sorted(b.items()))}
    return out


def classify(recipe: str, product: str, table: dict):
    """로트 배합(" | " 결합 가능) → (바인더유형, 제외사유). 제외사유는 빈 글자 또는 EXCLUDE_KINDS 값.
    바인더유형: 일액형 · 이액형 · 혼재 · 미상(배합 빈칸) · 미매핑(표에 그 배합 없음) · 시험제조 · 그밖바인더."""
    toks = [RECIPE_ALIASES.get((product, t.strip()), t.strip()) for t in (recipe or "").split("|") if t.strip()]
    if not toks:
        return "미상", ""
    kinds = [table.get((product, t), {}).get("바인더유형") for t in toks]
    for k in ("시험제조", "그밖바인더"):            # 하나라도 있으면 로트째 제외 (사용자 결정 ① (가))
        if k in kinds:
            return k, EXCLUDE_KINDS[k]
    if None in kinds:
        return "미매핑", ""
    s = set(kinds)
    return (s.pop() if len(s) == 1 else "혼재"), ""
