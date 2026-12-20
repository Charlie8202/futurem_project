"""C3 매일 갱신 메일(2026-12-15 사용자 결정 — 사용자 한 분께만 · LOG 86 (나) · 89 · 90).

꼴(12-15 사용자 결정 — (나)안 · 이번 달 누적 · 월별 실적):
- 제목 「[Futurem 3σ] 12월 누적 이탈 n · 경보 n — MM-DD 갱신」 (둘 다 0 이면 끝에 「— 문제없음」)
- 본문(HTML 표): ① 제품 × 공장별 이번 달(이탈 의뢰 · 경보 의뢰 · 걸린 항목) ② 이탈 건 목록 ③ 경보 건 목록
  (건 = 처음 울린 의뢰가 같은 항목 묶음을 합친 것 · 한 건의 항목은 행으로 · 앞 칸은 위아래로 합침)
  ④ 올해 월별 실적(1월이면 전년도 12달 + 월평균 · 2월부터 올해 달 + 「전년 월평균」 한 줄) ⑤ 안내.
  규격 이탈 의뢰 목록은 싣지 않고 건수만(사용자 결정 12-15) — 목록 · 관리도는 대시보드.
- 멈춤 · 실패 · 교체 안 함 → 까닭만(글).
숫자 = 그날 run 의 alarm/spc_alarm.json(cases · plant_month · monthly) — 매일 다시 셈해 늦게 온 결과도 들어가고 겹치지 않는다.
받는 사람 = ~/.futurem/daily_mail/to.txt(주소록 --me · 저장소 밖). 보내는 길 = 스킬 company-mail draft new → preview-send →
send-draft(평소 Edge EP 로그인을 빌림 — 안 서면 안 보내고 까닭만 남김 · login.sh 안 부름). 사내 메일 — 회사 밖으로 안 나간다.

실행: python -X utf8 -m analysis_pipeline.daily.daily_mail [--status …] [--spc …] [--draft-only] [--html 파일(보기만)]
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
import os as _os
SKILLS = Path(_os.environ.get("FUTUREM_SKILLS") or Path.home() / ".claude" / "skills")   # 꾸러미 = vendor\skills
MAIL = SKILLS / "company-mail" / "scripts" / "mail.py"
TO_FILE = Path.home() / ".futurem" / "daily_mail" / "to.txt"
CC_FILE = TO_FILE.with_name("cc.txt")          # 참조(12-16 사용자 — 그룹 · 품질섹션)
BCC_FILE = TO_FILE.with_name("bcc.txt")
ADMIN_FILE = TO_FILE.with_name("admin.txt")    # 실패 · 관문 막힘 메일은 여기로만(참조 없음 · 12-16)
SUBJECT = "[불소성 MgO-C] 품질 분석 및 조기 경보 (규격 및 3σ 이탈)"   # 12-16 사용자 지정 제목
DASH = f"http://{_os.environ.get('DASH_PUBLIC_HOST', '192.168.214.57')}:8502/"
RED, ORANGE = "#c92a2a", "#e8590c"
TD = "border:1px solid #ced4da;padding:4px 8px;font-size:13px;vertical-align:top"
TH = TD + ";background:#f1f3f5;font-weight:600;text-align:center"


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _num(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return _e(v)
    return f"{f:g}"


def _table(heads: list[str], rows: list[list], right: set[int] = frozenset()) -> str:
    """rows 의 칸 = 글 또는 (글, rowspan) · None = 위 칸에 합쳐져 안 그림."""
    out = ['<table style="border-collapse:collapse;margin:4px 0 12px 0">', "<tr>"]
    out += [f'<th style="{TH}">{_e(h)}</th>' for h in heads]
    out.append("</tr>")
    for r in rows:
        out.append("<tr>")
        for i, c in enumerate(r):
            if c is None:
                continue
            text, span = (c if isinstance(c, tuple) else (c, 1))
            al = ";text-align:right" if i in right else ""
            rs = f' rowspan="{span}"' if span > 1 else ""
            out.append(f'<td style="{TD}{al}"{rs}>{text}</td>')
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def _grade(g: str) -> str:
    return f'<b style="color:{RED if g == "이탈" else ORANGE}">{_e(g)}</b>'


def _lot(c: dict) -> str:
    """로트 칸(2026-12-16 사용자 결정) — 로트번호 글자 그대로 · 연속추정은 「(추정)」 · 없으면 「미연결」 · 예전 산출물은 「-」."""
    if "로트번호" not in c:
        return "-"
    lot = c.get("로트번호") or ""
    return "미연결" if not lot else (f"{lot} (추정)" if c.get("로트연결") == "연속추정" else lot)


def _case_rows(cases: list[dict]) -> list[list]:
    rows = []
    for c in cases:
        its = c["항목"]
        n = len(its)
        for i, it in enumerate(its):
            sp = (f"하 {_num(it['하한'])}" if it["방향"] == "하" and it["하한"] is not None
                  else f"상 {_num(it['상한'])}" if it["상한"] is not None else "")
            item = f"{_e(it['항목'])}({_e(it['방향'])}) {_num(it['값'])} · {sp}"
            if it["등급"] != c["등급"]:
                item += f' <span style="color:{ORANGE}">— 경보</span>'
            head = [(_e(c["처음_울림"][5:]), n), (_e(c["제품"]), n), (_e(c["공장"]), n), (_e(c["의뢰번호"]), n), (_e(_lot(c)), n)] if i == 0 \
                else [None, None, None, None, None]
            rows.append(head + [item])
    return rows


def _lot_rows(rows: list[dict]) -> list[list]:
    """로트 표(2026-12-16 사용자 결정 (나)) — 등급 · 로트 · 재질 · 공장 · 이탈 의뢰 / 전체 의뢰 · 검사 구성 · 부위(비고) · 걸린 항목 · 처음."""
    out = []
    for r in rows:
        g = r["등급"]
        col = ORANGE if g == "3σ 경보" else RED
        lot = r["로트번호"] or "미연결 · " + r["로트"].split("|")[1]
        out.append([f'<b style="color:{col}">{_e(g)}</b>', _e(lot), _e(r["제품"]), _e(r["공장"]),
                    f"{r['기간_이탈의뢰']} / {r['전체_의뢰']}", _e(r["검사_구성"]), _e(r["부위"]),
                    _e(" · ".join(r["걸린_항목"])), _e(r["처음"][5:])])
    return out


def _lot_monthly(monthly: list[dict], asof: str) -> tuple[str, str]:
    """로트 월별 표 — 올해 달(1월이면 전년도 12달) · 규격 이탈 로트(그중 3σ 이탈) · 3σ 경보 로트 · 규격 이탈 의뢰 · 3σ 건."""
    y, m = int(asof[:4]), int(asof[5:7])
    yr = y - 1 if m == 1 else y
    keys = [f"{yr}-{k:02d}" for k in range(1, 13)] + ([f"{y}-01"] if m == 1 else [])
    by = {r["달"]: r for r in monthly}
    rows = []
    for k in keys:
        r = by.get(k)
        if not r or "로트_규격_이탈_로트" not in r:
            continue
        cur = k == asof[:7]
        lab = (f"{int(k[:4])}년 " if m == 1 and cur else "") + f"{int(k[5:])}월" + (f" ({int(asof[8:10])}일까지)" if cur else "")
        cells = [lab, f"{r['로트_규격_이탈_로트']} ({r['로트_3σ_이탈_로트']})", r["로트_3σ_경보_로트"], r["규격이탈_의뢰"],
                 f"{r['이탈']} · {r['경보']}"]
        rows.append([f"<b>{_e(c)}</b>" if cur else _e(c) for c in cells])
    heads = ["월", "규격 이탈 로트 (그중 3σ 이탈)", "3σ 경보 로트", "규격 이탈 의뢰", "3σ 건 (이탈 · 경보)"]
    return f"{yr}년 월별 실적 (로트)", _table(heads, rows, right={1, 2, 3})


def _monthly(monthly: list[dict], asof: str) -> tuple[str, str]:
    """(제목, 표 HTML). 1월 = 전년도 12달 + 월평균 · 그 밖 = 올해 달 + 전년 월평균 한 줄."""
    y, m = int(asof[:4]), int(asof[5:7])
    by = {r["달"]: r for r in monthly}

    def row(lab, r, bold=False):
        cells = [lab, r["이탈"], r["경보"], f"{r['규격이탈_의뢰']} ({r['규격이탈_평균']} · {r['규격이탈_시료만']})"]
        return [f"<b>{_e(c)}</b>" if bold else _e(c) for c in cells]

    def avg_row(lab, ys):
        rs = [by[k] for k in ys if k in by]
        if not rs:
            return None
        a = lambda f: f"{sum(r[f] for r in rs) / len(rs):.1f}"
        return [f"<i>{_e(lab)}</i>", f"<i>{a('이탈')}</i>", f"<i>{a('경보')}</i>",
                f"<i>{a('규격이탈_의뢰')} ({a('규격이탈_평균')} · {a('규격이탈_시료만')})</i>"]

    heads = ["월", "이탈", "경보", "규격 이탈 의뢰 (평균도 이탈 · 시료 하나만)"]
    rows = []
    if m == 1:
        prev = [f"{y - 1}-{k:02d}" for k in range(1, 13)]
        rows += [row(f"{int(k[5:])}월", by[k]) for k in prev if k in by]
        tot = [by[k] for k in prev if k in by]
        if tot:
            rows.append([f"<b>합계</b>", f"<b>{sum(r['이탈'] for r in tot)}</b>", f"<b>{sum(r['경보'] for r in tot)}</b>",
                         f"<b>{sum(r['규격이탈_의뢰'] for r in tot)} ({sum(r['규격이탈_평균'] for r in tot)} · "
                         f"{sum(r['규격이탈_시료만'] for r in tot)})</b>"])
            rows.append(avg_row("월평균", prev))
        cur = f"{y}-01"
        if cur in by:
            rows.append(row(f"{y}년 1월 ({int(asof[8:10])}일까지)", by[cur], bold=True))
        title = f"{y - 1}년 월별 실적과 월평균"
    else:
        keys = [f"{y}-{k:02d}" for k in range(1, m + 1)]
        for k in keys:
            if k in by:
                rows.append(row(f"{int(k[5:])}월" + (f" ({int(asof[8:10])}일까지)" if k == keys[-1] else ""), by[k], bold=k == keys[-1]))
        pa = avg_row(f"{y - 1} 월평균", [f"{y - 1}-{k:02d}" for k in range(1, 13)])
        if pa:
            rows.append(pa)
        title = f"{y}년 월별 실적"
    return title, _table(heads, [r for r in rows if r], right={1, 2})


def subject_body(st: dict, spc: dict | None) -> tuple[str, str, bool]:
    """(제목, 본문, HTML 인가)."""
    day = st.get("날짜", "")
    res = st.get("결과", "")
    if res != "교체" or not spc:
        subj = f"[Futurem 3σ] {day} 갱신 {res} — 확인 필요"
        body = (f"{day} 매일 갱신 — {res}\n\n까닭: {st.get('까닭', '')}\n단계: {st.get('단계', '')}\n\n"
                "대시보드는 이전 데이터 그대로입니다. 기록: outputs/daily_status.json · outputs/daily/<날짜>/\n")
        if "EP" in st.get("까닭", ""):
            body += "평소 Edge 에서 EP 에 로그인한 뒤 다시 돌리면 됩니다(새 로그인 창은 띄우지 않았습니다).\n"
        return subj, body, False
    S = spc["summary"]
    asof = S["판정기준일"]
    mon = asof[:7]
    if spc.get("lots") is not None:
        return _lot_subject_body(st, spc)
    cases = [c for c in spc.get("cases", []) if c["달"] == mon]
    out_c = sorted([c for c in cases if c["등급"] == "이탈"], key=lambda c: c["처음_울림"])
    al_c = sorted([c for c in cases if c["등급"] == "경보"], key=lambda c: c["처음_울림"])
    pm = sorted([r for r in spc.get("plant_month", []) if r["달"] == mon],
                key=lambda r: (-r["이탈_의뢰"], -r["경보_의뢰"], r["제품"], r["공장"]))
    mrow = next((r for r in spc.get("monthly", []) if r["달"] == mon), None)
    n_r3 = mrow["규격이탈_의뢰"] if mrow else 0
    base = next((c[2] for c in st.get("관문", []) if c[0] == "데이터 기준일"), "")
    when = base.split("→")[-1].strip()[:10] if "→" in base else ""
    mm = int(asof[5:7])
    subj = f"[Futurem 3σ] {mm}월 누적 이탈 {len(out_c)} · 경보 {len(al_c)} — {asof[5:]} 갱신" + \
        (" — 문제없음" if not out_c and not al_c else "")
    rt = S.get("이탈가능성_표", {}).get("이탈")
    lead = spc.get("params", {}).get("이후_일", 28)
    h = ['<div style="font-family:맑은 고딕,Malgun Gothic,sans-serif;font-size:14px">',
         f"<p><b>{mm}월 누적 ({mon}-01 ~ {asof[5:]})</b> &nbsp;"
         f'<a href="{DASH}" style="font-size:13px">▶ 대시보드 열기 ({DASH})</a><br>'   # 12-16 사용자 — 첫 제목 옆 링크
         f"판정 기준일 {_e(asof[5:])} · 데이터 기준일 {_e(when[5:])} · {_e(st.get('검증', ''))} 통과 · 대시보드 교체됨</p>",
         f"<p>{_grade('이탈')} {len(out_c)} · {_grade('경보')} {len(al_c)} · 규격 이탈 의뢰 {n_r3}"
         + (f" (평균도 이탈 {mrow['규격이탈_평균']} · 시료 하나만 {mrow['규격이탈_시료만']})" if mrow else "") + "</p>"]
    if pm:
        h.append(f"<p><b>■ 제품 × 공장별 이번 달</b></p>")
        h.append(_table(["재질", "공장", "이탈 의뢰", "경보 의뢰", "걸린 항목"],
                        [[_e(r["제품"]), _e(r["공장"]), r["이탈_의뢰"], r["경보_의뢰"], _e(" · ".join(r["걸린_항목"]))] for r in pm],
                        right={2, 3}))
        h.append('<p style="font-size:12px;color:#495057">이탈 의뢰 = 이번 달 그 재질 · 공장에서 이탈이 울린 의뢰 수 · '
                 "경보 의뢰 = 경보만 울린 의뢰 수(같은 의뢰가 이탈에도 울렸으면 이탈로만)</p>")
    if out_c:
        h.append(f"<p><b>■ {_grade('이탈')} {len(out_c)}건 — 바로 조치하세요</b> (울린 점이 이미 규격 밖)</p>")
        h.append(_table(["처음 울림", "재질", "공장", "의뢰번호", "로트번호", "항목(방향) · 값 · 규격"], _case_rows(out_c)))
        if rt:
            h.append(f'<p style="font-size:12px;color:#495057">지난 1년 이탈 등급이 울린 뒤 {lead}일 안에 같은 단위에서 다시 '
                     f"이탈한 비율 {rt[0]}%(근거 {rt[1]}) · 「— 경보」 = 이탈 건 안의 경보 항목</p>")
    if al_c:
        h.append(f"<p><b>■ {_grade('경보')} {len(al_c)}건 — 이 제품을 확인해 보세요</b> (규격 안이지만 평소와 다른 값)</p>")
        h.append(_table(["처음 울림", "재질", "공장", "의뢰번호", "로트번호", "항목(방향) · 값 · 규격"], _case_rows(al_c)))
    if not out_c and not al_c:
        h.append("<p>이번 달 이탈 · 경보가 없습니다 — 문제없음</p>")
    title, tbl = _monthly(spc.get("monthly", []), asof)
    h.append(f"<p><b>■ {_e(title)}</b></p>" + tbl)
    h.append('<ul style="font-size:12px;color:#495057">'
             "<li>이탈 · 경보 건수 = 같은 재질 · 공장 · 항목 · 방향에서 7일 안에 이어 울린 것을 한 묶음으로 · 처음 울린 의뢰가 같은 묶음은 "
             "한 건 · 하나라도 이탈이면 이탈(대시보드와 같은 기준)</li>"
             "<li>경보는 「곧 이탈한다」는 예측이 아니라 「평소와 다른 값이 나왔다 — 원인을 확인해 보세요」라는 알림입니다</li>"
             f'<li>규격 이탈 의뢰 목록 · 관리도: 대시보드 첫 화면 「3σ 조기경보」 <a href="{DASH}">{DASH}</a></li></ul></div>')
    return subj, "".join(h), True


def _recycle_li(st: dict) -> str:
    """재생원료 수불 갱신 결과 한 줄(12-16 사용자 결정 — 실패하면 지난 판 유지)."""
    r = st.get("재생원료") or {}
    if not r:
        return ""
    if r.get("결과") == "갱신":
        return f"<li>재생원료 수불(파연와 · 폐배토, SAP): {_e('·'.join(r.get('받은_달', [])))} 다시 받아 갱신 · 기준일 {_e(r.get('기준일', ''))}</li>"
    return f'<li style="color:{ORANGE}">재생원료 수불(SAP) 갱신 안 됨 — 지난 판 그대로 · {_e(str(r.get("까닭", ""))[:160])}</li>'


def _lot_subject_body(st: dict, spc: dict) -> tuple[str, str, bool]:
    """로트 중심 메일(2026-12-16 사용자 결정 (나)) — 숫자 = 로트 · 셈은 spc_alarm_pipeline.lot_view(대시보드와 같은 함수)."""
    if str(PROJECT) not in sys.path:
        sys.path.insert(0, str(PROJECT))
    from analysis_pipeline.spc_alarm_pipeline import lot_view, lot_counts
    S = spc["summary"]
    asof = S["판정기준일"]
    mon = asof[:7]
    mm = int(asof[5:7])
    rows = lot_view(spc["lots"], mon + "-01")
    lc = lot_counts(rows)
    cases = [c for c in spc.get("cases", []) if c["달"] == mon]
    n_out, n_al = sum(c["등급"] == "이탈" for c in cases), sum(c["등급"] == "경보" for c in cases)
    base = next((c[2] for c in st.get("관문", []) if c[0] == "데이터 기준일"), "")
    when = base.split("→")[-1].strip()[:10] if "→" in base else ""
    quiet = not lc["규격_이탈_로트"] and not lc["3σ_경보_로트"]
    subj = (f"[Futurem 3σ] {mm}월 누적 규격 이탈 로트 {lc['규격_이탈_로트']}(3σ 이탈 {lc['3σ_이탈_로트']}) · "
            f"3σ 경보 로트 {lc['3σ_경보_로트']} — {asof[5:]} 갱신" + (" — 문제없음" if quiet else ""))
    h = ['<div style="font-family:맑은 고딕,Malgun Gothic,sans-serif;font-size:14px">',
         f"<p><b>{mm}월 누적 ({mon}-01 ~ {asof[5:]})</b> &nbsp;"
         f'<a href="{DASH}" style="font-size:13px">▶ 대시보드 열기 ({DASH})</a><br>'   # 12-16 사용자 — 첫 제목 옆 링크
         f"판정 기준일 {_e(asof[5:])} · 데이터 기준일 {_e(when[5:])} · {_e(st.get('검증', ''))} 통과 · 대시보드 교체됨</p>",
         f'<p><b style="color:{RED}">규격 이탈 로트 {lc["규격_이탈_로트"]}</b> (그중 3σ 이탈 {lc["3σ_이탈_로트"]}) · '
         f'<b style="color:{ORANGE}">3σ 경보 로트 {lc["3σ_경보_로트"]}</b><br>'
         f'<span style="font-size:12px;color:#495057">규격 이탈 로트들의 규격 이탈 의뢰 {lc["규격_이탈_의뢰"]}건 · '
         f"3σ 건(같은 항목 7일 묶음 · 의뢰 기준) 이탈 {n_out} · 경보 {n_al}"
         + (f" · 로트 미연결 의뢰 {lc['미연결']}" if lc["미연결"] else "") + "</span></p>"]
    pm = sorted([r for r in spc.get("lot_plant_month", []) if r["달"] == mon],
                key=lambda r: (-r["규격_이탈_로트"], -r["3σ_이탈_로트"], -r["3σ_경보_로트"], r["제품"], r["공장"]))
    if pm:
        h.append("<p><b>■ 제품 × 공장별 이번 달 (로트)</b></p>")
        h.append(_table(["재질", "공장", "규격 이탈 로트", "그중 3σ 이탈", "3σ 경보 로트", "규격 이탈 의뢰", "걸린 항목"],
                        [[_e(r["제품"]), _e(r["공장"]), r["규격_이탈_로트"], r["3σ_이탈_로트"], r["3σ_경보_로트"], r["규격_이탈_의뢰"],
                          _e(" · ".join(r["걸린_항목"]))] for r in pm], right={2, 3, 4, 5}))
    bad = [r for r in rows if r["등급"] != "3σ 경보"]
    warn = [r for r in rows if r["등급"] == "3σ 경보"]
    heads = ["등급", "로트번호", "재질", "공장", "이탈 의뢰 / 전체 의뢰", "검사 구성", "부위(비고)", "걸린 항목", "처음"]
    if bad:
        h.append(f'<p><b>■ <span style="color:{RED}">규격 이탈 로트 {len(bad)}</span> — 3σ 이탈 {lc["3σ_이탈_로트"]} · '
                 f"한 시료만 규격 밖 {len(bad) - lc['3σ_이탈_로트']}</b> (3σ 이탈 = 의뢰의 1·2차 평균이 규격 밖 · 바로 조치)</p>")
        h.append(_table(heads, _lot_rows(bad)))
    if warn:
        h.append(f'<p><b>■ <span style="color:{ORANGE}">3σ 경보 로트 {len(warn)}</span> — 이 로트를 확인해 보세요</b> '
                 "(규격 안이지만 평소와 다른 값)</p>")
        h.append(_table(heads, _lot_rows(warn)))
    if quiet:
        h.append("<p>이번 달 규격 이탈 · 3σ 경보 로트가 없습니다 — 문제없음</p>")
    title, tbl = _lot_monthly(spc.get("monthly", []), asof)
    h.append(f"<p><b>■ {_e(title)}</b></p>" + tbl)
    h.append('<ul style="font-size:12px;color:#495057">'
             "<li>규격 이탈 로트 = 이 기간 제품검사에서 규격 밖 시료(1·2차 중 하나라도)가 나온 로트 · 3σ 이탈 로트는 그 안에 든다 · "
             "3σ 경보 로트 = 규격 이탈 로트는 빼고 경보가 울린 로트(대시보드와 같은 셈)</li>"
             "<li>이탈 의뢰 = 이 기간 그 로트의 규격 이탈 의뢰 · 전체 의뢰 = 그 로트의 모든 제품검사 의뢰(기간 상관없음 · 합격 포함 · "
             "재검사 · 부위별 검사 포함) · 부위 = 비고 글에서 읽음</li>"
             "<li>경보는 「곧 이탈한다」는 예측이 아니라 「평소와 다른 값이 나왔다 — 원인을 확인해 보세요」라는 알림입니다</li>"
             f'<li>로트의 의뢰 목록 · 관리도: 대시보드 「품질분석」 첫 칸 「3σ 조기경보」 → 로트별 <a href="{DASH}">{DASH}</a></li>'
             + _recycle_li(st) + "</ul></div>")
    return subj, "".join(h), True


_EP_FILE: list = []   # 한 번 세운 세션 파일을 메일 세 걸음(임시저장 · 미리보기 · 보내기)이 함께 쓴다


def _session_ok(f: str) -> bool:
    done = subprocess.run([sys.executable, "-X", "utf8", "-I", str(MAIL), "session"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120,
                          env={**_os.environ, "PYTHONIOENCODING": "utf-8", "MAILBOX_COOKIES": f})
    return done.returncode == 0 and "살아 있다" in done.stdout


def _ep_env() -> dict:
    """수집 · 재생원료와 같은 EP 세션(ep_guard.refresh — 평소 Edge 쿠키 → 예약만 사람 없는 자동 로그인)을 MAILBOX_COOKIES 로 넘긴다.
    12-17: 메일 스킬 자신의 세션이 끊겨 있으면 수집이 서도 메일이 실패할 수 있어 맞춤. 못 세우면 그대로(스킬 자신의 세션)."""
    env = {**_os.environ, "PYTHONIOENCODING": "utf-8",
           # 12-21 사용자 결정 — 그룹 주소로 보내 웹메일이 「수신인 20명 이상」 경고를 띄우면 이 메일만 「예」(스킬 company-mail draft_send.js)
           "DRAFT_SEND_ACCEPT_BULK": "1"}
    if not _EP_FILE:
        try:
            if str(PROJECT) not in sys.path:
                sys.path.insert(0, str(PROJECT))
            from analysis_pipeline.collect import ep_guard
            f = str(ep_guard.refresh())
            # 평소 Edge 옛 쿠키가 메일 서버에서 죽어 있으면(로그아웃 뒤 디스크에 남은 쿠키) 예약 실행은 자동 로그인 세션으로(12-17)
            if not _session_ok(f) and _os.environ.get(ep_guard.AUTO_ENV) == "1":
                f = str(ep_guard.auto_session("메일 서버가 평소 Edge 쿠키를 거절"))
            _EP_FILE.append(f)
        except Exception:  # noqa: BLE001 — 세션을 못 세워도 스킬 자신의 세션으로 한 번 해 본다
            _EP_FILE.append("")
    if _EP_FILE[0]:
        env["MAILBOX_COOKIES"] = _EP_FILE[0]
    return env


def _mail(*args: str) -> dict:
    done = subprocess.run([sys.executable, "-X", "utf8", "-I", str(MAIL), *args, "--json"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300, env=_ep_env())
    txt = done.stdout.strip()
    try:
        out = json.loads(txt if txt.startswith("{") else txt.splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        out = {"code": done.returncode, "said": (done.stdout + done.stderr)[-600:]}
    out.setdefault("code", done.returncode)
    return out


def load_spc(st: dict) -> dict | None:
    run = (st.get("run") or {}).get("폴더")
    p = PROJECT / "outputs" / run / "alarm" / "spc_alarm.json" if run else None
    return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None


def send(st: dict, out_dir: Path, draft_only: bool, spc: dict | None = None) -> dict:
    """반환 {"단계", "결과", "unid", "말"}. 실패해도 예외를 안 낸다 — 매일 갱신을 멈추지 않는다."""
    if not TO_FILE.exists():
        return {"결과": "안 보냄", "말": f"받는 사람 파일 없음 {TO_FILE}"}
    subj, body, is_html = subject_body(st, spc if spc is not None else load_spc(st))
    out_dir.mkdir(parents=True, exist_ok=True)
    bf = out_dir / ("mail_body.html" if is_html else "mail_body.txt")
    bf.write_text(body, encoding="utf-8")
    def has(f: Path) -> bool:
        return f.exists() and any(l.split("#")[0].strip() for l in f.read_text(encoding="utf-8").splitlines())
    if is_html:   # 정상 갱신 = 사용자 지정 제목 · 받는 사람 + 참조 + 숨은참조
        subj = SUBJECT
        who = ["--to-file", str(TO_FILE)] + (["--cc-file", str(CC_FILE)] if has(CC_FILE) else []) + \
              (["--bcc-file", str(BCC_FILE)] if has(BCC_FILE) else [])
    else:         # 실패 · 관문 막힘 = 관리하는 사람에게만(없으면 받는 사람 파일)
        who = ["--to-file", str(ADMIN_FILE if has(ADMIN_FILE) else TO_FILE)]
    d = _mail("draft", "new", "--subject", subj, "--html-file" if is_html else "--body-file", str(bf), *who)
    said = d.get("said", "")
    unid = d.get("unid") or (re.search(r"\b([0-9A-F]{32})\b", said or "") or [None, None])[1]
    if d.get("code") != 0 or not unid:
        return {"단계": "임시저장", "결과": "실패", "말": (said or str(d))[-400:], "제목": subj}
    if draft_only:
        return {"단계": "임시저장", "결과": "저장(안 보냄)", "unid": unid, "제목": subj}
    p = _mail("preview-send", unid)
    # 확인 열쇠 = preview-send 글의 「확인 열쇠: <열쇠>」(12-15 시험 — 「--confirm <열쇠>」 꼴이 아니다)
    key = p.get("confirm") or p.get("key") or (re.search(r"확인 열쇠:\s*([0-9a-fA-F]+)", p.get("said", "")) or [None, None])[1]
    if p.get("code") != 0 or not key:
        return {"단계": "보내기 미리보기", "결과": "실패", "unid": unid, "말": p.get("said", str(p))[-400:], "제목": subj}
    s = _mail("send-draft", unid, "--confirm", key)
    return {"단계": "보내기", "결과": "보냄" if s.get("code") == 0 else "실패", "unid": unid,
            "말": s.get("said", "")[-300:], "제목": subj}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", default=str(PROJECT / "outputs" / "daily_status.json"))
    ap.add_argument("--spc", help="spc_alarm.json(기본 = 상태 파일의 run)")
    ap.add_argument("--draft-only", action="store_true")
    ap.add_argument("--html", help="본문을 이 파일로만 쓰고 아무것도 안 보냄(보기)")
    a = ap.parse_args()
    st = json.loads(Path(a.status).read_text(encoding="utf-8"))
    spc = json.loads(Path(a.spc).read_text(encoding="utf-8")) if a.spc else load_spc(st)
    if a.html:
        subj, body, _h = subject_body(st, spc)
        Path(a.html).write_text(f"<!-- {subj} -->\n{body}", encoding="utf-8")
        print(subj)
        return 0
    r = send(st, PROJECT / "outputs" / "daily" / st["날짜"].replace("-", ""), a.draft_only, spc)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r.get("결과") in ("보냄", "저장(안 보냄)") else 1


if __name__ == "__main__":
    sys.exit(main())
