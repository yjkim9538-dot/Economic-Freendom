# CLAUDE.md

부부(김용진·송채린) 가계 지출 시각화 Streamlit 앱. 카드/은행 엑셀을 업로드하면
지출을 시각화하고 현금 이체를 분리 집계하며 카드↔은행 이중 집계를 탐지한다.

## 구조

- `app.py` — Streamlit 진입점. 업로드 위젯 → 파서 → 중복 탐지 → 차트.
- `src/parsers/` — 엑셀을 **캐논 거래 스키마**로 정규화.
  - `base.py`: `CANON_COLUMNS`, 헤더 행 자동탐지(`detect_header_row`),
    동의어 컬럼 매핑(`SYNONYMS`), 금액/일시 정규화. 모든 파서가 여기에 의존.
  - `card_*.py` / `bank_*.py`: issuer 전용 매핑. 모르면 base 동의어로 폴백.
  - `load_file(path_or_buffer, source, issuer, person)` 단일 진입점 → DataFrame.
- `src/categorize.py` — `categorize(merchant) -> category`. 키워드 규칙.
- `src/dedup.py` — `find_duplicates(df)` 점수 기반(금액+시간+가맹점 유사도) 매칭.
- `src/viz.py` — plotly figure 생성 함수 (순수 함수, Streamlit 비의존).

## 캐논 거래 스키마 (컬럼)

`datetime, date, amount(int, 원), merchant, source('card'|'bank'),
issuer, person('김용진'|'송채린'), category, flow('out'|'in'), raw(dict)`

은행 거래는 `flow='out'`(출금/이체)만 지출 집계. 입금/이자는 `flow='in'`.

## 관례

- 금액은 정수(원). 콤마·통화기호 제거 후 변환.
- 일시는 tz-naive `datetime`. 날짜만 있으면 00:00 보정.
- 파서는 Streamlit에 의존하지 않음 → 테스트 가능. 합성 DataFrame으로 단위 테스트.
- 개인 금융 데이터(`data/`, `*.xlsx`)는 절대 커밋하지 않음(`.gitignore`).

## 테스트

`pytest tests/`. 파서 정규화·중복 탐지를 합성 데이터로 검증.

## 미확정

- 신한·현대카드, 신한·카카오·토스 정확한 헤더/컬럼명은 **샘플 엑셀 수령 후** 확정.
  그전까지 동의어 사전 기반 유연 파싱으로 동작. 매핑은 각 `*_COLUMN_MAP`에 추가.
