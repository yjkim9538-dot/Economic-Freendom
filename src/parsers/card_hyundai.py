"""현대카드 이용내역 매핑.

샘플 수령 후 ``column_map`` 확정. 예상 컬럼: 이용일 / 이용가맹점 / 이용금액 / 매입상태.
"""

ISSUER = "현대카드"
CONFIG = {
    "source": "card",
    "column_map": None,
}
