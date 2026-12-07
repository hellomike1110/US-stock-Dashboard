"""Shared Streamlit UI helpers, provenance banners, and Plotly technical charts."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import AppConfig, SUPPORTED_TIMEFRAMES, get_config
from src.db.repository import MarketRepository
from src.providers.sync_service import sync_symbol_timeframes
from src.utils.time_utils import format_dual_tz, format_et_short

DATA_STATUS_LABELS = {
    "delayed_15m_sip": "延迟 15 分钟（全市场 SIP 成交量）",
    "realtime_iex_single_exchange": "实时（仅 IEX 单一交易所）",
    "delayed_unofficial_yfinance": "延迟 / 非官方参考源 (yfinance)",
    "eod": "收盘后数据 (EOD)",
}


def init_context() -> tuple[AppConfig, MarketRepository]:
    config = get_config()
    repo = MarketRepository(config.db_path)
    return config, repo


def render_sidebar(
    config: AppConfig,
    repo: MarketRepository,
    read_only_visitor: bool = False,
    default_symbol_override: str | None = None,
) -> tuple[str, str]:
    """Render shared sidebar: symbol selector, optional owner-only sync controls, and security badge."""
    with st.sidebar:
        st.title("📈 股票研究/分析工作台")
        if read_only_visitor:
            st.info("👁️ **只读分享模式**\n\n访客仅可浏览图表与分析报告，无法修改标的、触发同步或重算数据。")
        else:
            st.caption("Personal US Stock Research System")

        symbols = repo.list_symbols(active_only=False)
        sym_codes = [s["symbol"] for s in symbols]
        target_default = (default_symbol_override or "TSLA").upper()
        default_idx = sym_codes.index(target_default) if target_default in sym_codes else 0

        selected_symbol = st.selectbox(
            "当前研究标的",
            options=sym_codes,
            index=default_idx,
            key="selected_symbol",
        )

        selected_provider = config.market_data_provider
        if not read_only_visitor:
            # Quick add new symbol for extensibility (owner only)
            with st.expander("➕ 添加新标的（扩展）"):
                new_sym = st.text_input("股票代码 (如 RKLB / VOO)", key="new_sym_input").strip().upper()
                new_name = st.text_input("名称（可选）", key="new_sym_name").strip()
                if st.button("添加到标的列表", width="stretch"):
                    if new_sym and new_sym.isalpha() and len(new_sym) <= 10:
                        repo.upsert_symbol(new_sym, name=new_name or new_sym, is_active=1)
                        st.success(f"已添加 {new_sym}")
                        st.rerun()
                    else:
                        st.error("请输入有效的美股代码（纯字母，1-10位）。")

            st.divider()
            provider_options = ["alpaca", "yfinance"]
            default_prov_idx = 0 if config.market_data_provider == "alpaca" else 1
            selected_provider = st.selectbox(
                "行情数据源",
                options=provider_options,
                index=default_prov_idx,
                format_func=lambda x: "Alpaca Market Data (只读官方)" if x == "alpaca" else "yfinance (备用参考源)",
                key="selected_provider",
            )

            if st.button(f"🔄 增量同步 {selected_symbol} 全周期行情", type="primary", width="stretch"):
                with st.spinner(f"正在增量拉取 {selected_symbol} (1D/1H/5m/1m 等全周期) 真实行情..."):
                    results = sync_symbol_timeframes(
                        repo=repo,
                        config=config,
                        symbol=selected_symbol,
                        timeframes=SUPPORTED_TIMEFRAMES,
                        provider_override=selected_provider,
                    )
                ok_cnt = sum(1 for r in results if r["status"] == "OK")
                total_written = sum(r["written"] for r in results)
                if ok_cnt == len(results):
                    st.success(f"同步成功：{ok_cnt}/{len(results)} 个周期，写入/更新 {total_written} 条 K 线。")
                else:
                    st.warning(f"部分周期同步异常（成功 {ok_cnt}/{len(results)}），请查看下方同步日志。")
                    for r in results:
                        if r["status"] != "OK":
                            st.error(f"{r['timeframe']}: {r['message']}")

        st.divider()
        st.markdown(
            """
            **🔒 安全边界（已强制启用）**
            - 只读行情与本地复盘模式
            - 禁止连接券商下单接口
            - 仅访问 `data.alpaca.markets`
            """
        )

    return selected_symbol, selected_provider


def render_provenance_banner(df: pd.DataFrame, symbol: str, timeframe: str) -> None:
    """Display mandatory data source, timestamp (ET + BJT), and real-time/delayed status."""
    if df is None or df.empty:
        st.warning(
            f"本地 SQLite 中暂无 **{symbol} ({timeframe})** 的行情数据。请点击左侧「增量同步全周期行情」拉取真实数据。"
        )
        return

    latest = df.iloc[-1]
    source = latest["source"]
    raw_status = latest["data_status"]
    status_cn = DATA_STATUS_LABELS.get(raw_status, raw_status)
    latest_time_str = format_dual_tz(latest["timestamp_utc"])
    fetched_str = format_dual_tz(latest["fetched_at_utc"])

    st.info(
        f"**标的**: `{symbol}` ｜ **周期**: `{timeframe}` ｜ **数据源**: `{source}` ｜ "
        f"**时效状态**: {status_cn}\n\n"
        f"**最新 K 线时间**: {latest_time_str} ｜ **最近同步时间**: {fetched_str} ｜ **本地样本数**: `{len(df)}` 根"
    )


def classify_session_et(dt_et_series: pd.Series, timeframe: str) -> pd.Series:
    """Classify each bar in US Eastern Time as '盘前' (04:00-09:30), '盘中' (09:30-16:00),
    '盘后' (16:00-20:00), or '夜盘' (20:00-04:00 overnight ATS)."""
    if timeframe == "1d":
        return pd.Series(["盘中"] * len(dt_et_series), index=dt_et_series.index)
    mins = dt_et_series.dt.hour * 60 + dt_et_series.dt.minute
    sessions = np.where(
        (mins >= 9 * 60 + 30) & (mins < 16 * 60),
        "盘中",
        np.where(
            (mins >= 4 * 60) & (mins < 9 * 60 + 30),
            "盘前",
            np.where((mins >= 16 * 60) & (mins < 20 * 60), "盘后", "夜盘"),
        ),
    )
    return pd.Series(sessions, index=dt_et_series.index)


def filter_df_by_range(
    df: pd.DataFrame,
    range_key: str,
    timeframe: str,
    include_extended: bool = False,
) -> pd.DataFrame:
    """Filter enriched OHLCV DataFrame anchored to full trading days (dates with regular 09:30-16:00 ET bars).

    - When include_extended=False: shows only regular trading hours (09:30-16:00 ET) for the last N trading days.
    - When include_extended=True: shows pre-market (04:00-09:30) + regular (09:30-16:00) + after-hours (16:00-20:00)
      on those exact same N trading days in one continuous chart.
    """
    if df is None or df.empty:
        return pd.DataFrame()

    sub = df.copy()
    if "dt_et" not in sub.columns:
        sub["dt_et"] = pd.to_datetime(sub["timestamp_utc"], utc=True).dt.tz_convert("America/New_York")

    sub["session_label"] = classify_session_et(sub["dt_et"], timeframe)
    sub["_et_date"] = sub["dt_et"].dt.strftime("%Y-%m-%d")

    target_days = {"1D": 1, "5D": 5, "1M": 22, "3M": 65}.get(range_key, 5)

    if timeframe == "1d":
        unique_dates = sub["_et_date"].drop_duplicates().tolist()
        keep_dates = set(unique_dates[-target_days:])
        return sub[sub["_et_date"].isin(keep_dates)].reset_index(drop=True)

    # Exclude overnight 20:00-04:00 ATS prints so standard pre/regular/post sessions stay aligned
    sub = sub[sub["session_label"].isin(["盘前", "盘中", "盘后"])].copy()
    if sub.empty:
        return sub

    # Anchor date selection strictly to dates that have regular trading hours ('盘中')
    rth_dates = sub.loc[sub["session_label"] == "盘中", "_et_date"].drop_duplicates().tolist()
    if not rth_dates:
        rth_dates = sub["_et_date"].drop_duplicates().tolist()

    keep_dates = set(rth_dates[-target_days:])
    filtered = sub[sub["_et_date"].isin(keep_dates)].copy()

    if not include_extended:
        filtered = filtered[filtered["session_label"] == "盘中"].copy()

    return filtered.reset_index(drop=True)


def _find_contiguous_spans(mask: list[bool]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append((start, i - 1))
            start = None
    if start is not None:
        spans.append((start, len(mask) - 1))
    return spans


def build_technical_chart(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    show_ma: bool = True,
    selected_mas: list[str] | None = None,
    show_bb: bool = False,
    show_sr: bool = False,
    show_macd: bool = False,
    show_rsi: bool = False,
    show_high_low: bool = False,
    sr: dict[str, Any] | None = None,
) -> go.Figure:
    """Build an interactive Plotly chart with:
    - Row 1: Candlestick + optional MA/BB/S&R + light-gray pre/after-hours background + X-axis directly underneath
    - Row 2: Volume + 20-period average volume (always shown)
    - Optional Row 3/4: MACD and/or RSI (hidden when unchecked)
    """
    plot_df = df.reset_index(drop=True).copy()
    n_bars = len(plot_df)
    x_idx = list(range(n_bars))

    if "dt_et" not in plot_df.columns:
        plot_df["dt_et"] = pd.to_datetime(plot_df["timestamp_utc"], utc=True).dt.tz_convert("America/New_York")
    if "session_label" not in plot_df.columns:
        plot_df["session_label"] = classify_session_et(plot_df["dt_et"], timeframe)

    # Crisp tick labels & hover timestamps in ET
    if timeframe == "1d":
        x_tick_full = plot_df["dt_et"].dt.strftime("%Y-%m-%d").tolist()
        x_tick_short = plot_df["dt_et"].dt.strftime("%m-%d").tolist()
    else:
        x_tick_full = plot_df["dt_et"].dt.strftime("%Y-%m-%d %H:%M ET").tolist()
        x_tick_short = plot_df["dt_et"].dt.strftime("%m-%d %H:%M").tolist()

    # Dynamic subplot configuration
    row_titles = [
        f"{symbol} ({timeframe}) K 线图" + ("（浅灰背景 = 盘前/盘后）" if timeframe != "1d" else ""),
        "成交量 & 20 周期均量",
    ]
    if show_macd:
        row_titles.append("MACD (12, 26, 9)")
    if show_rsi:
        row_titles.append("RSI (14)")

    n_rows = len(row_titles)
    if n_rows == 2:
        row_heights = [0.72, 0.28]
        v_spacing = 0.11
        chart_height = 640
    elif n_rows == 3:
        row_heights = [0.58, 0.21, 0.21]
        v_spacing = 0.085
        chart_height = 780
    else:
        row_heights = [0.50, 0.18, 0.16, 0.16]
        v_spacing = 0.068
        chart_height = 920

    fig = make_subplots(
        rows=n_rows,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=v_spacing,
        row_heights=row_heights,
        subplot_titles=tuple(row_titles),
    )
    # Move subplot title annotations to the top-right corner of each panel
    for ann in fig.layout.annotations:
        ann.update(
            x=1.0,
            xanchor="right",
            font=dict(size=12, color="#64748B"),
        )

    # Pre-market / After-hours light gray shading on intraday charts
    if timeframe != "1d":
        ext_mask = (plot_df["session_label"] != "盘中").tolist()
        for s_idx, e_idx in _find_contiguous_spans(ext_mask):
            fig.add_vrect(
                x0=s_idx - 0.5,
                x1=e_idx + 0.5,
                fillcolor="rgba(203, 213, 225, 0.45)",
                layer="below",
                line_width=0,
                row=1,
                col=1,
            )
            fig.add_vrect(
                x0=s_idx - 0.5,
                x1=e_idx + 0.5,
                fillcolor="rgba(203, 213, 225, 0.30)",
                layer="below",
                line_width=0,
                row=2,
                col=1,
            )

    # Row 1: Candlestick
    hover_text = [
        f"{t} [{sess}]<br>开: ${o:.2f} | 高: ${h:.2f}<br>低: ${l:.2f} | 收: ${c:.2f}<br>量: {v:,.0f}"
        for t, sess, o, h, l, c, v in zip(
            x_tick_full,
            plot_df["session_label"],
            plot_df["open"],
            plot_df["high"],
            plot_df["low"],
            plot_df["close"],
            plot_df["volume"],
        )
    ]
    fig.add_trace(
        go.Candlestick(
            x=x_idx,
            open=plot_df["open"],
            high=plot_df["high"],
            low=plot_df["low"],
            close=plot_df["close"],
            name="K 线",
            text=hover_text,
            hoverinfo="text",
            increasing_line_color="#16a34a",
            decreasing_line_color="#dc2626",
        ),
        row=1,
        col=1,
    )

    ma_styles = [
        ("ma5", "MA5", "#f59e0b", 1.15),
        ("ma10", "MA10", "#06b6d4", 1.15),
        ("ma20", "MA20", "#2563eb", 1.5),
        ("ma50", "MA50", "#9333ea", 1.5),
        ("ma200", "MA200", "#111827", 1.8),
    ]
    if selected_mas is not None:
        active_mas = {m.lower() for m in selected_mas}
    elif show_ma:
        active_mas = {"ma5", "ma10", "ma20", "ma50", "ma200"}
    else:
        active_mas = set()

    for col_name, label, color, width in ma_styles:
        if col_name in active_mas and col_name in plot_df.columns and plot_df[col_name].notna().any():
            fig.add_trace(
                go.Scatter(
                    x=x_idx,
                    y=plot_df[col_name],
                    mode="lines",
                    name=label,
                    line=dict(color=color, width=width),
                    hovertemplate=f"{label}: $%{{y:.2f}}<extra></extra>",
                ),
                row=1,
                col=1,
            )

    if show_bb and "bb_upper" in plot_df.columns and plot_df["bb_upper"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["bb_upper"],
                mode="lines",
                name="布林上轨",
                line=dict(color="rgba(100,116,139,0.55)", width=1, dash="dot"),
                hovertemplate="布林上轨: $%{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["bb_lower"],
                mode="lines",
                name="布林下轨",
                line=dict(color="rgba(100,116,139,0.55)", width=1, dash="dot"),
                fill="tonexty",
                fillcolor="rgba(148,163,184,0.10)",
                hovertemplate="布林下轨: $%{y:.2f}<extra></extra>",
            ),
            row=1,
            col=1,
        )

    if show_sr and sr:
        for sup in sr.get("supports", [])[:2]:
            fig.add_hline(
                y=sup["price"],
                line_dash="dash",
                line_color="#15803d",
                line_width=1.1,
                annotation_text=f"支撑 ${sup['price']:.2f}",
                annotation_position="bottom right",
                row=1,
                col=1,
            )
        for res in sr.get("resistances", [])[:2]:
            fig.add_hline(
                y=res["price"],
                line_dash="dash",
                line_color="#b91c1c",
                line_width=1.1,
                annotation_text=f"压力 ${res['price']:.2f}",
                annotation_position="top right",
                row=1,
                col=1,
            )

    # Optional High / Low (H / L) point markers
    if show_high_low and n_bars > 0:
        plot_dates = plot_df["dt_et"].dt.strftime("%Y-%m-%d").nunique()
        unique_sessions = plot_df["session_label"].unique().tolist()
        # On a single-day extended chart (with 盘前/盘中/盘后), mark H/L separately for each session
        if timeframe != "1d" and plot_dates == 1 and len(unique_sessions) > 1:
            groups = [
                (sess, plot_df[plot_df["session_label"] == sess])
                for sess in ("盘前", "盘中", "盘后")
                if sess in unique_sessions
            ]
        else:
            groups = [("当前区间", plot_df)]

        h_x, h_y, h_txt, h_hover, h_pos = [], [], [], [], []
        l_x, l_y, l_txt, l_hover, l_pos = [], [], [], [], []

        def _edge_pos(idx: int, vertical: str) -> str:
            ratio = idx / max(n_bars - 1, 1)
            if ratio < 0.15:
                return f"{vertical} right"
            if ratio > 0.85:
                return f"{vertical} left"
            return f"{vertical} center"

        for g_name, g_df in groups:
            if g_df.empty:
                continue
            hi_idx = int(g_df["high"].astype(float).idxmax())
            lo_idx = int(g_df["low"].astype(float).idxmin())
            hi_val = float(plot_df.loc[hi_idx, "high"])
            lo_val = float(plot_df.loc[lo_idx, "low"])

            h_x.append(hi_idx)
            h_y.append(hi_val)
            h_txt.append(f"H ${hi_val:.2f}")
            h_hover.append(f"{g_name} 最高点 (H): ${hi_val:.2f}<br>{x_tick_full[hi_idx]}")
            h_pos.append(_edge_pos(hi_idx, "top"))

            l_x.append(lo_idx)
            l_y.append(lo_val)
            l_txt.append(f"L ${lo_val:.2f}")
            l_hover.append(f"{g_name} 最低点 (L): ${lo_val:.2f}<br>{x_tick_full[lo_idx]}")
            l_pos.append(_edge_pos(lo_idx, "bottom"))

        if h_x:
            fig.add_trace(
                go.Scatter(
                    x=h_x,
                    y=h_y,
                    mode="markers+text",
                    name="最高点 (H)",
                    marker=dict(symbol="circle", size=9, color="#15803d", line=dict(color="#ffffff", width=1.5)),
                    text=h_txt,
                    textposition=h_pos,
                    textfont=dict(size=11, color="#15803d", family="Arial Black, sans-serif"),
                    hovertext=h_hover,
                    hoverinfo="text",
                    cliponaxis=False,
                ),
                row=1,
                col=1,
            )
        if l_x:
            fig.add_trace(
                go.Scatter(
                    x=l_x,
                    y=l_y,
                    mode="markers+text",
                    name="最低点 (L)",
                    marker=dict(symbol="circle", size=9, color="#dc2626", line=dict(color="#ffffff", width=1.5)),
                    text=l_txt,
                    textposition=l_pos,
                    textfont=dict(size=11, color="#dc2626", family="Arial Black, sans-serif"),
                    hovertext=l_hover,
                    hoverinfo="text",
                    cliponaxis=False,
                ),
                row=1,
                col=1,
            )
        # Add slight vertical padding on price axis so H/L text labels never clip
        y_min = float(plot_df["low"].min())
        y_max = float(plot_df["high"].max())
        y_pad = max((y_max - y_min) * 0.12, 0.5)
        fig.update_yaxes(range=[y_min - y_pad, y_max + y_pad], row=1, col=1)

    # Row 2: Volume + 20-period average volume (always shown)
    vol_colors = [
        "#16a34a" if c >= o else "#dc2626"
        for c, o in zip(plot_df["close"], plot_df["open"])
    ]
    fig.add_trace(
        go.Bar(
            x=x_idx,
            y=plot_df["volume"],
            name="成交量",
            marker_color=vol_colors,
            opacity=0.65,
            customdata=x_tick_full,
            hovertemplate="%{customdata}<br>成交量: %{y:,.0f}<extra></extra>",
        ),
        row=2,
        col=1,
    )
    if "vol_ma20" in plot_df.columns and plot_df["vol_ma20"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["vol_ma20"],
                mode="lines",
                name="20 周期均量",
                line=dict(color="#1d4ed8", width=1.5),
                hovertemplate="20 周期均量: %{y:,.0f}<extra></extra>",
            ),
            row=2,
            col=1,
        )

    next_row = 3

    # Optional MACD
    if show_macd:
        hist_colors = [
            "#16a34a" if (pd.notna(v) and v >= 0) else "#dc2626"
            for v in plot_df["macd_hist"]
        ]
        fig.add_trace(
            go.Bar(
                x=x_idx,
                y=plot_df["macd_hist"],
                name="MACD 柱",
                marker_color=hist_colors,
                opacity=0.6,
            ),
            row=next_row,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["macd_dif"],
                mode="lines",
                name="DIF",
                line=dict(color="#2563eb", width=1.4),
            ),
            row=next_row,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["macd_dea"],
                mode="lines",
                name="DEA",
                line=dict(color="#f97316", width=1.4),
            ),
            row=next_row,
            col=1,
        )
        next_row += 1

    # Optional RSI
    if show_rsi:
        fig.add_trace(
            go.Scatter(
                x=x_idx,
                y=plot_df["rsi14"],
                mode="lines",
                name="RSI(14)",
                line=dict(color="#7c3aed", width=1.6),
            ),
            row=next_row,
            col=1,
        )
        fig.add_hline(y=70, line_dash="dot", line_color="#dc2626", line_width=1, row=next_row, col=1)
        fig.add_hline(y=30, line_dash="dot", line_color="#16a34a", line_width=1, row=next_row, col=1)
        fig.update_yaxes(range=[0, 100], row=next_row, col=1)

    # Evenly spaced X-axis ticks placed directly underneath Row 1 (K-line chart)
    max_ticks = 9
    if n_bars <= max_ticks:
        tick_positions = x_idx
    else:
        tick_positions = sorted(set(np.linspace(0, n_bars - 1, max_ticks, dtype=int).tolist()))
    tick_texts = [x_tick_short[i] for i in tick_positions]

    for r in range(1, n_rows + 1):
        fig.update_xaxes(
            tickmode="array",
            tickvals=tick_positions,
            ticktext=tick_texts,
            showticklabels=(r == 1),  # Show timestamps directly below the K-line chart!
            tickfont=dict(size=11, color="#334155"),
            range=[-0.5, max(n_bars - 0.5, 0.5)],
            row=r,
            col=1,
        )

    fig.update_layout(
        height=chart_height,
        xaxis_rangeslider_visible=False,
        hovermode="x unified",
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        margin=dict(l=45, r=30, t=55, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    return fig
