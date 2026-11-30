"""DRM 원본의 추출 JSON(drm_extract.ps1) → 실행용 평문 사본(xlsx·csv) 재구성 + 셀 값 해시.

왜 필요한가
- 사내 Fasoo DRM 이 작업 폴더 원본을 감싸 파서(openpyxl·csv)가 못 읽는다. 커밋본이 있는 원본은
  core/snapshot.py 가 git 커밋본(평문)을 쓴다. **커밋되지 않은 DRM 원본**(2026-11 새 MES 다운로드)은
  커밋본이 없으므로 Excel 읽기 전용으로 셀 값을 뽑아(.json — 감기지 않는 꼴) 두고, 실행 때마다 그 값으로
  스냅숏 안에 평문 사본을 다시 만든다. 하위 단계(openpyxl·csv 로 읽는 코드)는 고치지 않는다.

재구성 규칙 (값을 바꾸지 않는다)
- xlsx: 셀 값을 그대로 쓴다. 정수인 double 은 int 로 둔다 — openpyxl 이 커밋본에서 읽는 꼴(int)과 같게.
  MES 원본은 날짜·시각을 글자로 내보내므로(커밋본 22개 날짜형 셀 0, 2026-11-25 확인) 글자 그대로 둔다.
- csv: Excel 을 모든 열 글자로 열어 뽑은 원문을 cp949 로 다시 쓴다(기상청 CSV 원래 인코딩).
  끝의 빈 열은 원본 머리글 열 수에 맞춰 보존한다.

셀 값 해시(cell_hash): 행·열 순서대로 값을 정규화(None→"", 정수 double→정수 글자)해 SHA-256.
파일 바이트 해시는 DRM 이 다시 감쌀 때마다 바뀌므로 쓸 수 없다 — 내용이 같은지는 이 값으로 본다.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import openpyxl


def _cell(v):
    if isinstance(v, float) and v.is_integer() and abs(v) < 2**53:
        return int(v)
    return v


def load_extract(path: Path) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = d.get("rows") or []
    # Windows PowerShell 5 의 ConvertTo-Json 은 배열을 {"value":[...],"Count":n} 로 감쌀 때가 있다
    rows = [r["value"] if isinstance(r, dict) and "value" in r else r for r in rows]
    if rows and not isinstance(rows[0], list):      # 1행짜리
        rows = [rows]
    d["rows"] = rows
    return d


def _norm_text(v) -> str:
    if v is None:
        return ""
    v = _cell(v)
    return str(v)


def cell_hash(rows) -> str:
    h = hashlib.sha256()
    for r in rows:
        h.update(("\x1f".join(_norm_text(v) for v in r)).encode("utf-8"))
        h.update(b"\x1e")
    return h.hexdigest()


def write_xlsx(rows, dst: Path, first_row: int = 1, first_col: int = 1) -> None:
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Sheet1")
    pad = [None] * (first_col - 1)
    for _ in range(first_row - 1):
        ws.append([])
    for r in rows:
        ws.append(pad + [_cell(v) for v in r])
    wb.save(dst)


def write_csv(rows, dst: Path) -> None:
    with open(dst, "w", encoding="cp949", newline="") as fh:
        w = csv.writer(fh, lineterminator="\r\n")
        for r in rows:
            w.writerow(["" if v is None else str(v) for v in r])


def materialize(extract_json: Path, dst: Path, transform=None) -> dict:
    """추출 JSON 하나 → dst 평문 사본. (행수, 열수, 셀 값 해시[, 변환 건수]) 반환.

    transform(rows) -> (rows, 건수표) 를 주면 양식을 바꿔 쓴다(예: 후공정 검사 All → 기존 G4 양식).
    셀 값 해시는 **변환 전 원본 값**으로 계산한다 — 원본 동일성 확인용이다.
    """
    d = load_extract(extract_json)
    rows = d["rows"]
    raw_hash = cell_hash(rows)
    counts = None
    if transform is not None:
        rows, counts = transform(rows)
        d["first_row"], d["first_col"] = 1, 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    if d.get("kind") == "csv":
        write_csv(rows, dst)
    else:
        write_xlsx(rows, dst, d.get("first_row", 1), d.get("first_col", 1))
    out = {"rows": len(rows), "cols": max((len(r) for r in rows), default=0), "cell_hash": raw_hash}
    if counts is not None:
        out["transform_counts"] = dict(counts)
    return out
