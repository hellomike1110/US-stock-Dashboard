"""股票研究/分析工作台 — 商务风格一站式主页面。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="股票研究/分析工作台",
    page_icon="📊",
    layout="wide",
)

from ui_helpers import (
    DATA_STATUS_LABELS,
    build_technical_chart,
    filter_df_by_range,
    init_context,
    render_sidebar,
)
from daily_report_section import render_daily_report_section
from src.analytics.indicators import compute_indicators
from src.analytics.technical_rules import detect_support_resistance
from src.config import SUPPORTED_TIMEFRAMES, WORKBENCH_TIMEFRAMES
from src.providers.alpaca_news import (
    fetch_news,
    get_last_news_fetch_utc,
    save_news,
)
from src.providers.sync_service import sync_symbol_timeframes
from src.utils.share_tunnel import (
    get_active_tunnel,
    get_lan_ip,
    start_public_tunnel,
    stop_public_tunnel,
)
from src.utils.time_utils import format_dual_tz, format_et_short, parse_iso_utc

MARKET_REFRESH_COOLDOWN_MIN = 30
NEWS_REFRESH_COOLDOWN_MIN = 120


def _is_stale(last_utc_iso: str | None, cooldown_minutes: int) -> bool:
    if not last_utc_iso:
        return True
    try:
        last_dt = parse_iso_utc(last_utc_iso)
        return (datetime.now(timezone.utc) - last_dt) >= timedelta(minutes=cooldown_minutes)
    except Exception:
        return True

PAGE_CSS = """
<style>
  .block-container {padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1320px;}
  .biz-banner {
    background: linear-gradient(125deg, #0B132B 0%, #1C2541 55%, #1E3A8A 100%);
    border-radius: 18px;
    padding: 46px 38px;
    min-height: 152px;
    color: #FFFFFF;
    margin-bottom: 24px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
    border-left: 6px solid #38BDF8;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
  }
  .biz-banner-title {font-size: 1.85rem; font-weight: 700; letter-spacing: -0.015em; margin: 0 0 10px 0; color: #FFFFFF;}
  .biz-banner-sub {font-size: 0.96rem; color: #CBD5E1; margin: 0; line-height: 1.5;}
  .biz-pill {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    background: rgba(255, 255, 255, 0.14);
    color: #E2E8F0;
    border: 1px solid rgba(255, 255, 255, 0.22);
    margin-left: 6px;
  }
  .biz-pill-accent {background: rgba(56, 189, 248, 0.22); color: #BAE6FD; border-color: rgba(56, 189, 248, 0.45);}
  .sec-header {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 22px 0 12px 0;
    padding-bottom: 8px;
    border-bottom: 2px solid #E2E8F0;
  }
  .sec-bar {width: 4px; height: 20px; border-radius: 2px; background: #1E3A8A; display: inline-block;}
  .sec-title {font-size: 1.15rem; font-weight: 700; color: #0F172A; margin: 0;}
  .sec-sub {font-size: 0.80rem; color: #64748B; margin-left: auto;}
  .kpi-strip {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 14px 16px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    margin-bottom: 10px;
  }
  .ref-footer {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 16px 20px;
    margin-top: 18px;
    font-size: 0.82rem;
    color: #475569;
    line-height: 1.75;
  }
  .ref-footer-title {font-size: 0.86rem; font-weight: 700; color: #334155; margin-bottom: 6px;}
</style>
"""
st.markdown(PAGE_CSS, unsafe_allow_html=True)

# Detect read-only visitor mode:
# - Locally: triggered via ?view=share
# - On Streamlit Cloud (PUBLIC_READ_ONLY=true): read-only by default unless ?admin=<ADMIN_PASSCODE> matches
qp = st.query_params
qp_symbol = str(qp.get("symbol", "")).strip().upper() or None
qp_admin = str(qp.get("admin", "")).strip()

config, repo = init_context()
is_admin_unlocked = bool(config.admin_passcode and qp_admin == config.admin_passcode)
read_only_visitor = (
    str(qp.get("view", "")).strip().lower() == "share"
    or (config.public_read_only and not is_admin_unlocked)
)

selected_symbol, selected_provider = render_sidebar(
    config,
    repo,
    read_only_visitor=read_only_visitor,
    default_symbol_override=qp_symbol,
)

# Auto-freshness sync with cooldown locks (works for both local & public read-only cloud visitors):
# - Market bars: auto incremental sync if >= 30 minutes since last OK sync
# - News (Tavily + Alpaca): auto fetch & translate if >= 2 hours since last fetch
_now_utc = datetime.now(timezone.utc)
_mkt_guard_key = f"_auto_mkt_checked_{selected_symbol}"
_last_mkt_check = st.session_state.get(_mkt_guard_key)
if _last_mkt_check is None or (_now_utc - _last_mkt_check) >= timedelta(minutes=5):
    st.session_state[_mkt_guard_key] = _now_utc
    last_ohlcv_utc = repo.get_last_sync_utc(selected_symbol, data_type="ohlcv")
    if _is_stale(last_ohlcv_utc, MARKET_REFRESH_COOLDOWN_MIN):
        with st.spinner(f"正在自动同步 {selected_symbol} 最新行情（每 {MARKET_REFRESH_COOLDOWN_MIN} 分钟自动保鲜）..."):
            try:
                sync_symbol_timeframes(
                    repo=repo,
                    config=config,
                    symbol=selected_symbol,
                    timeframes=SUPPORTED_TIMEFRAMES,
                    provider_override=selected_provider,
                )
            except Exception:
                pass

_news_guard_key = f"_auto_news_checked_{selected_symbol}"
_last_news_check = st.session_state.get(_news_guard_key)
if _last_news_check is None or (_now_utc - _last_news_check) >= timedelta(minutes=10):
    st.session_state[_news_guard_key] = _now_utc
    last_news_utc = get_last_news_fetch_utc(config.db_path, selected_symbol)
    if _is_stale(last_news_utc, NEWS_REFRESH_COOLDOWN_MIN):
        with st.spinner(f"正在自动拉取 {selected_symbol} 最新突发新闻并翻译（每 2 小时自动保鲜）..."):
            try:
                items = fetch_news(selected_symbol, days=7, limit=15)
                save_news(config.db_path, selected_symbol, items, translate=True)
            except Exception:
                pass

# Resolve symbol display name from SQLite
sym_meta = next((s for s in repo.list_symbols(active_only=False) if s["symbol"] == selected_symbol), None)
sym_name = sym_meta["name"] if sym_meta else selected_symbol
sym_exch = sym_meta["exchange"] if (sym_meta and sym_meta.get("exchange")) else "US Equity"

# ==============================================================================
# 顶栏：商务风格 Banner
# ==============================================================================
mode_pill = (
    '<span class="biz-pill biz-pill-accent">👁️ 只读访客模式</span>'
    if read_only_visitor
    else '<span class="biz-pill biz-pill-accent">🔒 本地只读投研模式</span>'
)
# 行情延迟提示：Alpaca 免费档 SIP 截止 now-16min（见 src/providers/alpaca_market_data.py）
data_lag_pill = (
    '<span style="display:inline-block;margin-left:6px;padding:4px 10px;border-radius:999px;'
    'background:#FEF3C7;color:#92400E;border:1px solid #FCD34D;font-size:11px;font-weight:600;">'
    '⏱ 行情延迟约 16 分钟（Alpaca SIP 免费档）</span>'
)
st.markdown(
    f'<div class="biz-banner">'
    f'<div>'
    f'<div class="biz-banner-title">股票研究 / 分析工作台 · {selected_symbol}</div>'
    f'<div class="biz-banner-sub">针对初级投资者掌握基本行情、技术分析和日常关注点练习</div>'
    f'</div>'
    f'<div><span class="biz-pill">{selected_symbol} · {sym_exch}</span>{data_lag_pill}{mode_pill}</div>'
    f'</div>',
    unsafe_allow_html=True,
)

# ==============================================================================
# 板块一：前一交易日基础信息
# ==============================================================================
df_1d_raw = repo.get_bars_df(selected_symbol, "1d")
latest_1d_date = format_et_short(df_1d_raw.iloc[-1]["timestamp_utc"], "1d") if not df_1d_raw.empty else "暂无数据"

st.markdown(
    f'<div class="sec-header">'
    f'<span class="sec-bar"></span>'
    f'<span class="sec-title">前一交易日基础信息</span>'
    f'<span class="sec-sub">交易日（美东）：{latest_1d_date}</span>'
    f'</div>',
    unsafe_allow_html=True,
)

if not df_1d_raw.empty:
    df_1d_ind = compute_indicators(df_1d_raw)
    d_latest = df_1d_ind.iloc[-1]
    d_prev = df_1d_ind.iloc[-2] if len(df_1d_ind) >= 2 else d_latest

    d_open = float(d_latest["open"])
    d_close = float(d_latest["close"])
    d_high = float(d_latest["high"])
    d_low = float(d_latest["low"])
    d_prev_close = float(d_prev["close"])
    d_chg = d_close - d_prev_close
    d_chg_pct = (d_chg / d_prev_close * 100.0) if d_prev_close else 0.0
    d_amp_pct = ((d_high - d_low) / d_prev_close * 100.0) if d_prev_close else 0.0
    d_vol = float(d_latest["volume"])
    d_rvol = float(d_latest["rvol"]) if pd.notna(d_latest.get("rvol")) else None
    d_rsi = float(d_latest["rsi14"]) if pd.notna(d_latest.get("rsi14")) else None
    d_macd_hist = float(d_latest["macd_hist"]) if pd.notna(d_latest.get("macd_hist")) else None
    d_macd_bull = (
        pd.notna(d_latest.get("macd_dif"))
        and pd.notna(d_latest.get("macd_dea"))
        and float(d_latest["macd_dif"]) > float(d_latest["macd_dea"])
    )

    with st.container(border=True):
        b1, b2, b3, b4, b5, b6 = st.columns([0.92, 1.05, 1.58, 0.92, 0.85, 1.0])
        b1.metric("开盘价", f"${d_open:.2f}", f"前收 ${d_prev_close:.2f}", delta_color="off")
        b2.metric("收盘价", f"${d_close:.2f}", f"{d_chg:+.2f} ({d_chg_pct:+.2f}%)")
        b3.metric("最高 / 最低", f"${d_high:.2f} - ${d_low:.2f}", f"振幅 {d_amp_pct:.2f}%", delta_color="off")
        b4.metric(
            "成交量",
            f"{d_vol / 1e6:.2f}M",
            f"RVOL {d_rvol:.2f}x" if d_rvol is not None else "日线量能",
            delta_color="off",
        )
        # RSI / MACD 只给读数与计算口径，不下「超买/超卖/多头/空头」结论
        b5.metric(
            "RSI (14)",
            f"{d_rsi:.1f}" if d_rsi is not None else "N/A",
            "0–100 区间" if d_rsi is not None else "数据不足",
            delta_color="off",
        )
        b6.metric(
            "MACD 柱状图",
            f"{d_macd_hist:+.3f}" if d_macd_hist is not None else "N/A",
            "柱体 = DIF − DEA" if d_macd_hist is not None else "数据不足",
            delta_color="off",
        )
else:
    st.warning(f"本地暂无 `{selected_symbol}` 日线数据，请在左侧边栏点击「增量同步全周期行情」。")

# ==============================================================================
# 板块二：K 线图
# ==============================================================================
st.markdown(
    '<div class="sec-header">'
    '<span class="sec-bar"></span>'
    '<span class="sec-title">K 线图</span>'
    '<span class="sec-sub">默认呈现：1天 · 5分钟 · 含盘前/盘后浅灰背景 · 高低点标注</span>'
    '</div>',
    unsafe_allow_html=True,
)

ctrl_left, ctrl_right = st.columns([1, 1])
with ctrl_left:
    range_key = st.radio(
        "呈现时间范围",
        options=["1D", "5D", "1M", "3M"],
        index=0,  # 默认：1天
        horizontal=True,
        format_func=lambda x: {"1D": "1天", "5D": "5天", "1M": "1个月", "3M": "3个月"}[x],
    )
with ctrl_right:
    timeframe = st.radio(
        "K 线周期",
        options=list(WORKBENCH_TIMEFRAMES),
        index=1,  # 默认：5分钟
        horizontal=True,
        format_func=lambda x: {"1m": "1分钟", "5m": "5分钟", "1h": "1小时", "1d": "1天"}[x],
    )

opt1, opt2, opt3, opt4, opt5, opt6, opt7 = st.columns([1.45, 0.85, 1.05, 0.85, 1.0, 0.95, 0.95])
with opt1:
    include_extended = st.checkbox(
        "包含盘前/盘后 (浅灰)",
        value=True,
        disabled=(timeframe == "1d"),
        help="默认开启：在正式交易时段（09:30-16:00 ET）前后分别叠加盘前（04:00-09:30）与盘后（16:00-20:00）浅灰背景",
    )
with opt2:
    show_high_low = st.checkbox(
        "高低点",
        value=True,
        help="默认开启：在 K 线图上标注最高点（H）与最低点（L）价格；1天全时段视图分别标出盘前/盘中/盘后各自的高低点",
    )
with opt3:
    ma_keys = ("MA5", "MA10", "MA20", "MA50", "MA200")
    active_count = sum(1 for k in ma_keys if st.session_state.get(f"wb_ma_{k}", False))
    pop_label = f"均线 ({active_count})" if active_count > 0 else "均线"
    selected_mas: list[str] = []
    with st.popover(pop_label, width="stretch"):
        st.caption("选择要在 K 线图上叠加的均线")
        for k in ma_keys:
            if st.checkbox(k, value=False, key=f"wb_ma_{k}"):
                selected_mas.append(k.lower())
with opt4:
    show_bb = st.checkbox("布林带", value=False)
with opt5:
    show_sr = st.checkbox("支撑/压力线", value=False)
with opt6:
    show_macd = st.checkbox("显示 MACD", value=False)
with opt7:
    show_rsi = st.checkbox("显示 RSI", value=False)

# Load K-line bars for selected timeframe
preferred_source = None
sources_for_tf = repo.get_available_sources(selected_symbol, timeframe)
if sources_for_tf:
    if selected_provider == "alpaca":
        for cand in ("alpaca_sip", "alpaca_iex"):
            if cand in sources_for_tf:
                preferred_source = cand
                break
    elif "yfinance" in sources_for_tf:
        preferred_source = "yfinance"

df_raw = repo.get_bars_df(selected_symbol, timeframe, source=preferred_source)
kline_meta: dict | None = None

if df_raw.empty:
    st.warning(f"本地 SQLite 中暂无 **{selected_symbol} ({timeframe})** 的行情数据，请在左侧边栏同步行情。")
else:
    latest_bar = df_raw.iloc[-1]
    kline_meta = {
        "symbol": selected_symbol,
        "timeframe": timeframe,
        "source": latest_bar["source"],
        "status_cn": DATA_STATUS_LABELS.get(latest_bar["data_status"], latest_bar["data_status"]),
        "latest_time": format_dual_tz(latest_bar["timestamp_utc"]),
        "fetched_time": format_dual_tz(latest_bar["fetched_at_utc"]),
        "sample_count": len(df_raw),
    }

    df_ind = compute_indicators(df_raw)
    chart_df = filter_df_by_range(
        df_ind,
        range_key=range_key,
        timeframe=timeframe,
        include_extended=include_extended,
    )

    if chart_df.empty:
        st.warning("当前筛选条件下暂无 K 线数据（请尝试勾选「包含盘前/盘后」或切换更长时间范围）。")
    else:
        if timeframe == "1d" and range_key == "1D":
            st.caption("💡 提示：选择「1天」范围时，建议将 K 线周期切换为「1分钟」或「5分钟」以查看日内走势。")
        elif timeframe == "1m" and range_key in ("1M", "3M"):
            st.caption("💡 提示：1 分钟 K 线本地默认缓存最近约 5~6 个交易日；如需查看 1 个月或 3 个月走势，建议切换为「5分钟」「1小时」或「1天」。")

        sr = detect_support_resistance(df_ind, timeframe=timeframe)
        fig = build_technical_chart(
            chart_df,
            symbol=selected_symbol,
            timeframe=timeframe,
            show_ma=False,
            selected_mas=selected_mas,
            show_bb=show_bb,
            show_sr=show_sr,
            show_macd=show_macd,
            show_rsi=show_rsi,
            show_high_low=show_high_low,
            sr=sr,
        )
        st.plotly_chart(fig, width="stretch", key="wb_kline_chart")

# ==============================================================================
# 板块三：每日收盘综合分析（不含重复蓝色 Banner 与重复收盘 KPI）
# ==============================================================================
st.markdown(
    '<div class="sec-header">'
    '<span class="sec-bar"></span>'
    '<span class="sec-title">每日收盘综合分析</span>'
    '<span class="sec-sub">可视化技术指标 · 结构位 · 催化剂剧本 · 中文新闻 · 次日观察指南</span>'
    '</div>',
    unsafe_allow_html=True,
)

report_meta = render_daily_report_section(
    config=config,
    repo=repo,
    symbol=selected_symbol,
    key_prefix="wb_dr",
    read_only_visitor=read_only_visitor,
    show_header_and_kpi=False,
)

# ==============================================================================
# 分享区（仅本地本人模式显示；云端公网托管时页面网址本身即 24h 永久分享链接）
# ==============================================================================
if not read_only_visitor and not config.public_read_only:
    st.divider()
    st.markdown("### 🔗 分享当前工作台（只读观摩链接）")
    st.caption("生成的链接会自动进入「只读访客模式」：他人可以直接观看图表、切换周期与阅读分析，但无法添加标的、同步行情或修改任何数据。")

    active_tunnel = get_active_tunnel()
    btn_col1, btn_col2, _ = st.columns([1.4, 1.1, 2.5])
    with btn_col1:
        share_clicked = st.button("🔗 生成分享链接（只读）", type="primary", width="stretch", key="btn_generate_share")
    with btn_col2:
        stop_clicked = False
        if active_tunnel:
            stop_clicked = st.button("🛑 停止公网分享", width="stretch", key="btn_stop_share")

    if stop_clicked:
        stop_public_tunnel()
        st.session_state["show_share_box"] = False
        st.success("已停止公网临时分享通道。")
        st.rerun()

    if share_clicked:
        st.session_state["show_share_box"] = True
        with st.spinner("正在生成只读分享链接并开启 Cloudflare 公网临时通道（约需 5~10 秒）..."):
            pub_url, pub_msg = start_public_tunnel(port=8501, timeout_sec=20.0)
            st.session_state["share_pub_url"] = pub_url
            st.session_state["share_pub_msg"] = pub_msg

    if st.session_state.get("show_share_box") or active_tunnel:
        lan_ip = get_lan_ip()
        query_tail = f"/?view=share&symbol={selected_symbol}"
        lan_share_url = f"http://{lan_ip}:8501{query_tail}"
        local_preview_url = f"http://localhost:8501{query_tail}"

        pub_base = (active_tunnel["url"] if active_tunnel else None) or st.session_state.get("share_pub_url")
        if pub_base:
            st.success(st.session_state.get("share_pub_msg", "公网只读分享通道运行中"))
            st.markdown("**🌐 公网只读分享链接（任何网络下他人可直接点击观看，不可修改）**：")
            st.code(f"{pub_base}{query_tail}", language="text")
        elif st.session_state.get("share_pub_msg"):
            st.info(
                f"ℹ️ {st.session_state['share_pub_msg']}\n\n"
                "如需向**外网/不同 Wi-Fi** 的朋友一键生成 HTTPS 公网只读链接，可在 Mac 安装免费的 `cloudflared`。"
            )

        st.markdown("**📶 同 Wi-Fi / 局域网只读分享链接（同一网络下手机/电脑可直接打开观看，不可修改）**：")
        st.code(lan_share_url, language="text")
        st.caption(f"本机预览访客效果链接：`{local_preview_url}`")

# ==============================================================================
# 页面最底部：数据溯源与参考信息（原 K 线信息条 + 原报告时间信息统一收纳于此）
# ==============================================================================
footer_lines = []
if kline_meta:
    footer_lines.append(
        f"<b>K 线行情溯源：</b>标的 <code>{kline_meta['symbol']}</code> ｜ 周期 <code>{kline_meta['timeframe']}</code> ｜ "
        f"数据源 <code>{kline_meta['source']}</code>（{kline_meta['status_cn']}）｜ "
        f"最新 K 线时间：{kline_meta['latest_time']} ｜ 最近同步：{kline_meta['fetched_time']} ｜ 本地样本数：{kline_meta['sample_count']} 根"
    )
if report_meta:
    footer_lines.append(
        f"<b>每日收盘报告溯源：</b>报告日期 <code>{report_meta['trade_date']}</code> ｜ "
        f"交易时段：{report_meta['session_label']}（{report_meta['session_hours']}）｜ "
        f"报告生成时间：{format_dual_tz(report_meta['generated_at_utc'])}"
    )
footer_lines.append("<b>自动保鲜机制：</b>行情每 30 分钟自动增量同步、新闻（Tavily + Alpaca）每 2 小时自动刷新翻译，冷却期内直读本地缓存。")
footer_lines.append("<b>免责声明：</b>本系统基于真实行情与确定性技术规则生成，仅用于个人美股研究与复盘辅助，不构成任何投资建议或自动交易指令。")

st.markdown(
    '<div class="ref-footer">'
    '<div class="ref-footer-title">📌 数据溯源与参考信息</div>'
    + "<br>".join(footer_lines)
    + "</div>",
    unsafe_allow_html=True,
)
