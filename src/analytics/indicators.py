"""Deterministic technical indicator calculations with documented formulas."""

from __future__ import annotations

import numpy as np
import pandas as pd

FORMULA_SPEC = {
    "MA": "简单移动平均线 SMA(Close, N)，周期 N ∈ {5, 10, 20, 50, 200}",
    "MACD": "EMA(Close, 12) - EMA(Close, 26) 为 DIF；EMA(DIF, 9) 为 DEA；柱状图 Hist = DIF - DEA",
    "RSI": "14 周期 Wilder 平滑 RSI（alpha = 1/14），区间 0~100（>70 超买，<30 超卖）",
    "Bollinger Bands": "中轨 = SMA(Close, 20)，上轨 = 中轨 + 2×Std(20, ddof=0)，下轨 = 中轨 - 2×Std(20, ddof=0)",
    "Volume MA20 & RVOL": "20 周期均量 = SMA(Volume, 20)；相对成交量 RVOL = 当期成交量 / 20 周期均量",
}


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of OHLCV DataFrame enriched with standard technical indicators.

    Expects columns: open, high, low, close, volume (ordered oldest -> newest).
    """
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()
    close = out["close"].astype(float)
    volume = out["volume"].astype(float)

    # Moving Averages
    for n in (5, 10, 20, 50, 200):
        out[f"ma{n}"] = close.rolling(window=n, min_periods=n).mean()

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    out["macd_dif"] = ema12 - ema26
    out["macd_dea"] = out["macd_dif"].ewm(span=9, adjust=False).mean()
    out["macd_hist"] = out["macd_dif"] - out["macd_dea"]

    # RSI (14) — Wilder smoothing
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out["rsi14"] = 100.0 - (100.0 / (1.0 + rs))
    # Handle edge case where avg_loss == 0 and avg_gain > 0
    out.loc[(avg_loss == 0) & (avg_gain > 0), "rsi14"] = 100.0
    out.loc[(avg_loss == 0) & (avg_gain == 0), "rsi14"] = 50.0

    # Bollinger Bands (20, 2)
    bb_mid = close.rolling(window=20, min_periods=20).mean()
    bb_std = close.rolling(window=20, min_periods=20).std(ddof=0)
    out["bb_mid"] = bb_mid
    out["bb_upper"] = bb_mid + 2.0 * bb_std
    out["bb_lower"] = bb_mid - 2.0 * bb_std
    out["bb_width"] = (out["bb_upper"] - out["bb_lower"]) / bb_mid.replace(0.0, np.nan)
    band_span = (out["bb_upper"] - out["bb_lower"]).replace(0.0, np.nan)
    out["bb_pct_b"] = (close - out["bb_lower"]) / band_span

    # Volume MA20 & Relative Volume (RVOL)
    out["vol_ma20"] = volume.rolling(window=20, min_periods=20).mean()
    out["rvol"] = volume / out["vol_ma20"].replace(0.0, np.nan)

    # Daily/Bar Return %
    out["pct_change"] = close.pct_change() * 100.0

    return out
