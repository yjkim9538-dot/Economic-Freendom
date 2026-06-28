"""plotly 차트 생성 함수 (순수 함수, Streamlit 비의존).

지출(expense) 차트와 투자(investment) 차트를 함께 제공한다. 모든 함수는
plotly Figure 를 반환하므로 Streamlit/노트북 어디서든 재사용 가능하다.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

# 카드/현금 색상
SOURCE_COLORS = {"card": "#4C78A8", "bank": "#F58518"}
SOURCE_LABELS = {"card": "카드", "bank": "현금이체"}


def _expenses(df: pd.DataFrame) -> pd.DataFrame:
    """지출(출금)만 추린 DataFrame."""
    return df[df["flow"] == "out"].copy()


def category_bar(df: pd.DataFrame) -> go.Figure:
    e = _expenses(df)
    g = e.groupby("category", dropna=False)["amount"].sum().reset_index()
    g = g.sort_values("amount", ascending=True)
    fig = px.bar(
        g, x="amount", y="category", orientation="h",
        labels={"amount": "지출액(원)", "category": "카테고리"},
        title="카테고리별 지출",
    )
    fig.update_traces(marker_color="#4C78A8")
    return fig


def category_pie(df: pd.DataFrame) -> go.Figure:
    e = _expenses(df)
    g = e.groupby("category", dropna=False)["amount"].sum().reset_index()
    fig = px.pie(g, values="amount", names="category", title="카테고리 비중", hole=0.4)
    return fig


def daily_trend(df: pd.DataFrame) -> go.Figure:
    e = _expenses(df).dropna(subset=["date"])
    if e.empty:
        return go.Figure()
    g = e.groupby(["date", "source"])["amount"].sum().reset_index()
    g["구분"] = g["source"].map(SOURCE_LABELS).fillna(g["source"])
    fig = px.line(
        g, x="date", y="amount", color="구분", markers=True,
        labels={"amount": "지출액(원)", "date": "날짜"},
        title="일별 지출 추이 (카드 vs 현금)",
        color_discrete_map={SOURCE_LABELS["card"]: SOURCE_COLORS["card"],
                            SOURCE_LABELS["bank"]: SOURCE_COLORS["bank"]},
    )
    return fig


def person_compare(df: pd.DataFrame) -> go.Figure:
    e = _expenses(df)
    g = e.groupby(["person", "source"])["amount"].sum().reset_index()
    g["구분"] = g["source"].map(SOURCE_LABELS).fillna(g["source"])
    fig = px.bar(
        g, x="person", y="amount", color="구분", barmode="group",
        labels={"amount": "지출액(원)", "person": "사람"},
        title="인별 지출 비교 (김용진 vs 송채린)",
        color_discrete_map={SOURCE_LABELS["card"]: SOURCE_COLORS["card"],
                            SOURCE_LABELS["bank"]: SOURCE_COLORS["bank"]},
    )
    return fig


def issuer_compare(df: pd.DataFrame) -> go.Figure:
    e = _expenses(df)
    g = e.groupby("issuer")["amount"].sum().reset_index().sort_values("amount")
    fig = px.bar(
        g, x="amount", y="issuer", orientation="h",
        labels={"amount": "지출액(원)", "issuer": "카드사/은행"},
        title="카드사·은행별 지출",
    )
    fig.update_traces(marker_color="#72B7B2")
    return fig


def top_merchants(df: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    e = _expenses(df)
    g = (e.groupby("merchant")
           .agg(지출합계=("amount", "sum"), 건수=("amount", "size"))
           .reset_index()
           .sort_values("지출합계", ascending=False)
           .head(n))
    g = g.rename(columns={"merchant": "가맹점/적요"})
    return g.reset_index(drop=True)


# ---------------- 투자 ----------------

def investment_pnl_bar(metrics: pd.DataFrame) -> go.Figure:
    """종목별 평가손익 막대 (수익=초록, 손실=빨강)."""
    g = metrics.sort_values("pnl")
    colors = ["#E45756" if v < 0 else "#54A24B" for v in g["pnl"]]
    fig = go.Figure(go.Bar(
        x=g["pnl"], y=g["name"], orientation="h", marker_color=colors,
        text=[f"{v:,.0f}" for v in g["pnl"]], textposition="auto",
    ))
    fig.update_layout(title="종목별 평가손익", xaxis_title="평가손익", yaxis_title="종목")
    return fig


def allocation_pie(metrics: pd.DataFrame, value_col: str = "value") -> go.Figure:
    """평가금액 기준 자산 배분."""
    g = metrics[metrics[value_col] > 0]
    fig = px.pie(g, values=value_col, names="name", title="보유 비중(평가금액)", hole=0.4)
    return fig


def return_by_account(metrics: pd.DataFrame) -> go.Figure:
    """계좌(토스/Eightcap)별 평가손익·수익률."""
    g = (metrics.groupby("account")
                .agg(cost=("cost", "sum"), pnl=("pnl", "sum"))
                .reset_index())
    g["return_pct"] = (g["pnl"] / g["cost"] * 100).where(g["cost"].abs() > 0)
    fig = px.bar(
        g, x="account", y="pnl", text=g["return_pct"].map(lambda v: f"{v:,.1f}%"),
        labels={"pnl": "평가손익", "account": "계좌"},
        title="계좌별 평가손익 / 수익률",
    )
    fig.update_traces(marker_color="#4C78A8", textposition="outside")
    return fig
