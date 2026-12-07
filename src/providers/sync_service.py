"""Incremental market data sync orchestrator."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from src.config import AppConfig, SUPPORTED_TIMEFRAMES
from src.db.repository import MarketRepository
from src.providers.alpaca_market_data import AlpacaMarketDataProvider
from src.providers.base import MarketDataError, MarketDataProvider
from src.providers.yfinance_provider import YFinanceProvider
from src.utils.time_utils import parse_iso_utc

# Initial lookback windows when local SQLite has no data yet
INITIAL_LOOKBACK_DAYS = {
    "1d": 730,   # ~2 years (~500 trading days, sufficient for MA200 + history)
    "1h": 120,   # ~4 months of hourly bars (supports 3M view)
    "30m": 45,   # ~1.5 months of 30m bars
    "15m": 30,   # ~1 month of 15m bars
    "5m": 35,    # ~1 month of 5m bars (including pre/post market)
    "1m": 8,     # ~5-6 trading days of 1m bars (including pre/post market)
}

# Small overlap window on incremental refresh to catch adjusted/forming bars cleanly
OVERLAP_DELTA = {
    "1d": timedelta(days=3),
    "1h": timedelta(hours=6),
    "30m": timedelta(hours=4),
    "15m": timedelta(hours=2),
    "5m": timedelta(hours=2),
    "1m": timedelta(hours=1),
}


def build_provider(config: AppConfig, provider_override: str | None = None) -> MarketDataProvider:
    choice = (provider_override or config.market_data_provider).lower()
    if choice == "alpaca":
        if config.alpaca_api_key and config.alpaca_api_secret:
            return AlpacaMarketDataProvider(
                api_key=config.alpaca_api_key,
                api_secret=config.alpaca_api_secret,
                feed=config.alpaca_data_feed,
            )
        # Graceful fallback if keys are missing
        return YFinanceProvider()
    return YFinanceProvider()


def sync_symbol_timeframes(
    repo: MarketRepository,
    config: AppConfig,
    symbol: str,
    timeframes: tuple[str, ...] = SUPPORTED_TIMEFRAMES,
    provider_override: str | None = None,
    force_full: bool = False,
) -> list[dict[str, Any]]:
    """Incrementally sync OHLCV bars for all requested timeframes into SQLite."""
    sym = symbol.strip().upper()
    provider = build_provider(config, provider_override=provider_override)
    now_utc = datetime.now(timezone.utc)
    results: list[dict[str, Any]] = []

    for tf in timeframes:
        latest_ts = None if force_full else repo.get_latest_timestamp(sym, tf, source=provider.name)
        if latest_ts:
            start_utc = parse_iso_utc(latest_ts) - OVERLAP_DELTA[tf]
        else:
            start_utc = now_utc - timedelta(days=INITIAL_LOOKBACK_DAYS[tf])

        try:
            bars = provider.fetch_bars(
                symbol=sym, timeframe=tf, start_utc=start_utc, end_utc=now_utc
            )
            written = repo.upsert_bars(bars)
            actual_source = bars[0].source if bars else provider.name
            actual_status = bars[-1].data_status if bars else "no_new_bars"
            msg = f"同步完成，拉取 {len(bars)} 条，写入/更新 {written} 条（{actual_status}）"
            repo.log_fetch(
                symbol=sym,
                data_type="ohlcv",
                timeframe=tf,
                source=actual_source,
                status="OK",
                rows_added=written,
                message=msg,
            )
            results.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "source": actual_source,
                    "status": "OK",
                    "fetched": len(bars),
                    "written": written,
                    "message": msg,
                }
            )
        except MarketDataError as exc:
            repo.log_fetch(
                symbol=sym,
                data_type="ohlcv",
                timeframe=tf,
                source=provider.name,
                status="ERROR",
                rows_added=0,
                message=str(exc),
            )
            results.append(
                {
                    "symbol": sym,
                    "timeframe": tf,
                    "source": provider.name,
                    "status": "ERROR",
                    "fetched": 0,
                    "written": 0,
                    "message": str(exc),
                }
            )

    return results
