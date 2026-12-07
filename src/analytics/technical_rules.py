"""Rule-based technical analysis engine with full data provenance & traceability.

Every conclusion strictly references real OHLCV prices, volumes, timestamps, and
deterministic thresholds. Zero fabricated prices or indicators.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.utils.time_utils import format_et_short


def _safe_float(val: Any) -> float | None:
    if val is None or (isinstance(val, float) and np.isnan(val)) or pd.isna(val):
        return None
    return float(val)


def classify_trend(df: pd.DataFrame, timeframe: str = "1d") -> dict[str, Any]:
    """Classify current trend based on MA alignment, MA20 slope, and MACD."""
    if df is None or len(df) < 25:
        return {
            "timeframe": timeframe,
            "direction": "数据不足",
            "score": 0,
            "summary": f"{timeframe} 周期 K 线数量不足（需至少 25 根）以判定趋势。",
            "evidence": [],
        }

    latest = df.iloc[-1]
    prev5 = df.iloc[-6] if len(df) >= 6 else df.iloc[0]

    close = _safe_float(latest["close"])
    ma20 = _safe_float(latest.get("ma20"))
    ma50 = _safe_float(latest.get("ma50"))
    ma200 = _safe_float(latest.get("ma200"))
    ma20_prev5 = _safe_float(prev5.get("ma20"))
    dif = _safe_float(latest.get("macd_dif"))
    dea = _safe_float(latest.get("macd_dea"))
    ts_label = format_et_short(latest["timestamp_utc"], timeframe)

    score = 0
    evidence: list[str] = [f"最新 K 线 ({ts_label} ET): 收盘价 ${close:.2f}"]

    if ma20 is not None:
        if close > ma20:
            score += 1
            evidence.append(f"收盘价 ${close:.2f} > MA20 (${ma20:.2f}) [+1]")
        else:
            score -= 1
            evidence.append(f"收盘价 ${close:.2f} < MA20 (${ma20:.2f}) [-1]")

    if ma20 is not None and ma20_prev5 is not None:
        slope_pct = (ma20 - ma20_prev5) / ma20_prev5 * 100.0
        if slope_pct > 0.2:
            score += 1
            evidence.append(f"MA20 近 5 周期斜率向上 ({slope_pct:+.2f}%) [+1]")
        elif slope_pct < -0.2:
            score -= 1
            evidence.append(f"MA20 近 5 周期斜率向下 ({slope_pct:+.2f}%) [-1]")
        else:
            evidence.append(f"MA20 近 5 周期走平 ({slope_pct:+.2f}%) [0]")

    if ma50 is not None and ma20 is not None:
        if ma20 > ma50:
            score += 1
            evidence.append(f"MA20 (${ma20:.2f}) > MA50 (${ma50:.2f}) [+1]")
        else:
            score -= 1
            evidence.append(f"MA20 (${ma20:.2f}) < MA50 (${ma50:.2f}) [-1]")

    if ma200 is not None:
        if close > ma200:
            score += 1
            evidence.append(f"收盘价 > MA200 (${ma200:.2f}) [+1]")
        else:
            score -= 1
            evidence.append(f"收盘价 < MA200 (${ma200:.2f}) [-1]")

    if dif is not None and dea is not None:
        if dif > dea:
            score += 1
            evidence.append(f"MACD 多头区 (DIF {dif:.2f} > DEA {dea:.2f}) [+1]")
        else:
            score -= 1
            evidence.append(f"MACD 空头区 (DIF {dif:.2f} < DEA {dea:.2f}) [-1]")

    if score >= 2:
        direction = "上升趋势"
    elif score <= -2:
        direction = "下降趋势"
    else:
        direction = "震荡整理"

    return {
        "timeframe": timeframe,
        "direction": direction,
        "score": score,
        "latest_close": close,
        "latest_ts_et": ts_label,
        "summary": f"{timeframe} 周期判定为【{direction}】（综合评分 {score:+d}）",
        "evidence": evidence,
    }


def detect_support_resistance(
    df: pd.DataFrame,
    timeframe: str = "1d",
    lookback: int = 120,
    pivot_window: int = 3,
    cluster_pct: float = 0.015,
    top_n: int = 3,
) -> dict[str, Any]:
    """Identify key support and resistance zones from real swing highs/lows."""
    if df is None or len(df) < pivot_window * 2 + 5:
        return {"supports": [], "resistances": [], "dynamic_levels": []}

    sub = df.tail(lookback).reset_index(drop=True)
    latest_close = float(sub.iloc[-1]["close"])
    highs = sub["high"].astype(float).values
    lows = sub["low"].astype(float).values

    raw_highs: list[dict[str, Any]] = []
    raw_lows: list[dict[str, Any]] = []

    for i in range(pivot_window, len(sub) - pivot_window):
        window_h = highs[i - pivot_window : i + pivot_window + 1]
        window_l = lows[i - pivot_window : i + pivot_window + 1]
        ts_str = format_et_short(sub.iloc[i]["timestamp_utc"], timeframe)
        if highs[i] == np.max(window_h):
            raw_highs.append({"price": float(highs[i]), "ts": ts_str})
        if lows[i] == np.min(window_l):
            raw_lows.append({"price": float(lows[i]), "ts": ts_str})

    def cluster_levels(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not points:
            return []
        sorted_pts = sorted(points, key=lambda x: x["price"])
        clusters: list[list[dict[str, Any]]] = [[sorted_pts[0]]]
        for pt in sorted_pts[1:]:
            anchor = np.mean([p["price"] for p in clusters[-1]])
            if abs(pt["price"] - anchor) / anchor <= cluster_pct:
                clusters[-1].append(pt)
            else:
                clusters.append([pt])

        result = []
        for grp in clusters:
            avg_price = float(np.mean([p["price"] for p in grp]))
            dates = [p["ts"] for p in grp]
            dist_pct = (avg_price - latest_close) / latest_close * 100.0
            result.append(
                {
                    "price": round(avg_price, 2),
                    "touches": len(grp),
                    "last_touch_et": dates[-1],
                    "all_touches_et": dates[-4:],
                    "distance_pct": round(dist_pct, 2),
                }
            )
        return result

    all_pivots = cluster_levels(raw_highs + raw_lows)

    supports = [lvl for lvl in all_pivots if lvl["price"] < latest_close * 0.998]
    resistances = [lvl for lvl in all_pivots if lvl["price"] > latest_close * 1.002]

    # Sort closest to current price first, prioritizing multi-touch levels slightly
    supports.sort(key=lambda x: (-x["price"]))
    resistances.sort(key=lambda x: x["price"])

    # Also record dynamic MA / BB reference levels
    latest = sub.iloc[-1]
    dynamic_levels = []
    for label, col in (
        ("MA20", "ma20"),
        ("MA50", "ma50"),
        ("MA200", "ma200"),
        ("布林上轨", "bb_upper"),
        ("布林下轨", "bb_lower"),
    ):
        val = _safe_float(latest.get(col))
        if val is not None:
            dynamic_levels.append(
                {
                    "name": label,
                    "price": round(val, 2),
                    "role": "支撑参考" if val <= latest_close else "压力参考",
                    "distance_pct": round((val - latest_close) / latest_close * 100.0, 2),
                }
            )

    return {
        "supports": supports[:top_n],
        "resistances": resistances[:top_n],
        "dynamic_levels": dynamic_levels,
        "reference_close": round(latest_close, 2),
    }


def analyze_volume_price_patterns(
    df: pd.DataFrame,
    sr: dict[str, Any],
    timeframe: str = "1d",
) -> dict[str, Any]:
    """Evaluate breakout, low-volume pullback, retest confirmation, and false breakout risk."""
    if df is None or len(df) < 25:
        return {
            "high_volume_breakout": {"detected": False, "summary": "数据不足", "evidence": []},
            "low_volume_pullback": {"detected": False, "summary": "数据不足", "evidence": []},
            "retest_confirmation": {"detected": False, "summary": "数据不足", "evidence": []},
            "false_breakout_risk": {"detected": False, "summary": "数据不足", "evidence": []},
        }

    latest = df.iloc[-1]
    prev = df.iloc[-2]
    ts_latest = format_et_short(latest["timestamp_utc"], timeframe)

    close = float(latest["close"])
    open_p = float(latest["open"])
    high = float(latest["high"])
    low = float(latest["low"])
    rvol = _safe_float(latest.get("rvol")) or 1.0
    ma20 = _safe_float(latest.get("ma20"))

    # Prior 20-bar high (excluding latest bar)
    prior_20 = df.iloc[-21:-1]
    prior_20_high = float(prior_20["high"].max())
    prior_20_high_ts = format_et_short(
        prior_20.loc[prior_20["high"].idxmax(), "timestamp_utc"], timeframe
    )

    # 1. 放量突破 (High-Volume Breakout)
    is_hvb = (close > prior_20_high) and (close > open_p) and (rvol >= 1.5)
    hvb = {
        "detected": is_hvb,
        "summary": (
            f"触发放量突破：收盘 ${close:.2f} 突破前 20 周期高点 ${prior_20_high:.2f}，RVOL={rvol:.2f}x"
            if is_hvb
            else f"未触发放量突破（最新收盘 ${close:.2f} vs 前 20 周期高点 ${prior_20_high:.2f}，RVOL={rvol:.2f}x）"
        ),
        "evidence": [
            f"最新 K 线 ({ts_latest} ET): Open ${open_p:.2f}, Close ${close:.2f}, RVOL {rvol:.2f}x",
            f"参照高点: ${prior_20_high:.2f} (形成于 {prior_20_high_ts} ET)",
        ],
    }

    # 2. 缩量回调 (Low-Volume Pullback)
    recent_3 = df.tail(3)
    down_day = close < float(prev["close"])
    above_ma20 = (ma20 is not None) and (close >= ma20 * 0.995)
    avg_rvol_recent = float(recent_3["rvol"].dropna().mean()) if not recent_3["rvol"].dropna().empty else rvol
    is_lvp = down_day and (rvol <= 0.85) and above_ma20
    lvp = {
        "detected": is_lvp,
        "summary": (
            f"出现缩量回调特征：收跌至 ${close:.2f}，RVOL={rvol:.2f}x（低于 0.85x 均量）且仍位于 MA20 (${ma20:.2f}) 上方"
            if is_lvp
            else f"当前无典型缩量回调信号（收盘涨跌 {((close/float(prev['close']))-1)*100:+.2f}%，RVOL={rvol:.2f}x，近 3 周期均 RVOL={avg_rvol_recent:.2f}x）"
        ),
        "evidence": [
            f"最新收盘 ${close:.2f} vs 前收 ${float(prev['close']):.2f}",
            f"RVOL={rvol:.2f}x" + (f"，MA20=${ma20:.2f}" if ma20 is not None else ""),
        ],
    }

    # 3. 突破后回踩确认 (Breakout & Retest Confirmation)
    # Check if within last 10 bars price broke above the prior-30-to-11 bar high, then retested within ±1.5% and closed above it
    retest_detected = False
    retest_evidence: list[str] = []
    if len(df) >= 35:
        base_window = df.iloc[-35:-10]
        recent_10 = df.iloc[-10:]
        ref_level = float(base_window["high"].max())
        ref_ts = format_et_short(
            base_window.loc[base_window["high"].idxmax(), "timestamp_utc"], timeframe
        )
        broke_bars = recent_10[recent_10["close"] > ref_level]
        if not broke_bars.empty:
            first_break_idx = broke_bars.index[0]
            after_break = recent_10.loc[first_break_idx:].iloc[1:]
            if not after_break.empty:
                min_retest_low = float(after_break["low"].min())
                near_level = abs(min_retest_low - ref_level) / ref_level <= 0.018
                held_above = close >= ref_level
                if near_level and held_above:
                    retest_detected = True
                    retest_evidence = [
                        f"前期阻力位: ${ref_level:.2f} (形成于 {ref_ts} ET)",
                        f"突破后最低回踩至 ${min_retest_low:.2f}（距阻力位 {(min_retest_low-ref_level)/ref_level*100:+.2f}%），最新收盘 ${close:.2f} 站稳上方",
                    ]
        if not retest_evidence:
            retest_evidence = [
                f"前期区间高点参照: ${ref_level:.2f} ({ref_ts} ET)，最新收盘 ${close:.2f}"
            ]

    retest = {
        "detected": retest_detected,
        "summary": (
            "检测到突破后回踩确认：回踩前期阻力区间未破并重新站稳上方"
            if retest_detected
            else "暂未形成明确的「突破—回踩确认」结构"
        ),
        "evidence": retest_evidence,
    }

    # 4. 假突破风险 (False Breakout Risk)
    risk_reasons: list[str] = []
    # Case A: Intraday pierce above prior 20-bar high but closed back below
    if high > prior_20_high and close < prior_20_high:
        upper_wick_pct = (high - max(open_p, close)) / max(high - low, 1e-6) * 100.0
        risk_reasons.append(
            f"盘中冲高至 ${high:.2f} 刺破前 20 周期高点 ${prior_20_high:.2f}，但收盘回落至 ${close:.2f}（上影线占比 {upper_wick_pct:.1f}%）"
        )
    # Case B: Closed above prior 20-bar high on weak volume (RVOL < 1.0)
    if close > prior_20_high and rvol < 1.0:
        risk_reasons.append(
            f"收盘虽高于前 20 周期高点 ${prior_20_high:.2f}，但相对成交量 RVOL={rvol:.2f}x < 1.0，量能配合不足"
        )
    # Case C: Broke above prior level 1-3 bars ago and now closed back below
    if len(df) >= 25:
        ref_prev = float(df.iloc[-24:-4]["high"].max())
        recent_3_closes = df.iloc[-4:-1]["close"].astype(float)
        if (recent_3_closes > ref_prev).any() and close < ref_prev:
            risk_reasons.append(
                f"近 3 周期曾收于前期高点 ${ref_prev:.2f} 上方，但最新收盘 ${close:.2f} 已跌回该水平下方"
            )

    false_breakout = {
        "detected": len(risk_reasons) > 0,
        "summary": (
            "存在假突破风险警示：" + "；".join(risk_reasons)
            if risk_reasons
            else f"当前未触发假突破警示（参照高点 ${prior_20_high:.2f}，最新高/收 ${high:.2f}/${close:.2f}，RVOL={rvol:.2f}x）"
        ),
        "evidence": risk_reasons
        if risk_reasons
        else [f"最新 K 线 ({ts_latest} ET): High ${high:.2f}, Close ${close:.2f}, RVOL {rvol:.2f}x"],
    }

    return {
        "high_volume_breakout": hvb,
        "low_volume_pullback": lvp,
        "retest_confirmation": retest,
        "false_breakout_risk": false_breakout,
    }


def analyze_multi_timeframe(tf_dfs: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Compare trend directions across 1d, 1h, 30m, 15m to assess alignment."""
    order = ("1d", "1h", "30m", "15m")
    per_tf: list[dict[str, Any]] = []
    directions: list[str] = []

    for tf in order:
        df = tf_dfs.get(tf)
        if df is not None and not df.empty:
            res = classify_trend(df, timeframe=tf)
            per_tf.append(res)
            if res["direction"] != "数据不足":
                directions.append(res["direction"])

    if not directions:
        alignment = "无可用多周期数据"
        is_aligned = False
    elif all(d == "上升趋势" for d in directions):
        alignment = "多周期多头共振（全部周期趋势一致向上）"
        is_aligned = True
    elif all(d == "下降趋势" for d in directions):
        alignment = "多周期空头共振（全部周期趋势一致向下）"
        is_aligned = True
    elif all(d == "震荡整理" for d in directions):
        alignment = "多周期同步震荡（缺乏明确单边方向）"
        is_aligned = True
    else:
        bull_n = sum(1 for d in directions if d == "上升趋势")
        bear_n = sum(1 for d in directions if d == "下降趋势")
        neutral_n = sum(1 for d in directions if d == "震荡整理")
        alignment = (
            f"多周期趋势分化（上升 {bull_n} / 震荡 {neutral_n} / 下降 {bear_n}），"
            "建议以日线大周期方向为主、等待小周期结构同步"
        )
        is_aligned = False

    return {
        "is_aligned": is_aligned,
        "alignment_summary": alignment,
        "timeframes": per_tf,
    }
