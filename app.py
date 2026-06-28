"""부부 가계 지출 & 투자 시각화 Streamlit 앱 (김용진 · 송채린).

실행: streamlit run app.py
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src import dedup, investments, viz
from src.categorize import categorize_df
from src.parsers import registry

PEOPLE = ["김용진", "송채린"]

st.set_page_config(page_title="부부 가계부", page_icon="💰", layout="wide")
st.title("💰 김용진 · 송채린 가계 대시보드")


def _won(n: float) -> str:
    return f"{n:,.0f}원"


# ---------------- 사이드바: 공통 설정 ----------------
with st.sidebar:
    st.header("⚙️ 설정")
    usd_krw = st.number_input(
        "USD/KRW 환율 (원화 환산용)", min_value=500.0, max_value=3000.0,
        value=1380.0, step=10.0,
        help="미국주식·CFD 등 달러 자산을 원화로 환산할 때 사용",
    )
    st.divider()
    st.subheader("중복 탐지 설정")
    time_window_h = st.slider("시간 윈도우(시간)", 1, 72, 24,
                              help="카드/현금 거래 시간이 이 범위 안이면 중복 후보")
    threshold = st.slider("중복 판정 임계값", 0.3, 0.95, 0.6, 0.05)


# =====================================================================
#  지출 분석 / 투자 수익률 탭
# =====================================================================
tab_expense, tab_invest = st.tabs(["💳 지출 분석", "📈 투자 수익률"])


# --------------------------- 지출 분석 ---------------------------
with tab_expense:
    st.subheader("1️⃣ 파일 업로드")
    c1, c2 = st.columns(2)
    with c1:
        card_files = st.file_uploader(
            "카드 사용내역 (신한·현대 등, 여러 개 가능)",
            type=["xlsx", "xls", "csv"], accept_multiple_files=True, key="card",
        )
    with c2:
        bank_files = st.file_uploader(
            "은행 거래내역 (현금 이체 — 신한·카카오·토스 등)",
            type=["xlsx", "xls", "csv"], accept_multiple_files=True, key="bank",
        )

    def _file_config(files, issuer_choices, kind):
        """각 파일에 대해 사람/발급사 지정 UI."""
        configs = []
        if files:
            st.markdown(f"**{kind} 파일 설정**")
        for f in files or []:
            cc1, cc2, cc3 = st.columns([2, 1, 1])
            cc1.text(f.name)
            person = cc2.selectbox("사람", PEOPLE, key=f"p_{kind}_{f.name}")
            issuer = cc3.selectbox("발급사", issuer_choices, key=f"i_{kind}_{f.name}")
            configs.append((f, issuer, person))
        return configs

    card_cfg = _file_config(card_files, registry.CARD_ISSUERS, "카드")
    bank_cfg = _file_config(bank_files, registry.BANK_ISSUERS, "은행")

    frames = []
    parse_errors = []
    for f, issuer, person in card_cfg + bank_cfg:
        try:
            f.seek(0)
            frames.append(registry.load(f, issuer=issuer, person=person))
        except Exception as exc:  # noqa: BLE001 — 사용자에게 표시
            parse_errors.append(f"{f.name} ({issuer}): {exc}")

    for err in parse_errors:
        st.warning(f"⚠️ 파싱 실패: {err}")

    if not frames:
        st.info("카드/은행 엑셀을 업로드하면 분석이 시작됩니다.")
    else:
        df = pd.concat(frames, ignore_index=True)
        df = categorize_df(df)
        df = df.reset_index(drop=True)

        # ---- 중복 탐지 ----
        pairs = dedup.find_duplicates(
            df, time_window_min=time_window_h * 60, threshold=threshold,
        )
        confirmed_bank_idx = set()
        st.subheader("2️⃣ 중복(이중 집계) 의심 거래")
        if pairs:
            st.caption("카드와 현금이체에 같은 지출이 잡힌 것으로 보입니다. "
                       "'확정'을 켜면 순지출에서 제외됩니다.")
            dup_df = dedup.duplicates_to_frame(pairs)
            edited = st.data_editor(
                dup_df, hide_index=True, key="dupe_editor",
                column_config={
                    "card_idx": None, "bank_idx": None,
                    "확정": st.column_config.CheckboxColumn("확정"),
                    "카드_금액": st.column_config.NumberColumn(format="%d"),
                    "은행_금액": st.column_config.NumberColumn(format="%d"),
                },
                use_container_width=True,
            )
            confirmed_bank_idx = set(
                edited.loc[edited["확정"] == True, "bank_idx"].tolist()  # noqa: E712
            )
        else:
            st.caption("중복 의심 거래가 없습니다.")

        # ---- 요약 KPI ----
        s = dedup.net_spending(df, confirmed_bank_idx)
        st.subheader("3️⃣ 요약")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("카드 합계", _won(s["card_total"]))
        k2.metric("현금이체 합계", _won(s["bank_total"]))
        k3.metric("중복 제외액", _won(s["duplicate_total"]))
        k4.metric("순지출", _won(s["net_total"]))

        # ---- 차트 ----
        st.subheader("4️⃣ 시각화")
        cc1, cc2 = st.columns(2)
        cc1.plotly_chart(viz.category_bar(df), use_container_width=True)
        cc2.plotly_chart(viz.category_pie(df), use_container_width=True)
        st.plotly_chart(viz.daily_trend(df), use_container_width=True)
        cc3, cc4 = st.columns(2)
        cc3.plotly_chart(viz.person_compare(df), use_container_width=True)
        cc4.plotly_chart(viz.issuer_compare(df), use_container_width=True)

        st.markdown("**Top 가맹점**")
        st.dataframe(viz.top_merchants(df), hide_index=True, use_container_width=True)

        with st.expander("원본 거래 내역 보기"):
            st.dataframe(
                df.drop(columns=["raw"]), hide_index=True, use_container_width=True,
            )


# --------------------------- 투자 수익률 ---------------------------
with tab_invest:
    st.subheader("보유종목 평가손익 (현재 보유 기준)")
    st.caption("토스증권(송채린)·Eightcap CFD(김용진)의 보유종목을 올리거나 "
               "직접 입력하면 평가손익과 수익률을 계산합니다.")

    inv_frames = []

    # 토스증권
    with st.expander("📊 토스증권 (송채린) — 국내/미국 주식", expanded=True):
        toss_file = st.file_uploader(
            "보유종목 현황 표 (종목/수량/평균단가/현재가)",
            type=["xlsx", "xls", "csv"], key="toss",
        )
        if toss_file:
            try:
                toss_file.seek(0)
                tdf = investments.load_holdings(
                    toss_file, account="토스증권", person="송채린",
                    asset_type="stock", default_currency="KRW",
                )
                inv_frames.append(tdf)
                st.success(f"{len(tdf)}개 종목 로드")
            except Exception as exc:  # noqa: BLE001
                st.warning(f"파싱 실패: {exc}")
        st.markdown("또는 직접 입력:")
        toss_manual = st.data_editor(
            pd.DataFrame(columns=["name", "quantity", "avg_price", "current_price", "currency"]),
            num_rows="dynamic", key="toss_manual", use_container_width=True,
            column_config={
                "name": "종목명", "quantity": "수량",
                "avg_price": "평균단가", "current_price": "현재가",
                "currency": st.column_config.SelectboxColumn("통화", options=["KRW", "USD"]),
            },
        )
        if not toss_manual.dropna(how="all").empty:
            m = toss_manual.dropna(subset=["name"]).copy()
            if not m.empty:
                m["currency"] = m["currency"].fillna("KRW")
                inv_frames.append(investments.normalize_holdings(
                    m, account="토스증권", person="송채린", asset_type="stock"))

    # Eightcap CFD
    with st.expander("📉 Eightcap CFD (김용진)", expanded=True):
        cfd_file = st.file_uploader(
            "Eightcap 포털 내보내기 (심볼/수량/진입가/현재가/손익)",
            type=["xlsx", "xls", "csv"], key="cfd",
        )
        if cfd_file:
            try:
                cfd_file.seek(0)
                cdf = investments.load_holdings(
                    cfd_file, account="Eightcap", person="김용진",
                    asset_type="cfd", default_currency="USD",
                )
                inv_frames.append(cdf)
                st.success(f"{len(cdf)}개 포지션 로드")
            except Exception as exc:  # noqa: BLE001
                st.warning(f"파싱 실패: {exc}")
        st.markdown("또는 직접 입력:")
        cfd_manual = st.data_editor(
            pd.DataFrame(columns=["name", "quantity", "avg_price", "current_price", "pnl_given"]),
            num_rows="dynamic", key="cfd_manual", use_container_width=True,
            column_config={
                "name": "심볼", "quantity": "수량(랏)",
                "avg_price": "진입가", "current_price": "현재가",
                "pnl_given": "손익(직접입력, 선택)",
            },
        )
        if not cfd_manual.dropna(how="all").empty:
            m = cfd_manual.dropna(subset=["name"]).copy()
            if not m.empty:
                m["currency"] = "USD"
                inv_frames.append(investments.normalize_holdings(
                    m, account="Eightcap", person="김용진",
                    asset_type="cfd", default_currency="USD"))

    if not inv_frames:
        st.info("보유종목을 업로드하거나 직접 입력하면 수익률이 표시됩니다.")
    else:
        holdings = pd.concat(inv_frames, ignore_index=True)
        summary = investments.portfolio_summary(holdings, usd_krw)
        metrics = summary["detail"]

        # KPI: 통화별 + 원화 통합
        st.markdown("### 요약")
        cols = st.columns(len(summary["by_currency"]) + 1)
        for col, (ccy, v) in zip(cols, summary["by_currency"].items()):
            col.metric(
                f"{ccy} 평가손익", f"{v['pnl']:,.0f} {ccy}",
                f"{v['return_pct']:,.2f}%",
            )
        krw = summary["krw"]
        cols[-1].metric(
            f"원화 환산 총 평가손익 (@{usd_krw:,.0f})",
            _won(krw["pnl"]), f"{krw['return_pct']:,.2f}%",
        )

        c1, c2 = st.columns(2)
        c1.metric("총 매입금액(원화환산)", _won(krw["cost"]))
        c2.metric("총 평가금액(원화환산)", _won(krw["value"]))

        # 차트
        cc1, cc2 = st.columns(2)
        cc1.plotly_chart(viz.investment_pnl_bar(metrics), use_container_width=True)
        cc2.plotly_chart(viz.allocation_pie(metrics), use_container_width=True)
        st.plotly_chart(viz.return_by_account(metrics), use_container_width=True)

        st.markdown("**보유종목 상세**")
        show = metrics[["account", "person", "name", "currency", "quantity",
                        "avg_price", "current_price", "cost", "value", "pnl",
                        "return_pct"]].copy()
        show.columns = ["계좌", "사람", "종목", "통화", "수량", "평균단가",
                        "현재가", "매입금액", "평가금액", "평가손익", "수익률(%)"]
        st.dataframe(show, hide_index=True, use_container_width=True)

st.caption("⚠️ 업로드한 파일은 서버에 저장되지 않으며, 개인 금융정보는 git에 "
           "커밋되지 않습니다.")
