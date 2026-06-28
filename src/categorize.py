"""가맹점명/적요 → 카테고리 분류 (키워드 규칙 기반).

한국 카드/은행 내역의 가맹점명에 흔히 등장하는 키워드로 카테고리를 추정한다.
규칙에 안 걸리면 '기타'. 규칙은 ``CATEGORY_RULES`` 에 (카테고리, [키워드...]) 로
추가하면 된다 — 위에서부터 먼저 매칭되는 카테고리를 사용한다.
"""

from __future__ import annotations

import re
from typing import Optional

import pandas as pd

DEFAULT_CATEGORY = "기타"

# (카테고리, 키워드 목록). 순서가 우선순위.
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("식비/외식", [
        "식당", "김밥", "분식", "치킨", "피자", "버거", "맥도날드", "롯데리아",
        "버거킹", "스타벅스", "커피", "카페", "베이커리", "파리바게뜨", "뚜레쥬르",
        "배달", "배민", "요기요", "쿠팡이츠", "food", "cafe", "restaurant",
    ]),
    ("마트/장보기", [
        "마트", "이마트", "홈플러스", "롯데마트", "코스트코", "하나로", "농협",
        "슈퍼", "시장", "마켓컬리", "쿠팡", "ssg", "gs더프레시", "노브랜드",
    ]),
    ("편의점", ["편의점", "gs25", "cu", "세븐일레븐", "이마트24", "미니스톱"]),
    ("교통/주유", [
        "주유", "주유소", "gs칼텍스", "sk에너지", "s-oil", "현대오일",
        "택시", "카카오t", "지하철", "버스", "코레일", "ktx", "철도", "하이패스",
        "주차", "통행료", "tmoney", "교통",
    ]),
    ("통신", ["skt", "kt", "lg유플러스", "lgu", "통신", "요금", "헬로", "알뜰폰"]),
    ("주거/공과금", [
        "관리비", "전기", "한국전력", "가스", "도시가스", "수도", "상수도",
        "월세", "임대료", "관리사무소", "아파트",
    ]),
    ("쇼핑", [
        "쿠팡", "11번가", "지마켓", "g마켓", "옥션", "위메프", "티몬", "무신사",
        "올리브영", "다이소", "백화점", "아울렛", "유니클로", "자라", "ssg닷컴",
        "네이버페이", "naverpay",
    ]),
    ("의료/건강", [
        "병원", "의원", "치과", "한의원", "약국", "약품", "클리닉", "메디",
        "피부과", "정형외과", "내과", "건강", "헬스", "피트니스", "필라테스",
    ]),
    ("문화/여가", [
        "cgv", "롯데시네마", "메가박스", "영화", "넷플릭스", "netflix", "유튜브",
        "youtube", "스포티", "멜론", "게임", "스팀", "steam", "도서", "교보문고",
        "yes24", "알라딘", "노래방", "pc방",
    ]),
    ("여행/숙박", [
        "호텔", "모텔", "펜션", "에어비앤비", "airbnb", "야놀자", "여기어때",
        "아고다", "agoda", "익스피디아", "항공", "대한항공", "아시아나", "여행",
    ]),
    ("교육", ["학원", "교육", "강의", "클래스", "대학교", "등록금", "도서관"]),
    ("보험/금융", [
        "보험", "생명", "화재", "손해보험", "카드", "대출", "이자", "수수료",
        "증권", "은행",
    ]),
    ("이체/송금", ["이체", "송금", "보냄", "받는분", "atm", "출금"]),
    ("미용", ["미용", "헤어", "네일", "왁싱", "뷰티", "에스테틱"]),
    ("반려동물", ["펫", "동물병원", "애견", "반려"]),
]


def categorize(merchant: Optional[str]) -> str:
    """가맹점명/적요 문자열을 카테고리로 분류."""
    if not merchant or (isinstance(merchant, float) and pd.isna(merchant)):
        return DEFAULT_CATEGORY
    text = re.sub(r"[\s]+", "", str(merchant)).lower()
    if not text:
        return DEFAULT_CATEGORY
    for category, keywords in CATEGORY_RULES:
        for kw in keywords:
            if kw.lower() in text:
                return category
    return DEFAULT_CATEGORY


def categorize_df(df: pd.DataFrame, *, column: str = "merchant") -> pd.DataFrame:
    """DataFrame 의 merchant 컬럼으로 category 컬럼을 채운 새 DataFrame 반환."""
    out = df.copy()
    out["category"] = out[column].map(categorize)
    return out
