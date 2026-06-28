"""발급사(카드사/은행)별 파싱 설정 레지스트리.

각 per-issuer 모듈(``card_shinhan`` 등)이 ``ISSUER`` 와 ``CONFIG`` 를 정의하고,
여기서 하나의 ``ISSUERS`` 딕셔너리로 모은다. ``load()`` 가 단일 진입점이다.
정확한 컬럼명은 샘플 엑셀 수령 후 각 모듈의 ``column_map`` 에 채워 확정한다.
"""

from __future__ import annotations

from typing import Any

from . import (
    base,
    bank_kakao,
    bank_shinhan,
    bank_toss,
    card_hyundai,
    card_shinhan,
)

# 입금 키워드(공통)는 base 에 정의되어 있다.
BANK_IN_KEYWORDS = base.BANK_IN_KEYWORDS

_MODULES = [card_shinhan, card_hyundai, bank_shinhan, bank_kakao, bank_toss]

ISSUERS: dict[str, dict[str, Any]] = {m.ISSUER: m.CONFIG for m in _MODULES}
# 토스 모듈의 일반 은행 폴백 추가
ISSUERS[bank_toss.GENERIC["issuer"]] = {
    "source": bank_toss.GENERIC["source"],
    "column_map": bank_toss.GENERIC["column_map"],
    "in_keywords": bank_toss.GENERIC["in_keywords"],
}

CARD_ISSUERS = [k for k, v in ISSUERS.items() if v["source"] == "card"]
BANK_ISSUERS = [k for k, v in ISSUERS.items() if v["source"] == "bank"]


def load(file: Any, *, issuer: str, person: str, sheet: int | str = 0):
    """레지스트리 설정을 적용해 파일을 캐논 DataFrame으로 로드."""
    if issuer not in ISSUERS:
        raise ValueError(f"알 수 없는 발급사: {issuer}. 등록된 값: {list(ISSUERS)}")
    cfg = ISSUERS[issuer]
    return base.load_file(
        file,
        source=cfg["source"],
        issuer=issuer,
        person=person,
        column_map=cfg.get("column_map"),
        in_keywords=cfg.get("in_keywords"),
        sheet=sheet,
    )
