"""신한은행 거래내역 매핑.

은행 거래는 출금(이체)만 지출로 집계한다. 입금/이자/급여 등은 ``in_keywords`` 로
입금 분류. 예상 컬럼: 거래일자 / 거래시간 / 적요(내용) / 출금(원) / 입금(원) / 잔액.
"""

from .base import BANK_IN_KEYWORDS

ISSUER = "신한은행"
CONFIG = {
    "source": "bank",
    "column_map": None,
    "in_keywords": BANK_IN_KEYWORDS,
}
