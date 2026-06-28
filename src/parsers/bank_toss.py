"""토스뱅크/기타 은행 거래내역 매핑.

토스뱅크 외 일반 은행도 동의어 사전으로 폴백 처리한다. 샘플 수령 후 정밀화.
예상 컬럼: 거래일시 / 적요(보낸분/메모) / 출금 / 입금 / 잔액.
"""

from .base import BANK_IN_KEYWORDS

ISSUER = "토스뱅크"
CONFIG = {
    "source": "bank",
    "column_map": None,
    "in_keywords": BANK_IN_KEYWORDS,
}

# 등록되지 않은 일반 은행용 폴백
GENERIC = {
    "issuer": "기타은행",
    "source": "bank",
    "column_map": None,
    "in_keywords": BANK_IN_KEYWORDS,
}
