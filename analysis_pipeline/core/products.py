"""제품 판별과 shape 추출.

제품별 코드 체계를 config.json 의 products 블록으로 선언하고, 원본 코드에서
제품명과 shape 을 분리한다. 제품이 늘어도 이 모듈을 고치지 않고 config 만 늘린다.

코드 체계 (제품별 접두어)
- G3·G4 자재코드 : <g34>_<shape>        예) M-25FR_10806, MY-H53_2376
- G2 배합코드    : <g2>-<shape>-<접미>  예) F25FR-10806-PH12, FYH53-2376-KY22
- 입도 재질코드  : <psd>                예) MM-25FR, MMY-H53
- 혼련 재질코드  : <knead>              예) MM-25FR_2, MMY-H53_2

G2 의 shape 은 구분자가 '/' 이고 G3·G4 는 '-' 인 경우가 있다(10814/2 ↔ 10814-2).
표준 shape 은 기존 방식대로 G3·G4 자재코드를 근거로 삼는다.
"""
from __future__ import annotations

import re

# 기존 동작 유지용 기본값 (config 에 products 가 없을 때)
DEFAULT_PRODUCTS = {
    "M-25FR": {"g34": "M-25FR", "g2": "F25FR", "psd": "MM-25FR", "knead": "MM-25FR_2"},
}

# G2 배합코드 접미사는 제품·공정에 따라 늘어난다(PH12·KY12·KY22·PMT2 …).
# 목록을 고정하지 않고 '마지막 '-' 뒤 토큰' 으로 일반화한다.
_G2_SPLIT = re.compile(r"^(?P<prefix>[A-Z0-9]+)-(?P<shape>.+)-(?P<extra>[A-Z0-9]+)$")


def product_table(cfg: dict) -> dict:
    """config.products (없으면 기본값)."""
    table = cfg.get("products")
    if not isinstance(table, dict) or not table:
        return dict(DEFAULT_PRODUCTS)
    return table


def excluded_products(cfg: dict) -> list[str]:
    """통계에서 제외하고 '확인필요' 로 남길 제품명 (예: MY-H53R)."""
    table = cfg.get("excluded_products") or {}
    if isinstance(table, dict):
        return list(table.keys())
    return [str(v) for v in table]


def _excluded_specs(cfg: dict) -> dict:
    """제외 제품의 역할별 접두어. 목록으로 선언되면 이름을 그대로 접두어로 본다."""
    table = cfg.get("excluded_products") or {}
    if isinstance(table, dict):
        return table
    return {str(v): {"g34": str(v), "psd": str(v)} for v in table}


def _by_role(cfg: dict, role: str) -> list[tuple[str, str]]:
    """(접두어, 제품명) 목록. 긴 접두어 우선 — MY-H53R 이 MY-H53 보다 먼저 매칭."""
    pairs = []
    for name, spec in product_table(cfg).items():
        prefix = (spec or {}).get(role)
        if prefix:
            pairs.append((str(prefix), name))
    for name, spec in _excluded_specs(cfg).items():
        prefix = (spec or {}).get(role)
        if prefix:
            pairs.append((str(prefix), name))
    return sorted(pairs, key=lambda p: len(p[0]), reverse=True)


def split_material(cfg: dict, code: str) -> tuple[str, str]:
    """G3·G4 자재코드 → (제품명, shape). 미해석은 ("", "").

    제품 접두어가 config 에 있고 '_' 로 shape 이 이어질 때만 분해한다.
    """
    text = (code or "").strip()
    if not text:
        return "", ""
    for prefix, name in _by_role(cfg, "g34"):
        if text.startswith(prefix + "_"):
            return name, text[len(prefix) + 1:]
    return "", ""


def split_recipe(cfg: dict, code: str) -> tuple[str, str, str]:
    """G2 배합코드 → (제품명, 원본 shape, 접미사). 미해석은 ("", "", "")."""
    text = (code or "").strip()
    if not text:
        return "", "", ""
    match = _G2_SPLIT.match(text)
    if not match:
        return "", "", ""
    prefix = match.group("prefix")
    for known, name in _by_role(cfg, "g2"):
        if prefix == known:
            return name, match.group("shape"), match.group("extra")
    return "", match.group("shape"), match.group("extra")


def product_of_psd(cfg: dict, code: str) -> str:
    """입도 재질코드 → 제품명. 미해석은 ""."""
    text = (code or "").strip()
    if not text:
        return ""
    for prefix, name in _by_role(cfg, "psd"):
        if text == prefix:
            return name
    return ""


def product_of_knead(cfg: dict, code: str) -> str:
    """혼련 재질코드 → 제품명. 미해석은 ""."""
    text = (code or "").strip()
    if not text:
        return ""
    for prefix, name in _by_role(cfg, "knead"):
        if text == prefix:
            return name
    return ""


def model_products(cfg: dict) -> list[str]:
    """예측 모델·조기 경보 학습 대상 제품. config.model_products, 없으면 products 전체.

    2026-11-25: 분석(통계) 대상은 넓히되 모델 범위는 M-25FR · MY-H53 로 고정(사용자 결정).
    """
    v = cfg.get("model_products")
    return [str(x) for x in v] if v else list(product_table(cfg).keys())


def is_excluded(cfg: dict, product: str) -> bool:
    """통계 제외 대상인지 (확인필요 로 보존하되 수치 통계에서 뺀다)."""
    return product in set(excluded_products(cfg))


# 설비명에서 공장을 뽑는다. 예) "B7 성형 #4 3600T VOP(Laeis)" → "B7",
# "B6성형 3600 VOP" → "B6" (공백 유무가 섞여 있다).
_PLANT = re.compile(r"^\s*(B\d)")


def plant_of(equipment_name: str) -> str:
    """성형기·설비명 → 공장 코드(B5·B6·B7). 못 읽으면 ""."""
    m = _PLANT.match(str(equipment_name or ""))
    return m.group(1) if m else ""


def resolve_specs(spec_doc: dict, product: str) -> dict:
    """제품에 적용할 품질 규격. 규격이 확정되지 않은 제품은 {}.

    quality_specs.json 구조
    - specs       : 기준 제품 규격
    - by_product  : 제품별 덮어쓰기. {} = 기준 제품과 동일, 미선언 = 미확정,
                    항목을 null 로 두면 그 제품의 검사 항목이 아니거나 규격이 없다
                    (기준 규격을 물려받지 않고 판정에서 뺀다)
    - product_pending : 규격 미확정 사유 (적합 판정하지 않음)

    대시보드와 파이프라인이 같은 판정을 쓰도록 이 함수를 공유한다.
    """
    base = spec_doc.get("specs") or {}
    by_product = spec_doc.get("by_product") or {}
    pending = spec_doc.get("product_pending") or {}
    if not product:
        return base
    if product not in by_product:
        # 선언이 전혀 없는 제품: pending 에 있으면 미확정, 없으면 기준 규격
        return {} if product in pending else base
    override = by_product.get(product) or {}
    if not override:
        return {} if product in pending else base
    merged = dict(base)
    merged.update(override)
    # null 로 둔 항목은 그 제품의 규격이 아니다 (예: MY-H53 열간곡강도·Al2O3·SiO2)
    return {k: v for k, v in merged.items() if v}
