"""카드 지출과 은행 출금(현금 이체) 사이의 중복(이중 집계) 탐지.

같은 한 건의 지출이 카드 내역과 은행 출금 양쪽에 잡히면 합산 시 이중 계산된다.
세 가지 신호의 가중합으로 '중복 의심 쌍'을 찾는다.

- **금액 일치**: 정확히 같으면 1.0, 상대 차이가 클수록 0 으로 감쇠.
- **시간 근접도**: 두 거래 일시 차이가 작을수록 높음(사용자가 말한 "시간 겹치는 정도").
  설정한 윈도우(기본 1일) 안에서 선형 감쇠.
- **가맹점/적요 유사도**: rapidfuzz 부분 일치 점수.

자동으로 제외하지 않고 후보를 돌려주어, 사용자가 UI 에서 확정/해제하게 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

try:
    from rapidfuzz import fuzz
    _HAS_RAPIDFUZZ = True
except ImportError:  # 폴백: rapidfuzz 미설치 시 단순 포함 비교
    _HAS_RAPIDFUZZ = False

# 가중치 (합 = 1.0)
W_AMOUNT = 0.5
W_TIME = 0.3
W_MERCHANT = 0.2

DEFAULT_TIME_WINDOW_MIN = 24 * 60   # 1일
DEFAULT_AMOUNT_TOL = 0.0            # 상대 허용오차 (0 = 정확 일치만 만점)
DEFAULT_THRESHOLD = 0.6


@dataclass
class DuplicatePair:
    card_idx: int
    bank_idx: int
    score: float
    amount_card: int
    amount_bank: int
    merchant_card: str
    merchant_bank: str
    minutes_apart: Optional[float]


def _amount_score(a: int, b: int, tol: float) -> float:
    if a == b:
        return 1.0
    hi = max(abs(a), abs(b)) or 1
    rel = abs(a - b) / hi
    if tol > 0 and rel <= tol:
        return 1.0
    # 상대 차이 10% 에서 0 점이 되도록 감쇠
    return max(0.0, 1.0 - rel / 0.10)


def _time_score(ta, tb, window_min: float) -> tuple[float, Optional[float]]:
    if ta is None or tb is None or pd.isna(ta) or pd.isna(tb):
        return 0.5, None  # 시간 정보 없으면 중립
    minutes = abs((ta - tb).total_seconds()) / 60.0
    if minutes > window_min:
        return 0.0, minutes
    return max(0.0, 1.0 - minutes / window_min), minutes


def _merchant_score(a: str, b: str) -> float:
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return 0.0
    if _HAS_RAPIDFUZZ:
        return fuzz.partial_ratio(a, b) / 100.0
    a_l, b_l = a.lower(), b.lower()
    return 1.0 if (a_l in b_l or b_l in a_l) else 0.0


def find_duplicates(
    df: pd.DataFrame,
    *,
    time_window_min: float = DEFAULT_TIME_WINDOW_MIN,
    amount_tol: float = DEFAULT_AMOUNT_TOL,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[DuplicatePair]:
    """카드 지출 ↔ 은행 출금 사이의 중복 의심 쌍을 점수순으로 반환.

    각 카드 거래는 가장 높은 점수의 은행 거래 하나와만 매칭(1:1 그리디).
    """
    out = df[df["flow"] == "out"]
    cards = out[out["source"] == "card"]
    banks = out[out["source"] == "bank"]
    if cards.empty or banks.empty:
        return []

    pairs: list[DuplicatePair] = []
    used_bank: set[int] = set()

    # 점수 높은 매칭부터 확정하기 위해 모든 후보를 모아 정렬
    candidates: list[DuplicatePair] = []
    for ci, c in cards.iterrows():
        for bi, b in banks.iterrows():
            a_s = _amount_score(int(c["amount"]), int(b["amount"]), amount_tol)
            if a_s == 0.0:
                continue  # 금액이 너무 다르면 후보 제외 (가지치기)
            t_s, minutes = _time_score(c["datetime"], b["datetime"], time_window_min)
            m_s = _merchant_score(c["merchant"], b["merchant"])
            score = W_AMOUNT * a_s + W_TIME * t_s + W_MERCHANT * m_s
            if score >= threshold:
                candidates.append(DuplicatePair(
                    card_idx=ci, bank_idx=bi, score=round(score, 4),
                    amount_card=int(c["amount"]), amount_bank=int(b["amount"]),
                    merchant_card=str(c["merchant"]), merchant_bank=str(b["merchant"]),
                    minutes_apart=round(minutes, 1) if minutes is not None else None,
                ))

    candidates.sort(key=lambda p: p.score, reverse=True)
    used_card: set[int] = set()
    for p in candidates:
        if p.card_idx in used_card or p.bank_idx in used_bank:
            continue
        used_card.add(p.card_idx)
        used_bank.add(p.bank_idx)
        pairs.append(p)
    return pairs


def duplicates_to_frame(pairs: list[DuplicatePair]) -> pd.DataFrame:
    """중복 의심 쌍을 표시/편집용 DataFrame 으로."""
    return pd.DataFrame([{
        "확정": True,
        "점수": p.score,
        "카드_가맹점": p.merchant_card,
        "카드_금액": p.amount_card,
        "은행_적요": p.merchant_bank,
        "은행_금액": p.amount_bank,
        "시간차(분)": p.minutes_apart,
        "card_idx": p.card_idx,
        "bank_idx": p.bank_idx,
    } for p in pairs])


def net_spending(
    df: pd.DataFrame,
    confirmed_bank_idx: Optional[set[int]] = None,
) -> dict[str, int]:
    """카드 합계 / 은행 출금 합계 / 중복 제외 순지출을 계산.

    confirmed_bank_idx: 카드와 중복으로 확정된 은행 거래의 인덱스 집합.
    해당 은행 출금액은 순지출에서 제외(카드 쪽에 이미 잡혀 있으므로).
    """
    confirmed_bank_idx = confirmed_bank_idx or set()
    out = df[df["flow"] == "out"]
    card_total = int(out[out["source"] == "card"]["amount"].sum())
    bank_total = int(out[out["source"] == "bank"]["amount"].sum())
    dup_total = int(
        out[(out["source"] == "bank") & (out.index.isin(confirmed_bank_idx))]["amount"].sum()
    )
    return {
        "card_total": card_total,
        "bank_total": bank_total,
        "duplicate_total": dup_total,
        "net_total": card_total + bank_total - dup_total,
    }
