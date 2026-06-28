"""카카오뱅크 거래내역 매핑.

샘플 수령 후 ``column_map`` 확정. 예상 컬럼: 거래일시 / 적요(받는분/메모) /
거래금액 또는 출금/입금 / 잔액.
"""

from .base import BANK_IN_KEYWORDS

ISSUER = "카카오뱅크"
CONFIG = {
    "source": "bank",
    "column_map": None,
    "in_keywords": BANK_IN_KEYWORDS,
}
