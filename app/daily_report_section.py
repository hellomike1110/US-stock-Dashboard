"""Reusable Daily Closing Analysis Report section (for both unified Workbench and standalone page)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics.daily_report import generate_daily_report
from src.analytics.events import upcoming as upcoming_events
from src.analytics.session import classify_session
from src.config import AppConfig
from src.db.repository import MarketRepository
from src.providers.alpaca_news import (
    AlpacaNewsError,
    cached_news,
    fetch_news,
    save_news,
    translate_missing_news,
)
from src.utils.time_utils import format_dual_tz, format_et_short

DAILY_REPORT_CSS = """
<style>
  .hero {background: linear-gradient(135deg,#0F172A 0%,#1E3A8A 100%);
         border-radius:16px; padding:22px 26px; color:#fff; margin-bottom:18px;}
  .hero h1, .hero h2 {font-size:1.45rem; margin:0 0 6px 0; color:#fff; font-weight:700;}
  .hero .sub {color:#BFD3F5; font-size:.86rem;}
  .badge {display:inline-block; padding:3px 10px; border-radius:999px;
          font-size:.74rem; font-weight:600; margin-right:6px;}
  .b-blue{background:#DBEAFE;color:#1D4ED8;} .b-amber{background:#FEF3C7;color:#92400E;}
  .b-red{background:#FEE2E2;color:#B91C1C;} .b-green{background:#DCFCE7;color:#15803D;}
  .b-gray{background:#E5E7EB;color:#374151;}
  .card {background:#fff; border:1px solid #E8EAF0; border-radius:14px;
         padding:18px 20px; margin-bottom:14px; box-shadow:0 1px 2px rgba(16,24,40,.04);}
  .interp-box {background:#F8FAFC; border-left:3px solid #3B82F6; border-radius:6px;
               padding:8px 12px; margin:-4px 0 16px 0; font-size:.83rem;
               color:#334155; line-height:1.55;}
  .lvl-row {display:flex; justify-content:space-between; padding:7px 0;
            border-bottom:1px dashed #EEF0F4; font-size:.88rem;}
  .lvl-row:last-child{border-bottom:none;}
  .lvl-price{font-weight:700; font-variant-numeric:tabular-nums;}
  .lvl-note{color:#6B7280; font-size:.8rem;}
  .ev-card {background:#fff; border:1px solid #E5E7EB; border-left:4px solid #2563EB;
            border-radius:12px; padding:16px 18px; margin-bottom:16px;
            box-shadow:0 1px 2px rgba(16,24,40,.03);}
  .ev-card-hot {border-left-color:#DC2626;}
  .ev-date{font-size:.78rem; color:#6B7280; font-weight:600; margin-bottom:4px;}
  .ev-title{font-size:1.04rem; font-weight:700; color:#111827; margin-bottom:4px;}
  .ev-summary{font-size:.86rem; color:#374151; margin-bottom:10px;}
  .ev-grid{display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:8px;}
  .ev-box{background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:10px 12px;}
  .ev-box-title{font-size:.78rem; font-weight:700; color:#1E40AF; margin-bottom:4px;}
  .ev-box-text{font-size:.82rem; color:#334155; line-height:1.55; white-space:pre-line;}
  .sc-header{font-size:.86rem; font-weight:700; color:#0F172A; margin:14px 0 8px 0;
             padding-top:10px; border-top:1px dashed #CBD5E1;}
  .sc-grid{display:grid; grid-template-columns:repeat(3, 1fr); gap:10px;}
  .sc-card{background:#FFFFFF; border:1px solid #E2E8F0; border-top:3px solid #64748B;
           border-radius:8px; padding:10px 12px;}
  .sc-bull{border-top-color:#16A34A; background:#F0FDF4;}
  .sc-neutral{border-top-color:#64748B; background:#F8FAFC;}
  .sc-bear{border-top-color:#DC2626; background:#FEF2F2;}
  .sc-label{font-size:.82rem; font-weight:700; color:#111827; margin-bottom:6px;}
  .sc-line{font-size:.80rem; color:#334155; line-height:1.5; margin-bottom:4px;}
  .watch-card{background:#FFFFFF; border:1px solid #E2E8F0; border-left:4px solid #2563EB;
              border-radius:10px; padding:14px 16px; margin-bottom:10px;}
  .watch-title{font-size:.94rem; font-weight:700; color:#0F172A; margin-bottom:5px;}
  .watch-body{font-size:.85rem; color:#334155; line-height:1.65;}
  .news-item{padding:14px 0; border-bottom:1px solid #E5E7EB;}
  .news-item:last-child{border-bottom:none;}
  .news-h{font-size:.98rem; font-weight:700; color:#0F172A; margin-bottom:5px;}
  .news-sum{font-size:.86rem; color:#334155; line-height:1.6; margin-bottom:6px;}
  .news-m{font-size:.75rem; color:#64748B;}
  div[data-testid="stMetricValue"] {font-size:1.35rem;}
  .stTabs [data-baseweb="tab-list"] {gap:22px;}
  .stTabs [data-baseweb="tab"] {padding-bottom:8px; font-weight:600;}
</style>
"""


def _chart_ma_horizontal(ma_dict: dict, close_price: float) -> go.Figure:
    labels, values, texts, colors = [], [], [], []
    for key in ("MA200", "MA50", "MA20", "MA10", "MA5"):
        val = ma_dict.get(key)
        if val is not None:
            diff_pct = (close_price - val) / val * 100.0
            labels.append(key)
            values.append(float(val))
            colors.append("#16A34A" if close_price >= val else "#DC2626")
            texts.append(f"  ${val:.2f} (现价 {diff_pct:+.1f}%)")

    fig = go.Figure()
    if values:
        min_v = min(values + [close_price]) * 0.94
        max_v = max(values + [close_price]) * 1.10
        fig.add_trace(
            go.Bar(
                y=labels,
                x=values,
                orientation="h",
                marker_color=colors,
                opacity=0.82,
                text=texts,
                textposition="outside",
                textfont=dict(size=11, color="#1F2937"),
                hovertemplate="%{y}: $%{x:.2f}<extra></extra>",
            )
        )
        fig.add_vline(
            x=close_price,
            line_dash="dash",
            line_color="#1D4ED8",
            line_width=2,
            annotation_text=f"收盘 ${close_price:.2f}",
            annotation_position="top",
            annotation_font=dict(size=11, color="#1D4ED8"),
        )
        fig.update_xaxes(range=[min_v, max_v], showgrid=True, gridcolor="#F1F5F9", tickprefix="$")
    fig.update_layout(
        height=205,
        margin=dict(l=52, r=110, t=26, b=22),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def _chart_rsi_horizontal(rsi_val: float | None, rsi_prev: float | None, rsi_delta: float | None) -> go.Figure:
    val = float(rsi_val) if rsi_val is not None else 50.0
    color = "#DC2626" if val >= 70 else ("#16A34A" if val <= 30 else "#2563EB")
    delta_txt = f" ({rsi_delta:+.2f})" if rsi_delta is not None else ""

    fig = go.Figure()
    fig.add_vrect(x0=0, x1=30, fillcolor="rgba(22,163,74,0.12)", line_width=0, layer="below")
    fig.add_vrect(x0=30, x1=70, fillcolor="rgba(148,163,184,0.10)", line_width=0, layer="below")
    fig.add_vrect(x0=70, x1=100, fillcolor="rgba(220,38,38,0.12)", line_width=0, layer="below")

    fig.add_trace(
        go.Bar(
            y=["RSI(14)"],
            x=[val],
            orientation="h",
            width=0.45,
            marker_color=color,
            text=[f"  {val:.2f}{delta_txt}"],
            textposition="outside",
            textfont=dict(size=11, color="#111827"),
            hovertemplate="今日 RSI(14): %{x:.2f}<extra></extra>",
        )
    )
    if rsi_prev is not None:
        fig.add_trace(
            go.Scatter(
                x=[float(rsi_prev)],
                y=["RSI(14)"],
                mode="markers",
                marker=dict(symbol="diamond", size=9, color="#64748B", line=dict(width=1, color="#FFFFFF")),
                name="前日 RSI",
                hovertemplate="前日 RSI(14): %{x:.2f}<extra></extra>",
            )
        )
    fig.add_vline(x=30, line_dash="dot", line_color="#16A34A", line_width=1)
    fig.add_vline(x=70, line_dash="dot", line_color="#DC2626", line_width=1)
    fig.update_xaxes(range=[0, 120], tickvals=[0, 30, 50, 70, 100], showgrid=False)
    fig.update_layout(
        height=88,
        margin=dict(l=60, r=20, t=10, b=22),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def _chart_bollinger_horizontal(bb: dict, close_price: float) -> go.Figure:
    lower = float(bb["lower"])
    mid = float(bb["mid"])
    upper = float(bb["upper"])
    pct_b = bb.get("pct_b")
    width_pct = bb.get("width_pct")

    pad = max((upper - lower) * 0.22, 5.0)
    xmin = min(lower, close_price) - pad
    xmax = max(upper, close_price) + pad

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=["布林带"],
            x=[upper - lower],
            base=[lower],
            orientation="h",
            width=0.35,
            marker_color="rgba(37, 99, 235, 0.18)",
            marker_line=dict(color="#93C5FD", width=1.2),
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[lower, mid, upper],
            y=["布林带", "布林带", "布林带"],
            mode="markers+text",
            marker=dict(size=8, color=["#16A34A", "#64748B", "#DC2626"]),
            text=[f"下 ${lower:.1f}", f"中 ${mid:.1f}", f"上 ${upper:.1f}"],
            textposition="bottom center",
            textfont=dict(size=10, color="#475569"),
            hovertemplate="%{text}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[close_price],
            y=["布林带"],
            mode="markers+text",
            marker=dict(symbol="diamond", size=12, color="#1D4ED8", line=dict(width=1.5, color="#FFFFFF")),
            text=[f"现价 ${close_price:.2f} (%B {pct_b:.1f}% · 带宽 {width_pct:.1f}%)"],
            textposition="top center",
            textfont=dict(size=11, color="#1E3A8A"),
            hovertemplate="收盘价: $%{x:.2f}<extra></extra>",
        )
    )
    fig.update_xaxes(range=[xmin, xmax], showgrid=False, tickprefix="$")
    fig.update_layout(
        height=105,
        margin=dict(l=60, r=20, t=26, b=26),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def _chart_macd_horizontal(mc: dict) -> go.Figure:
    hist_prev = mc.get("hist_prev") if mc.get("hist_prev") is not None else (
        mc["hist"] - mc["hist_delta"] if (mc.get("hist") is not None and mc.get("hist_delta") is not None) else 0.0
    )
    items = [
        ("昨日柱体", float(hist_prev), "#94A3B8"),
        ("今日柱体", float(mc["hist"]), "#16A34A" if mc["hist"] >= 0 else "#DC2626"),
        ("DEA", float(mc["dea"]), "#F97316"),
        ("DIF", float(mc["dif"]), "#2563EB"),
    ]
    labels = [x[0] for x in items]
    vals = [x[1] for x in items]
    colors = [x[2] for x in items]
    texts = [f" {v:+.3f}" for v in vals]

    span = max(abs(v) for v in vals) if vals else 1.0
    limit = max(span * 1.45, 0.5)

    fig = go.Figure(
        go.Bar(
            y=labels,
            x=vals,
            orientation="h",
            marker_color=colors,
            opacity=0.85,
            text=texts,
            textposition="outside",
            textfont=dict(size=11, color="#1F2937"),
            hovertemplate="%{y}: %{x:+.3f}<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_color="#94A3B8", line_width=1)
    fig.update_xaxes(range=[-limit, limit], showgrid=True, gridcolor="#F1F5F9")
    fig.update_layout(
        height=155,
        margin=dict(l=68, r=55, t=12, b=22),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def _chart_volume_compare_horizontal(vol_today: float, vol_ma20: float | None, rvol_val: float | None) -> go.Figure:
    v_today_m = vol_today / 1e6
    v_ma20_m = (vol_ma20 / 1e6) if vol_ma20 else 0.0
    is_expand = (rvol_val is not None and rvol_val >= 1.0) or (v_ma20_m > 0 and v_today_m >= v_ma20_m)
    today_color = "#2563EB" if is_expand else "#64748B"

    labels = ["20日均量", "当日成交量"]
    vals = [v_ma20_m, v_today_m]
    colors = ["#CBD5E1", today_color]
    pct_vs_avg = (v_today_m / v_ma20_m * 100.0) if v_ma20_m > 0 else 0.0
    texts = [
        f"  {v_ma20_m:.2f}M 股 (基准 100%)",
        f"  {v_today_m:.2f}M 股 ({pct_vs_avg:.0f}% 均量)",
    ]
    max_x = max(vals) * 1.50 if max(vals) > 0 else 10.0

    fig = go.Figure(
        go.Bar(
            y=labels,
            x=vals,
            orientation="h",
            width=0.52,
            marker_color=colors,
            text=texts,
            textposition="outside",
            textfont=dict(size=11, color="#1F2937"),
            hovertemplate="%{y}: %{x:.2f}M 股<extra></extra>",
        )
    )
    fig.update_xaxes(range=[0, max_x], showgrid=True, gridcolor="#F1F5F9", ticksuffix="M")
    fig.update_layout(
        height=115,
        margin=dict(l=76, r=20, t=10, b=22),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    return fig


def _chart_last_10d_volume(
    df_1d: pd.DataFrame, target_date: str, vol_ma20: float | None
) -> tuple[go.Figure, dict]:
    work = df_1d.copy()
    work["trade_date"] = work["timestamp_utc"].apply(lambda x: format_et_short(x, "1d"))
    sub = work[work["trade_date"] <= target_date].tail(10).reset_index(drop=True)

    dates_short = [d[5:] for d in sub["trade_date"]]
    vols_m = (sub["volume"].astype(float) / 1e6).tolist()
    ma20_m = (vol_ma20 / 1e6) if vol_ma20 else (float(sub["volume"].mean()) / 1e6)

    colors = ["#2563EB" if v >= ma20_m else "#94A3B8" for v in vols_m]
    line_widths = [2.2 if i == len(vols_m) - 1 else 0 for i in range(len(vols_m))]
    line_colors = ["#0F172A" if i == len(vols_m) - 1 else "rgba(0,0,0,0)" for i in range(len(vols_m))]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=dates_short,
            y=vols_m,
            marker=dict(color=colors, line=dict(color=line_colors, width=line_widths)),
            text=[f"{v:.1f}M" for v in vols_m],
            textposition="outside",
            textfont=dict(size=10, color="#334155"),
            customdata=[
                f"{d} | {'放量' if v >= ma20_m else '缩量'} ({v/ma20_m:.2f}x 均量)"
                for d, v in zip(sub["trade_date"], vols_m)
            ],
            hovertemplate="%{customdata}<br>成交量: %{y:.2f}M 股<extra></extra>",
        )
    )
    fig.add_hline(
        y=ma20_m,
        line_dash="dash",
        line_color="#EA580C",
        line_width=2,
        annotation_text=f"20日均量 {ma20_m:.2f}M",
        annotation_position="top left",
        annotation_font=dict(size=11, color="#EA580C"),
    )
    max_y = max(vols_m + [ma20_m]) * 1.24 if vols_m else 10.0
    fig.update_yaxes(range=[0, max_y], ticksuffix="M", showgrid=True, gridcolor="#F1F5F9")
    fig.update_xaxes(type="category", tickfont=dict(size=11))
    fig.update_layout(
        height=265,
        margin=dict(l=45, r=18, t=28, b=30),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        showlegend=False,
    )
    expand_days = sum(1 for v in vols_m if v >= ma20_m)
    shrink_days = len(vols_m) - expand_days
    recent3_avg = sum(vols_m[-3:]) / min(3, len(vols_m)) if vols_m else 0.0
    stats = {
        "n_days": len(vols_m),
        "expand_days": expand_days,
        "shrink_days": shrink_days,
        "ma20_m": ma20_m,
        "recent3_avg": recent3_avg,
    }
    return fig, stats


def _explain_ma(ma: dict, close: float) -> str:
    valid = [(k, v) for k, v in ma.items() if v is not None]
    above = [k for k, v in valid if close >= v]
    below = [k for k, v in valid if close < v]
    ma5, ma20 = ma.get("MA5"), ma.get("MA20")
    if len(above) == len(valid):
        status = "股价站在全部 5 条均线上方，各周期均线依次排列在价格下方。"
    elif len(below) == len(valid):
        status = "股价跌破全部 5 条均线，各周期均线依次排列在价格上方，反弹时需逐一收复。"
    elif ma20 is not None and close >= ma20 and ma5 is not None and close < ma5:
        status = f"股价仍站在中期生命线 MA20（${ma20:.2f}）上方，大方向偏多，但短线跌破了 5 日线（${ma5:.2f}），说明上涨途中出现小幅回调，短期需看能否重新站回 5 日线。"
    elif ma20 is not None and close < ma20:
        status = f"股价已跌至 20 日均线（${ma20:.2f}）下方，短中期趋势偏弱，上方 {', '.join(below)} 构成短期压力。"
    else:
        status = f"股价位于 {len(above)}/{len(valid)} 条均线上方（支撑：{', '.join(above) or '无'}；压力：{', '.join(below) or '无'}），多空仍在博弈。"
    return f"💡 <b>怎么看均线？</b> 均线代表过去 N 天买入者的「平均成本」。{status}"


def _explain_rsi(rs: dict) -> str:
    val = rs.get("value")
    delta = rs.get("delta") or 0.0
    if val is None:
        return "💡 <b>怎么看 RSI？</b> 暂无足够历史数据计算 RSI(14)。"
    if val >= 70:
        zone = f"当前 RSI 为 <b>{val:.1f}</b>，位于 70 以上。该区间历史上既出现过继续上行，也出现过回落，方向需结合价格结构与成交量确认。"
    elif val <= 30:
        zone = f"当前 RSI 为 <b>{val:.1f}</b>，位于 30 以下。该区间历史上既出现过继续下行，也出现过反弹，需等待价格确认。"
    else:
        zone = f"当前 RSI 为 <b>{val:.1f}</b>，位于 30–70 区间。"
    trend_txt = f"较前日变化 <b>{delta:+.2f}</b>。"
    return f"💡 <b>怎么看 RSI？</b> RSI 是 0–100 的动量读数，统计最近 14 个交易日涨跌幅度的相对强弱。{zone}{trend_txt}"


def _explain_bollinger(bb: dict, close: float) -> str:
    pct_b = bb.get("pct_b")
    width = bb.get("width_pct")
    if pct_b is None:
        return "💡 <b>怎么看布林带？</b> 暂无足够数据计算布林带。"
    if pct_b >= 95:
        pos = "现价已触及甚至冲出布林上轨，短期属于极端强势或偏离均值过远，追高需防回踩通道内部。"
    elif pct_b >= 65:
        pos = f"现价位于通道上半区（%B = {pct_b:.1f}%），说明价格运行在偏强区间，上方距上轨（${bb['upper']:.2f}）仍有一定空间。"
    elif pct_b <= 5:
        pos = "现价贴近甚至跌破布林下轨，属于短期超跌位置，留意下轨附近的承接力度。"
    elif pct_b <= 35:
        pos = f"现价位于通道下半区（%B = {pct_b:.1f}%），走势偏弱，中轨（${bb['mid']:.2f}）是第一道反压。"
    else:
        pos = f"现价靠近布林中轨（%B = {pct_b:.1f}%），处于震荡中轴位置。"
    w_note = f"当前通道带宽 {width:.1f}%（{'波动率较大，日内起伏明显' if width >= 18 else '波动率温和收敛，警惕后续变盘'}）。"
    return f"💡 <b>怎么看布林带？</b> 布林带像股价运行的「弹性通道」。{pos}{w_note}"


def _explain_macd(mc: dict) -> str:
    dif, dea, hist = mc.get("dif"), mc.get("dea"), mc.get("hist")
    delta = mc.get("hist_delta") or 0.0
    if dif is None:
        return "💡 <b>怎么看 MACD？</b> 暂无足够数据计算 MACD。"
    if dif > dea and hist > 0:
        if delta >= 0:
            desc = "DIF 在 DEA 上方，柱体为正且较前日扩大，上行动能在增强。"
        else:
            desc = f"DIF 仍在 DEA 上方，柱体为正但较前日收窄（变化 {delta:+.3f}），上行动能在减弱。"
    elif dif < dea and hist < 0:
        if delta <= 0:
            desc = "DIF 在 DEA 下方，柱体为负且较前日扩大，下行动能在增强。"
        else:
            desc = f"DIF 仍在 DEA 下方，柱体为负但较前日收窄（变化 {delta:+.3f}），下行动能在减弱。"
    else:
        desc = f"当前 DIF 与 DEA 接近交叉（状态「{mc.get('status', '')}」），动能方向尚未确立。"
    return f"💡 <b>怎么看 MACD？</b> MACD 衡量趋势的「加速度」（柱体变长=加速，变短=减速）。{desc}"


def _explain_volume_today(s2: dict, s1: dict, pace: float | None) -> str:
    chg = float(s1["change"])
    v_m = float(s2["volume"]) / 1e6
    ma_m = float(s2["vol_ma20"]) / 1e6 if s2.get("vol_ma20") else 0.0
    r = pace or 1.0
    if chg >= 0 and r >= 1.2:
        takeaway = "今日「放量上涨」，说明真金白银在积极入场推高股价，上涨含金量较高。"
    elif chg >= 0 and r < 0.85:
        takeaway = "今日「缩量上涨」，说明拉升时追买资金偏谨慎，后续能否持续需要补量确认。"
    elif chg < 0 and r >= 1.2:
        takeaway = "今日「放量下跌」，说明卖盘集中涌出、资金分歧加大，短线需警惕惯性下探风险。"
    elif chg < 0 and r < 0.85:
        takeaway = "今日「缩量回调」，说明下跌时并没有恐慌性砸盘，更像是正常获利盘洗盘。"
    else:
        takeaway = f"今日成交 {v_m:.2f}M 股，接近 20 日均量（{ma_m:.2f}M 股），属于常态换手，多空没有出现极端失衡。"
    return f"💡 <b>怎么看今日量能？</b> 成交量代表资金参与热情。{takeaway}"


def _explain_10d_volume(stats: dict) -> str:
    exp_d, shr_d = stats["expand_days"], stats["shrink_days"]
    r3, ma20 = stats["recent3_avg"], stats["ma20_m"]
    ratio3 = (r3 / ma20) if ma20 > 0 else 1.0
    if ratio3 >= 1.15:
        recent_desc = f"最近 3 个交易日平均成交 {r3:.1f}M 股（高于 20 日均量），说明资金活跃度正在<b>升温放量</b>。"
    elif ratio3 <= 0.85:
        recent_desc = f"最近 3 个交易日平均成交 {r3:.1f}M 股（低于 20 日均量），说明市场整体处于<b>缩量观望</b>状态，通常预示变盘窗口临近。"
    else:
        recent_desc = f"最近 3 个交易日平均成交 {r3:.1f}M 股，贴近 20 日均量线，资金节奏较为平稳。"
    return (
        f"💡 <b>近 10 日量能解读</b>：近 {stats['n_days']} 个交易日中，有 <b>{exp_d} 天放量（蓝柱）</b>、"
        f"<b>{shr_d} 天缩量（灰柱）</b>。{recent_desc}"
    )


def _render_next_day_beginner_guide(
    symbol: str, s1: dict, s2: dict, s3: dict, levels: dict, upcoming_evs: list[dict]
) -> None:
    close = float(s1["close"])
    res_list = levels.get("resistances") or []
    sup_list = levels.get("supports") or []
    ma = s3["moving_averages"]
    vol_ma20 = s2.get("vol_ma20")

    st.markdown("### 🧭 下一交易日观察重点（初级投资者大白话指南）")
    st.caption("以下每一个价格和成交量门槛均直接来自真实行情计算，帮助你建立「看什么、为什么看、触发后意味着什么」的盘前清单。")

    cards_html = []

    if res_list:
        r1 = res_list[0]
        r_price, r_dist, r_note = r1["price"], r1["distance_pct"], r1.get("note", "前期高点/压力区")
        cards_html.append(
            f'<div class="watch-card" style="border-left-color:#DC2626">'
            f'<div class="watch-title">① 盯紧上方「天花板」（第一压力位）：${r_price:.2f}（距现价 {r_dist:+.2f}%）</div>'
            f'<div class="watch-body">'
            f'<b>为什么是这里？</b> 该位置对应 <b>{r_note}</b>。以前在这里买进被套的人，或者准备落袋为安的资金，容易在股价回到这里时卖出，所以形成「天花板」。<br>'
            f'<b>明天怎么看？</b> ① 如果明天盘中放量冲过 <b>${r_price:.2f}</b> 并且<b>收盘稳稳站在上方</b>，说明买盘把抛压全吃掉了，上涨空间打开；'
            f'② 如果只是盘中摸了一下就快速回落收长上影线，说明「天花板」依然有效，切忌在阻力位附近追高。'
            f'</div></div>'
        )

    if sup_list:
        p1 = sup_list[0]
        p_price, p_dist, p_note = p1["price"], p1["distance_pct"], p1.get("note", "前期低点/支撑区")
        cards_html.append(
            f'<div class="watch-card" style="border-left-color:#16A34A">'
            f'<div class="watch-title">② 盯紧下方「地板」（第一支撑位）：${p_price:.2f}（距现价 {p_dist:+.2f}%）</div>'
            f'<div class="watch-body">'
            f'<b>为什么是这里？</b> 该位置对应 <b>{p_note}</b>，是前期买方愿意出手承接的成本区，就像股价回落时的「地板」。<br>'
            f'<b>明天怎么看？</b> ① 如果明天继续回调到这里附近<b>缩量止跌</b>（跌不动了、留下长下影线），说明支撑有效，属于健康洗盘；'
            f'② 如果<b>放量直接砸穿 ${p_price:.2f}</b> 且尾盘拉不回来，说明防守失败，短线风险扩大，需转而观察更下一级支撑。'
            f'</div></div>'
        )

    ma5, ma20 = ma.get("MA5"), ma.get("MA20")
    if ma5 and ma20:
        rel_ma5 = "上方" if close >= ma5 else "下方"
        ma_action = (
            "若明天能守住 MA5，说明短线节奏极强；"
            if close >= ma5
            else f"若明天能重新收复 MA5（${ma5:.2f}），说明短线回调结束；若继续回踩，MA20（${ma20:.2f}）是中期结构的分界。"
        )
        cards_html.append(
            f'<div class="watch-card" style="border-left-color:#2563EB">'
            f'<div class="watch-title">③ 短中期强弱分水岭：MA5（${ma5:.2f}）与 MA20（${ma20:.2f}）</div>'
            f'<div class="watch-body">'
            f'<b>大白话理解：</b> <b>MA5</b> 是最近 1 周（5 个交易日）买家的平均成本，决定超短线强弱；<b>MA20</b> 是最近 1 个月的平均成本，是波段行情的「生命线」。<br>'
            f'<b>明天怎么看？</b> 当前收盘价 ${close:.2f} 位于 MA5 {rel_ma5}。{ma_action}'
            f'</div></div>'
        )

    if vol_ma20:
        v20_m = vol_ma20 / 1e6
        breakout_vol_m = v20_m * 1.3
        cards_html.append(
            f'<div class="watch-card" style="border-left-color:#EA580C">'
            f'<div class="watch-title">④ 判断「真假突破」的成交量门槛：{breakout_vol_m:.2f}M 股（20日均量的 1.3 倍）</div>'
            f'<div class="watch-body">'
            f'<b>新手最容易踩的坑：</b> 只看股价涨了就冲进去，结果买在「无量假突破」的山顶。<br>'
            f'<b>明天怎么看？</b> {symbol} 近 20 日平均每天成交 <b>{v20_m:.2f}M 股</b>。'
            f'如果明天向上突破压力位，理想状态是全天成交量放大到 <b>{breakout_vol_m:.2f}M 股以上</b>（RVOL ≥ 1.3x），代表机构真金白银在买；'
            f'反之，如果价格回调但成交量明显低于 <b>{v20_m * 0.8:.2f}M 股</b>（缩量），则不必过度恐慌。'
            f'</div></div>'
        )

    near_major = [e for e in upcoming_evs if e["importance"] >= 4 and e["days_until"] <= 14]
    if near_major:
        ev0 = near_major[0]
        cards_html.append(
            f'<div class="watch-card" style="border-left-color:#9333EA">'
            f'<div class="watch-title">⑤ 重大事件倒计时提醒：{ev0["title"]}（{ev0["date"]}，还有 {ev0["days_until"]} 天）</div>'
            f'<div class="watch-body">'
            f'<b>为什么明天就要提前留意？</b> 重大事件公布前几天，大资金往往会提前押注或避险减仓，导致股价波动率变大、技术图形容易出现「诱多/诱空」假动作。<br>'
            f'<b>操作纪律：</b> 建议先切换到上方「📅 催化剂」标签页看完该事件的<b>剧本分析</b>，在结果落地前控制好单笔仓位，不要满仓赌消息。'
            f'</div></div>'
        )

    st.markdown("".join(cards_html), unsafe_allow_html=True)


def render_daily_report_section(
    config: AppConfig,
    repo: MarketRepository,
    symbol: str,
    key_prefix: str = "dr",
    read_only_visitor: bool = False,
    show_header_and_kpi: bool = False,
) -> dict | None:
    """Render the Daily Closing Analysis Report section and return metadata for footer display."""
    st.markdown(DAILY_REPORT_CSS, unsafe_allow_html=True)

    df_1d = repo.get_bars_df(symbol, "1d")
    if df_1d.empty or len(df_1d) < 25:
        st.error("日线数据不足 25 个交易日，请先同步行情。")
        return None

    trade_dates = df_1d["timestamp_utc"].apply(lambda x: format_et_short(x, "1d")).tolist()
    selectable = list(reversed(trade_dates[24:]))

    if read_only_visitor:
        c1, c3 = st.columns([3.0, 1.2])
        with c1:
            chosen = st.selectbox(
                "选择收盘报告交易日（美东）",
                options=selectable,
                index=0,
                label_visibility="collapsed",
                key=f"{key_prefix}_chosen_date",
            )
        regen = False
        with c3:
            show_md = st.toggle("纯文本视图", value=False, key=f"{key_prefix}_show_md")
    else:
        c1, c2, c3 = st.columns([2.2, 1.2, 1.2])
        with c1:
            chosen = st.selectbox(
                "选择收盘报告交易日（美东）",
                options=selectable,
                index=0,
                label_visibility="collapsed",
                key=f"{key_prefix}_chosen_date",
            )
        with c2:
            regen = st.button("⚡ 重新计算日报", type="primary", width="stretch", key=f"{key_prefix}_regen")
        with c3:
            show_md = st.toggle("纯文本视图", value=False, key=f"{key_prefix}_show_md")

    saved = repo.get_daily_report(symbol, chosen)
    if (regen and not read_only_visitor) or saved is None:
        tf_map = {}
        for tf in ("1h", "30m", "15m"):
            d = repo.get_bars_df(symbol, tf)
            if not d.empty:
                tf_map[tf] = d
        gen = generate_daily_report(symbol=symbol, df_daily_raw=df_1d, tf_raw_map=tf_map, target_trade_date=chosen)
        if not read_only_visitor:
            repo.save_daily_report(
                symbol=symbol,
                trade_date=gen["trade_date"],
                report_dict=gen["report_dict"],
                report_markdown=gen["report_markdown"],
                source_summary=gen["source_summary"],
            )
            saved = repo.get_daily_report(symbol, chosen)
        else:
            saved = {
                "report_data": gen["report_dict"],
                "report_markdown": gen["report_markdown"],
                "generated_at_utc": gen["report_dict"]["generated_at_utc"],
            }

    rep = saved["report_data"]
    md = saved["report_markdown"]
    s1, s2, s3 = rep["section_1_price"], rep["section_2_volume"], rep["section_3_indicators"]
    levels = rep.get("section_4_levels", rep.get("section_4_support_resistance", {"supports": [], "resistances": []}))
    sc = rep["section_7_scenarios"]
    sess = classify_session(rep["trade_date"])
    evs_all = upcoming_events(rep["trade_date"], days=90, symbol=symbol)

    pace = s2.get("pace_rvol") or s2.get("rvol")

    if show_header_and_kpi:
        # ---------------- HERO (optional) ----------------
        sess_badge = {"normal": "b-green", "early_close": "b-amber", "closed": "b-gray"}.get(sess["status"], "b-gray")
        st.markdown(
            f'<div class="hero">'
            f'<h2>{symbol} · 每日收盘分析报告</h2>'
            f'<div class="sub">'
            f'<span class="badge {sess_badge}">{sess["label"]}</span>'
            f'<span class="badge b-blue">{sess["open"]}–{sess["close"]} ET · {sess["hours"]:.1f}h</span>'
            f'<span class="badge b-gray">报告日期 {rep["trade_date"]}</span>'
            f'<span class="badge b-gray">生成于 {format_dual_tz(saved["generated_at_utc"])}</span>'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        # ---------------- KPI (optional) ----------------
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("收盘", f"${s1['close']:.2f}", f"{s1['change']:+.2f} ({s1['change_pct']:+.2f}%)")
        k2.metric("振幅", f"{s1['amplitude_pct']:.2f}%", s1["candle_type"], delta_color="off")
        k3.metric("最高 / 最低", f"${s1['high']:.2f}", f"${s1['low']:.2f}", delta_color="off")
        k4.metric("节奏 RVOL", f"{pace:.2f}x" if pace else "N/A", s2.get("volume_state"), delta_color="off")
        k5.metric("成交量", f"{s2['volume']/1e6:.2f}M", s2.get("session_label", ""), delta_color="off")

    st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)

    tabs = st.tabs(["📊 技术面", "📅 催化剂", "📰 新闻", "🎯 情景推演", "🧭 下一交易日观察重点"])

    # ---------------- TAB 1: 可视化技术面 + 结构位（位于 MACD 下方） ----------------
    with tabs[0]:
        left, right = st.columns([1.08, 1])

        with left:
            with st.container(border=True):
                st.markdown("**均线系统对比（绿=现价在均线上方/支撑，红=现价在均线下方/压力）**")
                st.plotly_chart(_chart_ma_horizontal(s3["moving_averages"], float(s1["close"])), width="stretch", key=f"{key_prefix}_ma_h")
                st.markdown(f'<div class="interp-box">{_explain_ma(s3["moving_averages"], float(s1["close"]))}</div>', unsafe_allow_html=True)

                st.markdown("**RSI (14) 强弱区间（菱形为前日位置）**")
                rs = s3["rsi14"]
                st.plotly_chart(
                    _chart_rsi_horizontal(rs.get("value"), rs.get("prev"), rs.get("delta")),
                    width="stretch",
                    key=f"{key_prefix}_rsi_h",
                )
                st.markdown(f'<div class="interp-box">{_explain_rsi(rs)}</div>', unsafe_allow_html=True)

                st.markdown("**布林带 (20, 2) 当前价格所处位置**")
                bb = s3["bollinger"]
                if bb.get("lower") is not None and bb.get("upper") is not None:
                    st.plotly_chart(_chart_bollinger_horizontal(bb, float(s1["close"])), width="stretch", key=f"{key_prefix}_bb_h")
                    st.markdown(f'<div class="interp-box">{_explain_bollinger(bb, float(s1["close"]))}</div>', unsafe_allow_html=True)

                mc = s3["macd"]
                st.markdown(f"**MACD (12, 26, 9)** — `{mc['status']}`")
                if mc.get("dif") is not None:
                    st.plotly_chart(_chart_macd_horizontal(mc), width="stretch", key=f"{key_prefix}_macd_h")
                    st.markdown(f'<div class="interp-box">{_explain_macd(mc)}</div>', unsafe_allow_html=True)

        with right:
            with st.container(border=True):
                st.markdown("**量能对比（当日成交量 vs 20 日均量）**")
                st.plotly_chart(
                    _chart_volume_compare_horizontal(
                        float(s2["volume"]),
                        float(s2["vol_ma20"]) if s2.get("vol_ma20") else None,
                        float(pace) if pace else None,
                    ),
                    width="stretch",
                    key=f"{key_prefix}_vol_h",
                )
                st.markdown(f'<div class="interp-box">{_explain_volume_today(s2, s1, float(pace) if pace else None)}</div>', unsafe_allow_html=True)

                st.markdown("**近 10 个交易日成交量走势（蓝=放量 ≥ 20日均量，灰=缩量 < 20日均量）**")
                fig_10d, stats_10d = _chart_last_10d_volume(
                    df_1d,
                    rep["trade_date"],
                    float(s2["vol_ma20"]) if s2.get("vol_ma20") else None,
                )
                st.plotly_chart(fig_10d, width="stretch", key=f"{key_prefix}_vol10d")
                st.markdown(f'<div class="interp-box">{_explain_10d_volume(stats_10d)}</div>', unsafe_allow_html=True)
                st.caption("注：最右侧加粗黑框柱为当前报告交易日；橙色虚线为 20 日平均成交量基准线。")

        # 独立全宽行：关键结构位（压力位与支撑位）
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        st.markdown("#### 🧱 关键结构位（压力位与支撑位）")
        st.caption("结构位来源：当日高低 / 近 20 日波段极值 / 整数关口 / 未回补缺口 / 关键均线。")
        cl, cr = st.columns(2, gap="medium")
        for col, title, items, color, badge_bg in (
            (cl, "🔴 压力位（上方天花板）", levels.get("resistances", []), "#B91C1C", "#FEF2F2"),
            (cr, "🟢 支撑位（下方地板）", levels.get("supports", []), "#047857", "#F0FDF4"),
        ):
            with col:
                with st.container(border=True):
                    st.markdown(f"**{title}**")
                    if items:
                        rows_html = "".join(
                            f'<div class="lvl-row" style="align-items:center;padding:9px 4px;">'
                            f'<span class="lvl-price" style="color:{color};font-size:0.98rem;">${x["price"]:.2f}</span>'
                            f'<span style="display:flex;align-items:center;gap:8px;">'
                            f'<span style="background:{badge_bg};color:{color};padding:2px 8px;border-radius:999px;font-size:0.78rem;font-weight:600;">{x["distance_pct"]:+.2f}%</span>'
                            f'<span class="lvl-note" style="font-size:0.83rem;color:#475569;">{x.get("note","")}</span>'
                            f'</span></div>'
                            for x in items
                        )
                        st.markdown(rows_html, unsafe_allow_html=True)
                    else:
                        st.caption("暂无明确结构位")

    # ---------------- TAB 2: 催化剂（教学版 + 剧本分析） ----------------
    with tabs[1]:
        st.info(
            "**💡 投资入门提示：什么是「催化剂（Catalyst）」？**\n\n"
            "催化剂是指能够显著改变市场对一家公司未来盈利或估值预期的重大事件（如财报、交付数据、监管审批、美联储利率决议）。"
            "**为什么必须先看日历再看 K 线？** 因为重大事件公布瞬间往往引发隔夜跳空（Gap），原有的技术支撑位和压力位可能瞬间失效。"
            "下方每个事件都附带了**背景知识、核心意义、传导逻辑**以及**多情景剧本分析**，帮助你提前想清楚不同结果下该怎么应对。"
        )

        if evs_all:
            _evs_major = [e for e in evs_all if e["importance"] >= 4]
            _evs_minor = [e for e in evs_all if e["importance"] < 4]
            show_minor = st.toggle(
                f"显示常规数据事件（★3，共 {len(_evs_minor)} 条）",
                value=False,
                help="★4–5 为核心事件（财报 / 监管审批 / 美联储 / 通胀 / 非农），默认全部展示。",
            )
            for e in (_evs_major + (_evs_minor if show_minor else [])):
                hot_cls = "ev-card-hot" if e["importance"] >= 4 else ""
                stars = "★" * e["importance"]
                type_badge = (
                    '<span class="badge b-blue">公司核心事件</span>'
                    if e["symbol"] != "MACRO"
                    else '<span class="badge b-amber">宏观经济事件</span>'
                )
                checklist_html = "".join(
                    f"<div>• {item}</div>" for item in e.get("watch_checklist", [])
                )

                scenarios_html = ""
                if e.get("scenarios"):
                    sc_cards = []
                    for sc_item in e["scenarios"]:
                        tone_cls = {
                            "bull": "sc-bull",
                            "neutral": "sc-neutral",
                            "bear": "sc-bear",
                        }.get(sc_item.get("tone", "neutral"), "sc-neutral")
                        sc_cards.append(
                            f'<div class="sc-card {tone_cls}">'
                            f'<div class="sc-label">{sc_item["label"]}</div>'
                            f'<div class="sc-line"><b>对业务影响：</b>{sc_item["business_impact"]}</div>'
                            f'<div class="sc-line"><b>对股价影响：</b>{sc_item["stock_impact"]}</div>'
                            f'</div>'
                        )
                    scenarios_html = (
                        '<div class="sc-header">🎬 剧本分析（该事件可能出现的几种场景推演）</div>'
                        f'<div class="sc-grid">{"".join(sc_cards)}</div>'
                    )

                card_html = (
                    f'<div class="ev-card {hot_cls}">'
                    f'<div class="ev-date">{e["date"]} · 距报告日 T{e["days_until"]:+d} 天 · {type_badge} <span style="color:#DC2626">{stars}</span></div>'
                    f'<div class="ev-title">{e["title"]}</div>'
                    f'<div class="ev-summary"><b>一句话摘要：</b>{e.get("note", "")}</div>'
                    f'<div class="ev-grid">'
                    f'<div class="ev-box"><div class="ev-box-title">📖 背景知识（这是什么事件？）</div><div class="ev-box-text">{e.get("background", "暂无补充背景。")}</div></div>'
                    f'<div class="ev-box"><div class="ev-box-title">🎯 核心意义（为什么值得重点关注？）</div><div class="ev-box-text">{e.get("why_it_matters", "暂无补充说明。")}</div></div>'
                    f'<div class="ev-box"><div class="ev-box-title">⚡ 股价影响逻辑（如何传导到股价？）</div><div class="ev-box-text">{e.get("price_impact_logic", "暂无传导分析。")}</div></div>'
                    f'<div class="ev-box"><div class="ev-box-title">👀 初级读者重点看什么？</div><div class="ev-box-text">{checklist_html or "关注事件公布后的市场即时反应与成交量配合。"}</div></div>'
                    f'</div>'
                    f'{scenarios_html}'
                    f'</div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)
        else:
            st.caption("未来 90 天无已登记事件。")

    # ---------------- TAB 3: 中文新闻 ----------------
    with tabs[2]:
        if not read_only_visitor:
            h1, h2 = st.columns([1, 1])
            with h1:
                refresh = st.button("🔄 刷新并翻译最新新闻（近 7 天）", width="stretch", key=f"{key_prefix}_refresh_news")
            with h2:
                st.caption("来源：Tavily 全网新闻 + Alpaca News（只读）· 自动翻译为中文并提炼 ≤150 字概要")

            if refresh:
                with st.spinner("正在拉取最新新闻并翻译为中文..."):
                    try:
                        items = fetch_news(symbol, days=7, limit=20)
                        n = save_news(config.db_path, symbol, items, translate=True)
                        st.success(f"拉取 {len(items)} 条，新增 {n} 条（已自动翻译并缓存）。")
                    except AlpacaNewsError as exc:
                        st.warning(f"新闻拉取失败：{exc}")
        else:
            st.caption("来源：Tavily 全网新闻 + Alpaca News（只读缓存，每 2 小时自动保鲜）· 已翻译为中文并提炼 ≤150 字概要")

        news = cached_news(config.db_path, symbol, limit=20)
        if not read_only_visitor and news and any(not x.get("headline_zh") for x in news):
            with st.spinner("正在为本地缓存新闻补充中文翻译..."):
                translate_missing_news(config.db_path, symbol, limit=20)
                news = cached_news(config.db_path, symbol, limit=20)

        with st.container(border=True):
            if news:
                news_html = []
                for n in news:
                    ts = (n["published_at"] or "").replace("T", " ")[:16]
                    title_display = n["headline_zh"] or n["headline"]
                    sum_display = n["summary_zh"] or "（该快讯仅含标题，点击上方中文标题可查看英文原文详情）"
                    orig_sub = (
                        f" · 原标题：{n['headline']}"
                        if n["headline_zh"] and n["headline_zh"] != n["headline"]
                        else ""
                    )
                    news_html.append(
                        f'<div class="news-item">'
                        f'<div class="news-h"><a href="{n["url"]}" target="_blank" style="color:#0F172A;text-decoration:none">{title_display}</a></div>'
                        f'<div class="news-sum">{sum_display}</div>'
                        f'<div class="news-m">{ts} UTC · 来源：{n["source"]}{orig_sub}</div>'
                        f'</div>'
                    )
                st.markdown("".join(news_html), unsafe_allow_html=True)
            else:
                st.caption("暂无缓存新闻，点击上方「🔄 刷新并翻译最新新闻」按钮立即拉取。")

    # ---------------- TAB 4: 情景推演 ----------------
    with tabs[3]:
        cols = st.columns(3)
        meta = [("bullish", "看多", "#DC2626"), ("neutral", "震荡", "#6B7280"), ("bearish", "看空", "#059669")]
        for col, (k, label, color) in zip(cols, meta):
            with col:
                with st.container(border=True):
                    st.markdown(f"<div style='font-weight:700;color:{color};margin-bottom:8px'>{label}</div>", unsafe_allow_html=True)
                    st.markdown(f"**条件**：{sc[k]['condition']}")
                    st.markdown(f"**跟踪**：{sc[k]['observation']}")
        st.caption("情景条件为机械阈值，不代表概率。概率判断需结合催化剂日历。")

    # ---------------- TAB 5: 下一交易日观察重点 ----------------
    with tabs[4]:
        _render_next_day_beginner_guide(symbol, s1, s2, s3, levels, evs_all)

    if show_md:
        st.text_area("Markdown 原文", md, height=520, key=f"{key_prefix}_md_area")
    st.download_button(
        "⬇️ 导出 Markdown",
        md.encode("utf-8"),
        file_name=f"{symbol}_daily_{rep['trade_date']}.md",
        mime="text/markdown",
        width="content",
        key=f"{key_prefix}_dl_md",
    )

    return {
        "trade_date": rep["trade_date"],
        "generated_at_utc": saved["generated_at_utc"],
        "session_label": sess["label"],
        "session_hours": f"{sess['open']}–{sess['close']} ET · {sess['hours']:.1f}h",
        "source_summary": rep.get("source_summary", ""),
    }
