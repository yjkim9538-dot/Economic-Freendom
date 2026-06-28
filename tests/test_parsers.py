"""파서 정규화 · 중복 탐지 · 투자 수익률 단위 테스트."""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from src import dedup, investments
from src.categorize import categorize
from src.parsers import base


# ----------------------- base 파서 -----------------------

def test_parse_amount():
    assert base.parse_amount("1,200원") == 1200
    assert base.parse_amount("₩3,000") == 3000
    assert base.parse_amount("-5000") == -5000
    assert base.parse_amount("") is None
    assert base.parse_amount(None) is None


def test_parse_datetime_with_separate_time():
    dt = base.parse_datetime("2026-06-15", "14:30")
    assert dt == datetime(2026, 6, 15, 14, 30)
    assert base.parse_datetime("2026/06/15").hour == 0


def test_detect_header_and_normalize_card():
    # 상단에 안내문 2줄이 붙은 전형적 카드 엑셀 모사
    raw = pd.DataFrame([
        ["신한카드 이용내역", None, None],
        ["조회기간: 2026-06-01 ~ 2026-06-30", None, None],
        ["거래일자", "이용하신곳", "거래금액"],
        ["2026-06-02", "스타벅스 강남", "5,500"],
        ["2026-06-03", "GS25 역삼", "3,200"],
    ])
    result = base.normalize(raw, source="card", issuer="신한카드", person="김용진")
    assert result.detected_header_row == 2
    assert len(result.df) == 2
    assert result.df.iloc[0]["amount"] == 5500
    assert result.df.iloc[0]["merchant"] == "스타벅스 강남"
    assert (result.df["flow"] == "out").all()


def test_bank_deposit_vs_withdrawal():
    raw = pd.DataFrame([
        ["거래일시", "내용", "출금액", "입금액"],
        ["2026-06-05 09:00", "월세 이체", "500000", ""],
        ["2026-06-25 10:00", "급여", "", "3000000"],
    ])
    res = base.normalize(raw, source="bank", issuer="신한은행", person="송채린",
                         in_keywords=base.BANK_IN_KEYWORDS)
    out_rows = res.df[res.df["flow"] == "out"]
    in_rows = res.df[res.df["flow"] == "in"]
    assert out_rows.iloc[0]["amount"] == 500000
    assert in_rows.iloc[0]["amount"] == 3000000


# ----------------------- 카테고리 -----------------------

def test_categorize():
    assert categorize("스타벅스 강남점") == "식비/외식"
    assert categorize("GS25 역삼") == "편의점"
    assert categorize("이마트 성수") == "마트/장보기"
    assert categorize("알 수 없는 상호 12345") == "기타"


# ----------------------- 중복 탐지 -----------------------

def _txn(idx, source, dt, amount, merchant, flow="out"):
    return {
        "datetime": dt, "date": dt.date() if dt else None, "amount": amount,
        "merchant": merchant, "source": source, "issuer": "x", "person": "김용진",
        "category": None, "flow": flow, "raw": {},
    }


def test_find_duplicates_matches_close_pair():
    df = pd.DataFrame([
        _txn(0, "card", datetime(2026, 6, 10, 12, 0), 50000, "한우집"),
        _txn(1, "bank", datetime(2026, 6, 10, 12, 5), 50000, "한우집 이체"),
        _txn(2, "card", datetime(2026, 6, 11, 9, 0), 3000, "편의점"),
    ]).reset_index(drop=True)
    pairs = dedup.find_duplicates(df, time_window_min=24 * 60)
    assert len(pairs) == 1
    assert pairs[0].card_idx == 0 and pairs[0].bank_idx == 1
    assert pairs[0].score >= 0.6


def test_net_spending_excludes_confirmed_duplicate():
    df = pd.DataFrame([
        _txn(0, "card", datetime(2026, 6, 10, 12, 0), 50000, "한우집"),
        _txn(1, "bank", datetime(2026, 6, 10, 12, 5), 50000, "한우집 이체"),
    ]).reset_index(drop=True)
    s_no = dedup.net_spending(df, confirmed_bank_idx=set())
    assert s_no["net_total"] == 100000  # 중복 제외 안하면 이중 집계
    s_yes = dedup.net_spending(df, confirmed_bank_idx={1})
    assert s_yes["net_total"] == 50000  # 은행 출금 제외
    assert s_yes["duplicate_total"] == 50000


def test_no_duplicate_when_amount_differs():
    df = pd.DataFrame([
        _txn(0, "card", datetime(2026, 6, 10, 12, 0), 50000, "한우집"),
        _txn(1, "bank", datetime(2026, 6, 10, 12, 1), 12000, "택시"),
    ]).reset_index(drop=True)
    assert dedup.find_duplicates(df) == []


# ----------------------- 투자 수익률 -----------------------

def test_investment_metrics_and_summary():
    holdings = pd.DataFrame([
        # 국내주식: 10주 * 10,000 매입 -> 12,000 현재 = +20%
        {"name": "삼성전자", "quantity": 10, "avg_price": 10000,
         "current_price": 12000, "currency": "KRW"},
        # 미국주식: 5주 * $100 -> $90 = -10%
        {"name": "AAPL", "quantity": 5, "avg_price": 100,
         "current_price": 90, "currency": "USD"},
    ])
    h = investments.normalize_holdings(
        holdings, account="토스증권", person="송채린", asset_type="stock")
    summary = investments.portfolio_summary(h, usd_krw=1000.0)

    krw = summary["by_currency"]["KRW"]
    assert krw["pnl"] == 20000        # (12000-10000)*10
    assert round(krw["return_pct"], 1) == 20.0

    usd = summary["by_currency"]["USD"]
    assert usd["pnl"] == -50          # (90-100)*5
    assert round(usd["return_pct"], 1) == -10.0

    # 원화 환산: KRW +20,000, USD -50*1000 = -50,000 -> 합 -30,000
    assert summary["krw"]["pnl"] == -30000


def test_investment_uses_given_pnl_for_cfd():
    # CFD: 손익이 직접 주어지면 그대로 사용
    holdings = pd.DataFrame([
        {"name": "XAUUSD", "quantity": 1, "avg_price": 2000,
         "current_price": 2000, "pnl_given": 350, "currency": "USD"},
    ])
    h = investments.normalize_holdings(
        holdings, account="Eightcap", person="김용진", asset_type="cfd",
        default_currency="USD")
    m = investments.compute_metrics(h)
    assert m.iloc[0]["pnl"] == 350
