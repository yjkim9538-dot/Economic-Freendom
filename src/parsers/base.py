"""엑셀/CSV 거래내역을 캐논(canonical) 거래 스키마로 정규화하는 공통 로직.

한국 카드사·은행 표준 다운로드 파일은 상단에 안내문/요약행이 붙고 카드사·은행마다
컬럼명이 제각각이다. 여기서는

1) 데이터가 실제로 시작하는 **헤더 행을 자동 탐지**하고,
2) **동의어 사전**으로 다양한 컬럼명을 캐논 컬럼으로 매핑하며,
3) 금액·일시를 일관된 타입으로 정규화한다.

issuer 전용 컬럼 매핑(``card_shinhan`` 등)은 동의어 사전 위에 우선 적용되고,
모르는 양식이 와도 동의어 사전으로 폴백해 깨지지 않는다.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import pandas as pd
from dateutil import parser as date_parser

# 은행 거래내역에서 '지출(출금)'이 아닌 '입금/환급'으로 봐야 하는 적요 키워드
BANK_IN_KEYWORDS = ["이자", "급여", "월급", "환급", "캐시백", "입금", "배당"]

# 캐논 거래 스키마 컬럼
CANON_COLUMNS = [
    "datetime",   # 거래 일시 (tz-naive datetime)
    "date",       # 거래 날짜 (date)
    "amount",     # 금액 (int, 원). 지출/출금은 양수로 저장
    "merchant",   # 가맹점명 / 적요 / 내용
    "source",     # 'card' | 'bank'
    "issuer",     # 신한카드 / 현대카드 / 신한은행 ...
    "person",     # 김용진 | 송채린
    "category",   # 자동 분류된 카테고리
    "flow",       # 'out'(지출/출금) | 'in'(입금/환급)
    "raw",        # 원본 행 (dict) — 디버깅/추적용
]

# 캐논 컬럼별 동의어. 소문자/공백제거 후 부분일치로 매칭한다.
SYNONYMS: dict[str, list[str]] = {
    "datetime": [
        "이용일시", "거래일시", "승인일시", "거래일자", "이용일자", "승인일자",
        "거래일", "이용일", "매출일자", "사용일자", "거래시간", "일시", "날짜",
        "transactiondate", "date", "datetime",
    ],
    "time": ["이용시간", "거래시각", "승인시간", "시간", "time"],
    "amount": [
        "이용금액", "승인금액", "출금금액", "출금액", "거래금액", "결제금액",
        "사용금액", "매출금액", "금액", "출금", "amount", "withdrawal", "출금(원)",
    ],
    "deposit": ["입금금액", "입금액", "입금", "deposit", "입금(원)"],
    "merchant": [
        "가맹점명", "가맹점", "이용하신곳", "사용처", "적요", "내용", "거래내용",
        "받는분", "보내는분", "메모", "상호", "description", "memo", "내역",
    ],
    "balance": ["잔액", "거래후잔액", "balance", "잔액(원)"],
    "category": ["업종", "카테고리", "분류", "이용구분", "category"],
}


@dataclass
class ParseResult:
    df: pd.DataFrame
    issuer: str
    person: str
    source: str
    detected_header_row: int
    column_map: dict[str, str]  # 캐논 -> 원본 컬럼명


def _normalize_key(s: Any) -> str:
    """컬럼명 비교용 정규화: 소문자 + 공백/괄호/특수문자 제거."""
    return re.sub(r"[\s()\[\]/.\-_]+", "", str(s).strip().lower())


def _read_raw(file: Any, sheet: int | str = 0) -> pd.DataFrame:
    """확장자에 맞춰 헤더 없이 통째로 읽는다 (헤더 자동탐지 전 단계)."""
    name = getattr(file, "name", "") or (file if isinstance(file, str) else "")
    name = str(name).lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        # 한국 금융 CSV는 cp949 인코딩이 흔하다
        data = file.read() if hasattr(file, "read") else open(file, "rb").read()
        for enc in ("utf-8-sig", "cp949", "euc-kr", "utf-8"):
            try:
                return pd.read_csv(io.BytesIO(data), header=None, dtype=str, encoding=enc)
            except (UnicodeDecodeError, pd.errors.ParserError):
                continue
        return pd.read_csv(io.BytesIO(data), header=None, dtype=str, encoding="latin-1")
    engine = "xlrd" if name.endswith(".xls") else "openpyxl"
    return pd.read_excel(file, sheet_name=sheet, header=None, dtype=str, engine=engine)


def detect_header_row(raw: pd.DataFrame, max_scan: int = 30) -> int:
    """날짜/금액 관련 키워드가 가장 많이 등장하는 행을 헤더로 본다."""
    keywords = set()
    for cands in SYNONYMS.values():
        keywords.update(_normalize_key(k) for k in cands)

    best_row, best_score = 0, -1
    for i in range(min(max_scan, len(raw))):
        cells = [_normalize_key(c) for c in raw.iloc[i].tolist() if pd.notna(c)]
        if not cells:
            continue
        score = sum(
            1 for c in cells if any(kw and kw in c for kw in keywords)
        )
        # 헤더 행은 보통 비어있지 않은 셀이 여러 개다
        if score > best_score and score >= 2:
            best_row, best_score = i, score
    return best_row


def _match_column(canon_key: str, columns: list[str]) -> Optional[str]:
    """동의어 사전으로 캐논 컬럼에 해당하는 원본 컬럼명을 찾는다."""
    norm_cols = {col: _normalize_key(col) for col in columns}
    cands = [_normalize_key(c) for c in SYNONYMS.get(canon_key, [])]
    # 1) 완전 일치 우선
    for col, ncol in norm_cols.items():
        if ncol in cands:
            return col
    # 2) 부분 일치 (긴 후보부터)
    for cand in sorted(cands, key=len, reverse=True):
        for col, ncol in norm_cols.items():
            if cand and cand in ncol:
                return col
    return None


def parse_amount(value: Any) -> Optional[int]:
    """'1,200원', '₩1200', '-3000' 등을 정수(원)로. 빈 값은 None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    if not s or s in {"-", "nan", "None"}:
        return None
    neg = "-" in s or "(" in s
    digits = re.sub(r"[^0-9]", "", s)
    if not digits:
        return None
    n = int(digits)
    return -n if neg else n


def parse_datetime(date_val: Any, time_val: Any = None) -> Optional[datetime]:
    """날짜(+선택적 시간)를 datetime으로. 시간 없으면 00:00."""
    if date_val is None or (isinstance(date_val, float) and pd.isna(date_val)):
        return None
    s = str(date_val).strip()
    if not s or s.lower() in {"nan", "none"}:
        return None
    if time_val is not None and not (isinstance(time_val, float) and pd.isna(time_val)):
        ts = str(time_val).strip()
        if ts and ts.lower() not in {"nan", "none"} and ":" not in s:
            s = f"{s} {ts}"
    try:
        return date_parser.parse(s, yearfirst=True, dayfirst=False)
    except (ValueError, OverflowError, TypeError):
        return None


def normalize(
    raw: pd.DataFrame,
    *,
    source: str,
    issuer: str,
    person: str,
    column_map: Optional[dict[str, str]] = None,
    in_keywords: Optional[list[str]] = None,
) -> ParseResult:
    """헤더 자동탐지 → 컬럼 매핑 → 캐논 스키마 DataFrame 생성.

    column_map: issuer 전용 매핑 {캐논키: 원본컬럼명}. 주어지면 우선 사용하고
                없는 키는 동의어 사전으로 채운다.
    in_keywords: merchant/적요에 이 단어가 있으면 flow='in'(입금)으로 분류.
    """
    header_row = detect_header_row(raw)
    header = [str(c).strip() for c in raw.iloc[header_row].tolist()]
    body = raw.iloc[header_row + 1 :].copy()
    body.columns = header
    body = body.dropna(how="all")

    column_map = dict(column_map or {})
    for key in ("datetime", "time", "amount", "deposit", "merchant"):
        if key not in column_map:
            found = _match_column(key, header)
            if found is not None:
                column_map[key] = found

    dt_col = column_map.get("datetime")
    time_col = column_map.get("time")
    amt_col = column_map.get("amount")
    dep_col = column_map.get("deposit")
    mer_col = column_map.get("merchant")

    rows: list[dict[str, Any]] = []
    for _, r in body.iterrows():
        dt = parse_datetime(r.get(dt_col) if dt_col else None,
                            r.get(time_col) if time_col else None)
        out_amt = parse_amount(r.get(amt_col)) if amt_col else None
        in_amt = parse_amount(r.get(dep_col)) if dep_col else None
        merchant = str(r.get(mer_col, "") or "").strip() if mer_col else ""

        # 출금/입금 판정
        if out_amt and out_amt != 0:
            amount, flow = abs(out_amt), "out"
        elif in_amt and in_amt != 0:
            amount, flow = abs(in_amt), "in"
        else:
            continue  # 금액 없는 행은 스킵

        if in_keywords and any(k in merchant for k in in_keywords):
            flow = "in"

        if dt is None and not merchant and amount == 0:
            continue

        rows.append({
            "datetime": dt,
            "date": dt.date() if dt else None,
            "amount": int(amount),
            "merchant": merchant,
            "source": source,
            "issuer": issuer,
            "person": person,
            "category": None,
            "flow": flow,
            "raw": r.to_dict(),
        })

    df = pd.DataFrame(rows, columns=CANON_COLUMNS)
    return ParseResult(
        df=df, issuer=issuer, person=person, source=source,
        detected_header_row=header_row, column_map=column_map,
    )


def load_file(
    file: Any,
    *,
    source: str,
    issuer: str,
    person: str,
    column_map: Optional[dict[str, str]] = None,
    in_keywords: Optional[list[str]] = None,
    sheet: int | str = 0,
) -> pd.DataFrame:
    """파일(경로/버퍼)을 읽어 캐논 스키마 DataFrame을 반환하는 단일 진입점."""
    raw = _read_raw(file, sheet=sheet)
    result = normalize(
        raw, source=source, issuer=issuer, person=person,
        column_map=column_map, in_keywords=in_keywords,
    )
    return result.df
