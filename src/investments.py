"""투자 보유종목 → 평가손익(미실현 수익률) 계산.

지원 소스:
- **토스증권**(송채린): 국내(KRW)/미국(USD) 주식 보유종목 현황 표
  (종목 / 수량 / 평균단가 / 현재가).
- **Eightcap CFD**(김용진): 포털 내보내기 (심볼 / 수량 / 진입가 / 현재가 / 손익).
  CFD 는 손익(Profit)이 직접 주어지면 그대로 사용하고, 없으면 가격으로 계산.

수익률 기준은 **평가손익(현재 보유)**: 평가금액 − 매입금액 = 평가손익,
수익률 = 평가손익 / 매입금액.

USD 자산은 통화별로 분리 표시하고, 입력한 환율로 원화 환산 합계도 함께 제공한다.
"""

from __future__ import annotations

import io
import re
from typing import Any, Optional

import pandas as pd

from .parsers.base import _normalize_key, parse_amount  # 재사용

# 보유종목 캐논 스키마
HOLDING_COLUMNS = [
    "account",        # '토스증권' | 'Eightcap'
    "person",         # 김용진 | 송채린
    "asset_type",     # 'stock' | 'cfd'
    "symbol",         # 종목코드/심볼
    "name",           # 종목명
    "quantity",       # 수량 (float)
    "avg_price",      # 평균 매입단가 (float)
    "current_price",  # 현재가 (float)
    "currency",       # 'KRW' | 'USD'
    "pnl_given",      # 소스가 직접 준 손익 (있으면 우선 사용), 없으면 None
]

# 보유종목 표 컬럼 동의어
HOLDING_SYNONYMS: dict[str, list[str]] = {
    "symbol": ["종목코드", "코드", "심볼", "symbol", "ticker", "종목번호"],
    "name": ["종목명", "종목", "상품명", "name", "상품", "instrument", "이름"],
    "quantity": ["보유수량", "수량", "잔고수량", "quantity", "qty", "volume",
                 "lots", "size", "계약수"],
    "avg_price": ["평균단가", "매입단가", "평단", "매입가", "평균매입단가",
                  "avgprice", "openprice", "진입가", "매수평균가", "averageprice"],
    "current_price": ["현재가", "시장가", "평가단가", "currentprice", "marketprice",
                      "lastprice", "종가", "현재가격"],
    "pnl": ["평가손익", "손익", "수익", "profit", "pnl", "unrealizedpl",
            "평가손익금액", "손익금액"],
    "currency": ["통화", "currency", "ccy"],
}


def _read_table(file: Any) -> pd.DataFrame:
    name = str(getattr(file, "name", "") or (file if isinstance(file, str) else "")).lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        data = file.read() if hasattr(file, "read") else open(file, "rb").read()
        for enc in ("utf-8-sig", "cp949", "euc-kr", "utf-8"):
            try:
                return pd.read_csv(io.BytesIO(data), dtype=str, encoding=enc)
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
        return pd.read_csv(io.BytesIO(data), dtype=str, encoding="latin-1")
    engine = "xlrd" if name.endswith(".xls") else "openpyxl"
    return pd.read_excel(file, dtype=str, engine=engine)


def _match(canon_key: str, columns: list[str]) -> Optional[str]:
    cands = [_normalize_key(c) for c in HOLDING_SYNONYMS.get(canon_key, [])]
    norm = {c: _normalize_key(c) for c in columns}
    for col, n in norm.items():
        if n in cands:
            return col
    for cand in sorted(cands, key=len, reverse=True):
        for col, n in norm.items():
            if cand and cand in n:
                return col
    return None


def _to_float(value: Any) -> Optional[float]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "-"}:
        return None
    neg = s.startswith("-") or s.startswith("(")
    s = re.sub(r"[^0-9.]", "", s)
    if not s or s == ".":
        return None
    try:
        n = float(s)
    except ValueError:
        return None
    return -n if neg else n


def normalize_holdings(
    raw: pd.DataFrame,
    *,
    account: str,
    person: str,
    asset_type: str,
    default_currency: str = "KRW",
    column_map: Optional[dict[str, str]] = None,
) -> pd.DataFrame:
    """보유종목 표를 캐논 스키마로 정규화.

    column_map 이 주어지면 우선 사용하고, 없는 키는 동의어 사전으로 채운다.
    이미 정규화된(캐논 컬럼을 가진) DataFrame 이 들어오면 그대로 통과시킨다.
    """
    if set(["name", "quantity", "avg_price", "current_price"]).issubset(raw.columns):
        df = raw.copy()
    else:
        cols = [str(c).strip() for c in raw.columns]
        raw = raw.copy()
        raw.columns = cols
        cmap = dict(column_map or {})
        for key in ("symbol", "name", "quantity", "avg_price", "current_price",
                    "pnl", "currency"):
            if key not in cmap:
                m = _match(key, cols)
                if m:
                    cmap[key] = m
        df = pd.DataFrame()
        df["symbol"] = raw[cmap["symbol"]] if "symbol" in cmap else ""
        df["name"] = raw[cmap["name"]] if "name" in cmap else raw.get("", "")
        df["quantity"] = raw[cmap["quantity"]].map(_to_float) if "quantity" in cmap else None
        df["avg_price"] = raw[cmap["avg_price"]].map(_to_float) if "avg_price" in cmap else None
        df["current_price"] = raw[cmap["current_price"]].map(_to_float) if "current_price" in cmap else None
        df["pnl_given"] = raw[cmap["pnl"]].map(_to_float) if "pnl" in cmap else None
        if "currency" in cmap:
            df["currency"] = raw[cmap["currency"]].map(
                lambda x: "USD" if "usd" in str(x).lower() or "$" in str(x) or "달러" in str(x)
                else ("KRW" if str(x).strip() else None)
            )
        else:
            df["currency"] = None

    df["account"] = account
    df["person"] = person
    df["asset_type"] = asset_type
    if "pnl_given" not in df.columns:
        df["pnl_given"] = None
    if "currency" not in df.columns or df["currency"].isna().all():
        df["currency"] = default_currency
    df["currency"] = df["currency"].fillna(default_currency)
    if "symbol" not in df.columns:
        df["symbol"] = ""

    # 종목명 없는 빈 행 제거
    df = df[df["name"].astype(str).str.strip() != ""].reset_index(drop=True)
    return df[HOLDING_COLUMNS]


def load_holdings(
    file: Any,
    *,
    account: str,
    person: str,
    asset_type: str,
    default_currency: str = "KRW",
    column_map: Optional[dict[str, str]] = None,
) -> pd.DataFrame:
    raw = _read_table(file)
    return normalize_holdings(
        raw, account=account, person=person, asset_type=asset_type,
        default_currency=default_currency, column_map=column_map,
    )


def compute_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """매입금액/평가금액/평가손익/수익률 컬럼을 추가."""
    out = df.copy()
    qty = pd.to_numeric(out["quantity"], errors="coerce")
    avg = pd.to_numeric(out["avg_price"], errors="coerce")
    cur = pd.to_numeric(out["current_price"], errors="coerce")
    out["cost"] = (qty * avg)
    out["value"] = (qty * cur)
    # 손익: 소스가 직접 준 값이 있으면 우선, 없으면 평가금액 - 매입금액
    given = pd.to_numeric(out["pnl_given"], errors="coerce")
    out["pnl"] = given.where(given.notna(), out["value"] - out["cost"])
    # CFD 등 평가금액이 없고 손익만 있는 경우 value 보정
    out["value"] = out["value"].where(out["value"].notna(), out["cost"] + out["pnl"])
    out["return_pct"] = (out["pnl"] / out["cost"]).where(out["cost"].abs() > 0) * 100
    return out


def to_krw(df: pd.DataFrame, usd_krw: float) -> pd.DataFrame:
    """통화별 금액을 원화로 환산한 *_krw 컬럼 추가."""
    out = df.copy()
    rate = out["currency"].map(lambda c: usd_krw if str(c).upper() == "USD" else 1.0)
    for col in ("cost", "value", "pnl"):
        if col in out.columns:
            out[f"{col}_krw"] = out[col] * rate
    return out


def portfolio_summary(df: pd.DataFrame, usd_krw: float) -> dict[str, Any]:
    """통화별 분리 합계 + 원화 환산 통합 합계."""
    m = compute_metrics(df)
    m = to_krw(m, usd_krw)

    by_currency = {}
    for ccy, g in m.groupby("currency"):
        cost = float(g["cost"].sum())
        val = float(g["value"].sum())
        pnl = float(g["pnl"].sum())
        by_currency[str(ccy)] = {
            "cost": cost,
            "value": val,
            "pnl": pnl,
            "return_pct": (pnl / cost * 100) if cost else 0.0,
        }

    cost_krw = float(m["cost_krw"].sum())
    val_krw = float(m["value_krw"].sum())
    pnl_krw = float(m["pnl_krw"].sum())
    return {
        "by_currency": by_currency,
        "krw": {
            "cost": cost_krw,
            "value": val_krw,
            "pnl": pnl_krw,
            "return_pct": (pnl_krw / cost_krw * 100) if cost_krw else 0.0,
            "usd_krw": usd_krw,
        },
        "detail": m,
    }
