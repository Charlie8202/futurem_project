"""스키마 계약 기반 원본 로더.

원본 Excel/CSV의 기대 구조를 schemas/<name>.json 에 이름으로 명시하고,
실제 파일의 헤더를 읽어 이름으로 매칭한다.

- 열이 이동했으면 자동으로 새 위치를 사용하고 경고만 남긴다.
- 기대한 헤더 이름을 못 찾으면 즉시 중단하고 실제 헤더 목록과 수정 위치를 알려준다.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import openpyxl


class SchemaError(RuntimeError):
    """원본 구조가 스키마 계약과 맞지 않을 때."""


# MES 에서 정렬한 채 내려받으면 헤더 끝에 '▲1'·'▼2' 같은 정렬 표시가 붙는다.
_SORT_MARK = re.compile(r"\s*[▲▼]\s*\d*\s*$")


def norm(value) -> str:
    """헤더/셀 텍스트 정규화: 모든 공백(줄바꿈 포함)을 단일 공백으로.

    헤더 끝의 정렬 표시(MES 화면에서 정렬한 채 내려받으면 '▲1'·'▼2' 가 붙는다)는
    같은 열을 다른 이름으로 만들므로 제거한다.
    """
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return _SORT_MARK.sub("", text).strip()


def combine_headers(header_rows: list) -> list[str]:
    """다중 행 헤더를 결합한다.

    - 첫 행: 왼쪽 값으로 전방 전파 (병합 셀 대응)
    - 이후 행: 값이 있으면 '__' 로 이어 붙임
    - 같은 이름이 반복되면 '__2', '__3' … 을 붙여 유일하게 만든다
    2행 헤더에서는 기존 group1 combined_headers 와 동일한 결과.
    """
    rows = [list(r) for r in header_rows]
    ncol = max((len(r) for r in rows), default=0)
    rows = [r + [None] * (ncol - len(r)) for r in rows]

    top = rows[0][:]
    current = None
    for i, value in enumerate(top):
        if value is not None and norm(value):
            current = norm(value)
        top[i] = current

    seen: Counter = Counter()
    out: list[str] = []
    for idx in range(ncol):
        parts = [top[idx] or f"열{idx + 1}"]
        for lower in rows[1:]:
            value = lower[idx]
            if value is not None and norm(value):
                parts.append(norm(value))
        name = parts[0] if len(parts) == 1 else parts[0] + "__" + "__".join(parts[1:])
        seen[name] += 1
        out.append(name if seen[name] == 1 else f"{name}__{seen[name]}")
    return out


def to_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_datetime(value):
    if isinstance(value, datetime):
        return value
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


class Table:
    """한 원본 파일의 데이터. 역할 이름으로 열에 접근한다."""

    def __init__(self, name, path, sheet, headers, rows, excel_rows, role_index, warnings):
        self.name = name
        self.path = str(path)
        self.file = Path(path).name
        self.sheet = sheet
        self.headers = headers
        self.rows = rows                      # list[tuple]  (원본 값 그대로, 값 있는 행만)
        self.excel_rows = excel_rows          # list[int]    (rows 와 평행한 원본 행 번호)
        self._role_index = role_index         # {역할: 열 인덱스}
        self._header_index = {h: i for i, h in enumerate(headers)}
        self.warnings = warnings

    def iter_rows(self):
        """(원본행번호, 값튜플) 쌍을 순회."""
        return zip(self.excel_rows, self.rows)

    def has_role(self, role: str) -> bool:
        return role in self._role_index

    def index(self, role: str) -> int:
        return self._role_index[role]

    def header_index(self, header: str):
        return self._header_index.get(norm(header))

    def value(self, row: tuple, role: str):
        return row[self._role_index[role]]

    def text(self, row: tuple, role: str) -> str:
        if role not in self._role_index:
            return ""
        return norm(row[self._role_index[role]]) if row[self._role_index[role]] is not None else ""

    def column(self, role: str) -> list:
        i = self._role_index[role]
        return [r[i] for r in self.rows]


def _resolve_roles(name, headers, roles_spec, path, assert_headers=()):
    header_pos = {h: i for i, h in enumerate(headers)}
    role_index, warnings, errors = {}, [], []
    for role, spec in roles_spec.items():
        if isinstance(spec, str):
            spec = {"header": spec}
        want = norm(spec["header"])
        required = spec.get("required", True)
        if want in header_pos:
            pos = header_pos[want]
            role_index[role] = pos
            exp = spec.get("expected_index")
            if exp is not None and exp != pos:
                warnings.append(
                    f"{name}/{getattr(path, 'name', path)}: 역할 '{role}'(\"{want}\") 위치 {exp} → {pos} 이동, 자동 반영"
                )
        elif required:
            errors.append(f"  · 역할 '{role}': 기대 헤더 \"{want}\" 를 찾을 수 없음")
    for header in assert_headers:
        if norm(header) not in header_pos:
            errors.append(f"  · 필수 헤더 \"{norm(header)}\" 없음")
    if errors:
        listing = "\n".join(f"    [{i}] {h}" for i, h in enumerate(headers))
        raise SchemaError(
            f"[스키마 불일치] {name} :: {getattr(path, 'name', path)}\n"
            + "\n".join(errors)
            + f"\n  실제 헤더 {len(headers)}개:\n{listing}\n"
            f"  → analysis_pipeline/schemas/{name}.json 의 roles 항목을 실제 이름으로 수정하세요."
        )
    return role_index, warnings


def _row_has_value(values) -> bool:
    return any(v not in (None, "") for v in values)


def load_xlsx(path: Path, schema: dict, log=print) -> Table:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[schema["sheet"]] if schema.get("sheet") else wb.active
    header_rows_n = schema["header_rows"]
    raw = list(ws.iter_rows(min_row=1, max_row=max(header_rows_n), values_only=True))
    headers = combine_headers([raw[i - 1] for i in header_rows_n])
    min_cols = schema.get("min_columns")
    if min_cols and len(headers) < min_cols:
        raise SchemaError(f"{schema['name']} :: {path.name}: 열 수 {len(headers)} < 최소 {min_cols}")
    role_index, warnings = _resolve_roles(
        schema["name"], headers, schema["roles"], path, schema.get("assert_headers", [])
    )
    start = schema["data_start_row"]
    rows, excel_rows = [], []
    for excel_row, values in enumerate(ws.iter_rows(min_row=start, values_only=True), start=start):
        if not _row_has_value(values):
            continue
        # 끝쪽 빈 칸이 잘려 머리글보다 짧은 행은 머리글 폭에 맞춰 None 으로 채운다
        # (openpyxl 로 다시 쓴 사본 등 — 값은 바꾸지 않는다)
        if len(values) < len(headers):
            values = tuple(values) + (None,) * (len(headers) - len(values))
        rows.append(tuple(values))
        excel_rows.append(excel_row)
    wb.close()
    for w in warnings:
        log("경고: " + w)
    return Table(schema["name"], path, ws.title, headers, rows, excel_rows, role_index, warnings)


def load_csv(path: Path, schema: dict, log=print) -> Table:
    encoding = schema.get("encoding", "utf-8")
    with open(path, encoding=encoding, newline="") as fh:
        reader = list(csv.reader(fh))
    header_rows_n = schema["header_rows"]
    headers = combine_headers([reader[i - 1] for i in header_rows_n])
    role_index, warnings = _resolve_roles(
        schema["name"], headers, schema["roles"], path, schema.get("assert_headers", [])
    )
    start = schema["data_start_row"]
    rows, excel_rows = [], []
    for line_no, values in enumerate(reader[start - 1:], start=start):
        if not any(norm(c) for c in values):
            continue
        rows.append(tuple(values))
        excel_rows.append(line_no)
    for w in warnings:
        log("경고: " + w)
    return Table(schema["name"], path, path.name, headers, rows, excel_rows, role_index, warnings)


def load_source(files, schema: dict, log=print) -> list[Table]:
    """스키마에 해당하는 모든 파일을 로드한다. DB 원본(core/db_source.DbSource)이면 DB 에서 같은 Table 을 짓는다(B2)."""
    from analysis_pipeline.core import db_source
    files = list(files)
    if not files:
        raise SchemaError(f"{schema['name']}: 대상 파일이 없습니다 (패턴 확인).")
    if all(isinstance(f, db_source.DbSource) for f in files):
        return [db_source.build_table(f, schema, log) for f in files]
    if any(isinstance(f, db_source.DbSource) for f in files):
        raise SchemaError(f"{schema['name']}: DB 원본과 파일 원본이 섞였다 — config.db_sources 확인")
    files = [Path(f) for f in files]
    loader = load_csv if schema.get("kind") == "csv" else load_xlsx
    return [loader(path, schema, log) for path in files]
