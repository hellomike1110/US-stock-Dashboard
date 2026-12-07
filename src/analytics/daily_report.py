"""Daily closing analysis report generator (7 required sections, 100% data-backed)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.analytics.indicators import FORMULA_SPEC, compute_indicators
from src.analytics.technical_rules import (
    analyze_multi_timeframe,
    analyze_volume_price_patterns,
    classify_trend,
    detect_support_resistance,
)
from src.utils.time_utils import format_dual_tz, format_et_short, utc_now_iso
from src.analytics.session import classify_session, pace_rvol, volume_state_from_pace, session_volume
from src.analytics.levels import build_levels
from src.analytics.events import upcoming as upcoming_events


def _fmt(val: Any, prefix: str = "", suffix: str = "", digits: int = 2) -> str:
    if val is None or (isinstance(val, float) and np.isnan(val)) or pd.isna(val):
        return "N/A"
    return f"{prefix}{float(val):,.{digits}f}{suffix}"


def generate_daily_report(
    symbol: str,
    df_daily_raw: pd.DataFrame,
    tf_raw_map: dict[str, pd.DataFrame] | None = None,
    target_trade_date: str | None = None,
) -> dict[str, Any]:
    """Generate a structured 7-section daily analysis report for a specific trading date."""
    if df_daily_raw is None or len(df_daily_raw) < 25:
        raise ValueError("日线历史数据不足（需至少 25 个交易日）以生成每日分析报告。")

    df_d = compute_indicators(df_daily_raw)
    df_d["trade_date"] = df_d["timestamp_utc"].apply(lambda x: format_et_short(x, "1d"))

    if target_trade_date:
        matches = df_d.index[df_d["trade_date"] == target_trade_date].tolist()
        if not matches:
            raise ValueError(f"未找到交易日 {target_trade_date} 的日线数据。")
        end_idx = matches[-1]
        df_slice = df_d.iloc[: end_idx + 1].copy()
    else:
        df_slice = df_d.copy()

    if len(df_slice) < 25:
        raise ValueError("所选交易日之前的历史数据不足 25 个交易日。")

    latest = df_slice.iloc[-1]
    prev = df_slice.iloc[-2]
    trade_date = str(latest["trade_date"])

    # Compute indicators on other timeframes if available (up to latest bar)
    tf_enriched: dict[str, pd.DataFrame] = {"1d": df_slice}
    if tf_raw_map:
        for tf in ("1h", "30m", "15m"):
            raw = tf_raw_map.get(tf)
            if raw is not None and not raw.empty:
                # Filter intraday bars <= end of target trade_date in ET
                enriched = compute_indicators(raw)
                enriched["_et_date"] = enriched["timestamp_utc"].apply(
                    lambda x: format_et_short(x, "1d")
                )
                sub = enriched[enriched["_et_date"] <= trade_date]
                if not sub.empty:
                    tf_enriched[tf] = sub

    trend_1d = classify_trend(df_slice, timeframe="1d")
    sr = detect_support_resistance(df_slice, timeframe="1d")
    patterns = analyze_volume_price_patterns(df_slice, sr, timeframe="1d")
    mtf = analyze_multi_timeframe(tf_enriched)

    # 1. Price performance
    open_p = float(latest["open"])
    high_p = float(latest["high"])
    low_p = float(latest["low"])
    close_p = float(latest["close"])
    prev_close = float(prev["close"])
    chg = close_p - prev_close
    chg_pct = (chg / prev_close) * 100.0
    amp_pct = ((high_p - low_p) / prev_close) * 100.0
    candle_type = "阳线" if close_p > open_p else ("阴线" if close_p < open_p else "十字星")

    sec1 = {
        "trade_date": trade_date,
        "open": round(open_p, 2),
        "high": round(high_p, 2),
        "low": round(low_p, 2),
        "close": round(close_p, 2),
        "prev_close": round(prev_close, 2),
        "change": round(chg, 2),
        "change_pct": round(chg_pct, 2),
        "amplitude_pct": round(amp_pct, 2),
        "candle_type": candle_type,
        "summary": (
            f"{symbol} 于 {trade_date} 收于 ${close_p:.2f}（{chg:+.2f} / {chg_pct:+.2f}%），"
            f"开盘 ${open_p:.2f}，最高 ${high_p:.2f}，最低 ${low_p:.2f}，全天振幅 {amp_pct:.2f}%，收出{candle_type}。"
        ),
    }

    # 2. Volume vs 20-day average — SESSION AWARE (half-days are 3.5h, not 6.5h)
    session = classify_session(trade_date)
    vol = float(latest["volume"])
    vol_ma20 = float(latest["vol_ma20"]) if not pd.isna(latest["vol_ma20"]) else None
    raw_rvol = float(latest["rvol"]) if not pd.isna(latest["rvol"]) else None

    rth_vol = None
    _intraday = (tf_raw_map or {}).get("1h")
    if _intraday is not None and not _intraday.empty and "timestamp_et" in _intraday.columns:
        _day = _intraday[_intraday["timestamp_et"].astype(str).str.slice(0, 10) == trade_date]
        rth_vol = session_volume(_day, session)

    pace = pace_rvol(raw_rvol, session)
    vol_state = volume_state_from_pace(pace)

    sec2 = {
        "volume": int(round(vol)),
        "vol_ma20": int(round(vol_ma20)) if vol_ma20 else None,
        "rvol": round(raw_rvol, 2) if raw_rvol is not None else None,
        "rth_volume": int(round(rth_vol)) if rth_vol else None,
        "pace_rvol": round(pace, 2) if pace is not None else None,
        "session_label": session["label"],
        "session_hours": session["hours"],
        "volume_state": vol_state,
        "summary": (
            f"当日成交量 {vol:,.0f} 股（{session['label']}，常规时长 {session['hours']:.1f}h）。"
            f"20 日均量 {_fmt(vol_ma20, digits=0)} 股按 6.5h 基准计。"
            f"原始 RVOL = {_fmt(raw_rvol, suffix='x')}；"
            f"**按交易时长折算的节奏 RVOL = {_fmt(pace, suffix='x')}（{vol_state}）**。"
            + (f"（其中常规时段 {rth_vol:,.0f} 股）" if rth_vol else "")
        ),
    }

    # 3. Technical indicators changes
    rsi_now = float(latest["rsi14"]) if not pd.isna(latest["rsi14"]) else None
    rsi_prev = float(prev["rsi14"]) if not pd.isna(prev["rsi14"]) else None
    rsi_diff = (rsi_now - rsi_prev) if (rsi_now is not None and rsi_prev is not None) else None

    dif_now = float(latest["macd_dif"]) if not pd.isna(latest["macd_dif"]) else None
    dea_now = float(latest["macd_dea"]) if not pd.isna(latest["macd_dea"]) else None
    hist_now = float(latest["macd_hist"]) if not pd.isna(latest["macd_hist"]) else None
    hist_prev = float(prev["macd_hist"]) if not pd.isna(prev["macd_hist"]) else None

    macd_cross = "无交叉"
    if (
        dif_now is not None
        and dea_now is not None
        and not pd.isna(prev["macd_dif"])
        and not pd.isna(prev["macd_dea"])
    ):
        if float(prev["macd_dif"]) <= float(prev["macd_dea"]) and dif_now > dea_now:
            macd_cross = "当日金叉"
        elif float(prev["macd_dif"]) >= float(prev["macd_dea"]) and dif_now < dea_now:
            macd_cross = "当日死叉"
        elif dif_now > dea_now:
            macd_cross = "多头排列（DIF > DEA）"
        else:
            macd_cross = "空头排列（DIF < DEA）"

    bb_pct = float(latest["bb_pct_b"]) if not pd.isna(latest["bb_pct_b"]) else None
    bb_width = float(latest["bb_width"]) if not pd.isna(latest["bb_width"]) else None

    ma_snapshot = {
        f"MA{n}": round(float(latest[f"ma{n}"]), 2)
        if not pd.isna(latest[f"ma{n}"])
        else None
        for n in (5, 10, 20, 50, 200)
    }

    sec3 = {
        "moving_averages": ma_snapshot,
        "macd": {
            "dif": round(dif_now, 3) if dif_now is not None else None,
            "dea": round(dea_now, 3) if dea_now is not None else None,
            "hist": round(hist_now, 3) if hist_now is not None else None,
            "hist_delta": round(hist_now - hist_prev, 3)
            if (hist_now is not None and hist_prev is not None)
            else None,
            "status": macd_cross,
        },
        "rsi14": {
            "value": round(rsi_now, 2) if rsi_now is not None else None,
            "delta": round(rsi_diff, 2) if rsi_diff is not None else None,
        },
        "bollinger": {
            "upper": round(float(latest["bb_upper"]), 2) if not pd.isna(latest["bb_upper"]) else None,
            "mid": round(float(latest["bb_mid"]), 2) if not pd.isna(latest["bb_mid"]) else None,
            "lower": round(float(latest["bb_lower"]), 2) if not pd.isna(latest["bb_lower"]) else None,
            "pct_b": round(bb_pct * 100.0, 1) if bb_pct is not None else None,
            "width_pct": round(bb_width * 100.0, 2) if bb_width is not None else None,
        },
    }

    # 4. Key support & resistance
    nearest_sup = sr["supports"][0]["price"] if sr["supports"] else (ma_snapshot["MA20"] or round(low_p, 2))
    nearest_res = sr["resistances"][0]["price"] if sr["resistances"] else round(high_p * 1.02, 2)

    # 5. Multi-timeframe trend analysis -> mtf

    # 6. Next trading day watchlist
    watch_points = [
        f"上方第一压力位观察：${nearest_res:.2f}（距当前收盘 {(nearest_res - close_p)/close_p*100:+.2f}%），关注放量站稳或冲高回落风险。",
        f"下方第一支撑位观察：${nearest_sup:.2f}（距当前收盘 {(nearest_sup - close_p)/close_p*100:+.2f}%），关注回踩承接力度。",
    ]
    if ma_snapshot["MA20"]:
        watch_points.append(
            f"短期生命线 MA20（${ma_snapshot['MA20']:.2f}）得失，以及日内量能是否达到 20 日均量（{_fmt(vol_ma20, digits=0)} 股）的 1.3 倍以上。"
        )
    if patterns["false_breakout_risk"]["detected"]:
        watch_points.append("警惕当前已触发的假突破风险，观察次日能否重新收复关键阻力位。")

    # 7. Bullish / Bearish / Neutral scenarios with quantitative conditions
    scenarios = {
        "bullish": {
            "title": "看多情景 (Bullish)",
            "condition": (
                f"有效突破并收盘站稳第一压力位 ${nearest_res:.2f} 上方，"
                f"且伴随相对成交量 RVOL >= 1.3x（高于 20 日均量 {_fmt(vol_ma20, digits=0)} 股的 1.3 倍）"
                + (
                    f"，同时 1H 周期维持上升结构。"
                    if len(tf_enriched) > 1
                    else "。"
                )
            ),
            "observation": (
                f"若条件成立，上方可进一步观察次级压力位 "
                + (
                    f"${sr['resistances'][1]['price']:.2f}"
                    if len(sr["resistances"]) > 1
                    else f"布林上轨 {_fmt(sec3['bollinger']['upper'], prefix='$')}"
                )
                + " 一带的表现；突破后若缩量回踩不破该位置，可确认趋势延续。"
            ),
        },
        "bearish": {
            "title": "看空情景 (Bearish)",
            "condition": (
                f"放量跌破第一支撑位 ${nearest_sup:.2f}（RVOL >= 1.2x 且收盘无法收回）"
                + (
                    f"，或跌破 MA20（${ma_snapshot['MA20']:.2f}）导致 MACD 柱体持续走弱。"
                    if ma_snapshot["MA20"]
                    else "。"
                )
            ),
            "observation": (
                f"若条件成立，下行需重点留意次级支撑位 "
                + (
                    f"${sr['supports'][1]['price']:.2f}"
                    if len(sr["supports"]) > 1
                    else f"布林下轨 {_fmt(sec3['bollinger']['lower'], prefix='$')}"
                )
                + " 附近的防守情况，谨防小周期空头扩散至日线。"
            ),
        },
        "neutral": {
            "title": "中性震荡情景 (Neutral)",
            "condition": (
                f"价格在支撑位 ${nearest_sup:.2f} 与压力位 ${nearest_res:.2f} 区间内运行，"
                "且成交量维持在 20 日均量附近（RVOL 介于 0.75x ~ 1.25x）。"
            ),
            "observation": "区间未有效突破前以观察为主，避免在区间中轴追涨杀跌，等待量价选择方向。",
        },
    }

    _events = upcoming_events(trade_date, days=45, symbol=symbol)
    if _events:
        event_lines = "\n".join(
            f"- **{e['date']}（T{e['days_until']:+d}）** {e['title']}"
            + ("　`重要度 " + "★" * e["importance"] + "`" if e["importance"] >= 3 else "")
            + (f"\n  - {e['note']}" if e.get("note") else "")
            for e in _events
        )
    else:
        event_lines = "- 未来 45 天无已登记的催化剂事件。"

    source_summary = (
        f"数据源: {latest['source']} | 状态: {latest['data_status']} | "
        f"最新K线: {format_dual_tz(latest['timestamp_utc'])} | "
        f"日线样本量: {len(df_slice)} 条"
    )

    levels = build_levels(df_slice, close_p, max_each=4)
    sec3["macd"]["hist_prev"] = (
        round(float(prev["macd_hist"]), 3) if not pd.isna(prev["macd_hist"]) else None
    )
    sec3["rsi14"]["prev"] = (
        round(float(prev["rsi14"]), 2) if not pd.isna(prev["rsi14"]) else None
    )

    report_dict = {
        "symbol": symbol,
        "trade_date": trade_date,
        "generated_at_utc": utc_now_iso(),
        "source_summary": source_summary,
        "section_1_price": sec1,
        "section_2_volume": sec2,
        "section_3_indicators": sec3,
        "section_4_support_resistance": sr,
        "section_4_levels": levels,
        "event_lines": event_lines,
        "events": _events,
        "section_5_multi_timeframe": mtf,
        "section_6_next_day_watch": watch_points,
        "section_7_scenarios": scenarios,
        "patterns": patterns,
        "trend_1d": trend_1d,
        "formula_spec": FORMULA_SPEC,
    }

    report_md = render_report_markdown(report_dict)
    return {
        "trade_date": trade_date,
        "source_summary": source_summary,
        "report_dict": report_dict,
        "report_markdown": report_md,
    }


def render_report_markdown(r: dict[str, Any]) -> str:
    s1 = r["section_1_price"]
    s2 = r["section_2_volume"]
    s3 = r["section_3_indicators"]
    sr = r["section_4_support_resistance"]
    mtf = r["section_5_multi_timeframe"]
    watch = r["section_6_next_day_watch"]
    sc = r["section_7_scenarios"]
    ma = s3["moving_averages"]

    levels = r.get("section_4_levels") or {"supports": [], "resistances": []}

    def _lvl_line(x):
        return f"- **${x['price']:.2f}**（距收盘 {x['distance_pct']:+.2f}%）— {x.get('note', '')}"

    sup_lines = "\n".join(_lvl_line(x) for x in levels["supports"]) or "- 下方暂无明确结构位。"
    res_lines = "\n".join(_lvl_line(x) for x in levels["resistances"]) or "- 上方暂无明确结构位。"

    mtf_lines = "\n".join(
        [
            f"- **{item['timeframe']}**: {item['direction']}（评分 {item['score']:+d}，最新收盘 {_fmt(item.get('latest_close'), prefix='$')} @ {item.get('latest_ts_et', '')} ET）"
            for item in mtf["timeframes"]
        ]
    )

    watch_lines = "\n".join([f"{i+1}. {w}" for i, w in enumerate(watch)])

    return f"""# {r['symbol']} 每日收盘技术分析报告（{r['trade_date']}）

> **数据溯源**：{r['source_summary']}
> **免责声明**：本报告完全基于真实历史行情与确定性技术指标生成，仅用于个人投资研究与复盘辅助，不构成任何自动交易指令或投资建议。

---

## 1. 当日价格表现
- {s1['summary']}
- **开盘 / 最高 / 最低 / 收盘**：`${s1['open']:.2f}` / `${s1['high']:.2f}` / `${s1['low']:.2f}` / `${s1['close']:.2f}`
- **较前收涨跌**：`{s1['change']:+.2f}` (`{s1['change_pct']:+.2f}%`) | **振幅**：`{s1['amplitude_pct']:.2f}%` | **K线形态**：{s1['candle_type']}

## 2. 成交量与历史均值对比
- {s2['summary']}

## 3. 技术指标变化
- **均线系统**：MA5 `{_fmt(ma['MA5'], prefix='$')}` | MA10 `{_fmt(ma['MA10'], prefix='$')}` | MA20 `{_fmt(ma['MA20'], prefix='$')}` | MA50 `{_fmt(ma['MA50'], prefix='$')}` | MA200 `{_fmt(ma['MA200'], prefix='$')}`
- **MACD (12, 26, 9)**：DIF `{_fmt(s3['macd']['dif'], digits=3)}` | DEA `{_fmt(s3['macd']['dea'], digits=3)}` | 柱体 `{_fmt(s3['macd']['hist'], digits=3)}`（前日 `{_fmt(s3['macd'].get('hist_prev'), digits=3)}` → 变化 `{_fmt(s3['macd']['hist_delta'], digits=3)}`）— **{s3['macd']['status']}**
- **RSI (14)**：`{_fmt(s3['rsi14']['value'])}`（前日 `{_fmt(s3['rsi14'].get('prev'))}` → 变化 `{_fmt(s3['rsi14']['delta'])}`）
- **布林带 (20, 2)**：上轨 `{_fmt(s3['bollinger']['upper'], prefix='$')}` | 中轨 `{_fmt(s3['bollinger']['mid'], prefix='$')}` | 下轨 `{_fmt(s3['bollinger']['lower'], prefix='$')}` | %B `{_fmt(s3['bollinger']['pct_b'], suffix='%')}` | 带宽 `{_fmt(s3['bollinger']['width_pct'], suffix='%')}`

## 4. 关键支撑和压力
### 关键压力位（上方）
{res_lines}

### 关键支撑位（下方）
{sup_lines}

## 5. 多周期趋势分析
- **共振结论**：{mtf['alignment_summary']}
{mtf_lines}

## 6. 下一交易日观察重点
{watch_lines}

## 7. 三种情景推演及成立条件
### {sc['bullish']['title']}
- **成立条件**：{sc['bullish']['condition']}
- **跟踪要点**：{sc['bullish']['observation']}

### {sc['bearish']['title']}
- **成立条件**：{sc['bearish']['condition']}
- **跟踪要点**：{sc['bearish']['observation']}

### {sc['neutral']['title']}
- **成立条件**：{sc['neutral']['condition']}
- **跟踪要点**：{sc['neutral']['observation']}

## 8. 近期催化剂日历（未来 45 天）
{r.get('event_lines', '')}

> 事件窗口内，技术信号的有效性会下降：跳空可以一次性抹掉支撑/压力。请先看日历，再看图形。
"""
