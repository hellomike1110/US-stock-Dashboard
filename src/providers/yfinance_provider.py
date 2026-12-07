"""Yahoo Finance (yfinance) fallback/supplementary market data adapter."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

from src.db.repository import BarRecord
from src.providers.base import MarketDataError, MarketDataProvider
from src.utils.time_utils import to_et_iso, to_utc_iso, utc_now_iso

YF_INTERVAL_MAP = {
    "1d": "1d",
    "1h": "60m",
    "30m": "30m",
    "15m": "15m",
    "5m": "5m",
    "1m": "1m",
}

YF_DEFAULT_PERIOD = {
    "1d": "2y",
    "1h": "90d",
    "30m": "60d",
    "15m": "60d",
    "5m": "30d",
    "1m": "7d",
}


class YFinanceProvider(MarketDataProvider):
    name = "yfinance"

    def fetch_bars(
        self,
        symbol: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime | None = None,
    ) -> list[BarRecord]:
        if timeframe not in YF_INTERVAL_MAP:
            raise MarketDataError(f"不支持的周期: {timeframe}")

        sym = symbol.strip().upper()
        ticker = yf.Ticker(sym)
        try:
            if timeframe == "1d":
                df = ticker.history(
                    start=start_utc.strftime("%Y-%m-%d"),
                    interval="1d",
                    auto_adjust=False,
                )
            else:
                df = ticker.history(
                    period=YF_DEFAULT_PERIOD[timeframe],
                    interval=YF_INTERVAL_MAP[timeframe],
                    auto_adjust=False,
                    prepost=True,
                )
        except Exception as exc:
            raise MarketDataError(f"yfinance 获取 {sym} ({timeframe}) 失败: {exc}") from exc

        if df is None or df.empty:
            return []

        fetched_at = utc_now_iso()
        records: list[BarRecord] = []
        for idx, row in df.iterrows():
            ts = pd.Timestamp(idx)
            if ts.tzinfo is None:
                ts = ts.tz_localize("America/New_York")
            dt_utc = ts.tz_convert(timezone.utc).to_pydatetime()
            if dt_utc < start_utc.astimezone(timezone.utc):
                continue
            if end_utc and dt_utc > end_utc.astimezone(timezone.utc):
                continue
            if pd.isna(row["Close"]) or pd.isna(row["Open"]):
                continue
            records.append(
                BarRecord(
                    symbol=sym,
                    timeframe=timeframe,
                    timestamp_utc=to_utc_iso(dt_utc),
                    timestamp_et=to_et_iso(dt_utc),
                    open=float(row["Open"]),
                    high=float(row["High"]),
                    low=float(row["Low"]),
                    close=float(row["Close"]),
                    volume=float(row["Volume"]) if not pd.isna(row["Volume"]) else 0.0,
                    source=self.name,
                    data_status="delayed_unofficial_yfinance",
                    fetched_at_utc=fetched_at,
                )
            )
        return records
