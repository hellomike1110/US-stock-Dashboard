"""Alpaca Market Data API v2 adapter (STRICTLY READ-ONLY).

SECURITY GUARANTEE:
- Only communicates with https://data.alpaca.markets/v2/stocks/...
- Never accesses trading, orders, positions, or account endpoints.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from src.config import ALPACA_MARKET_DATA_BASE_URL
from src.db.repository import BarRecord
from src.providers.base import MarketDataError, MarketDataProvider
from src.utils.time_utils import parse_iso_utc, to_et_iso, to_utc_iso, utc_now_iso

TIMEFRAME_MAP = {
    "1d": "1Day",
    "1h": "1Hour",
    "30m": "30Min",
    "15m": "15Min",
    "5m": "5Min",
    "1m": "1Min",
}


class AlpacaMarketDataProvider(MarketDataProvider):
    def __init__(self, api_key: str, api_secret: str, feed: str = "sip", timeout: int = 20):
        if not api_key or not api_secret:
            raise MarketDataError("ALPACA_API_KEY 或 ALPACA_API_SECRET 未配置。")
        self.api_key = api_key
        self.api_secret = api_secret
        self.feed = feed if feed in ("sip", "iex") else "sip"
        self.timeout = timeout
        self.name = f"alpaca_{self.feed}"

    def _headers(self) -> dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.api_key,
            "APCA-API-SECRET-KEY": self.api_secret,
            "Accept": "application/json",
        }

    def fetch_bars(
        self,
        symbol: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime | None = None,
    ) -> list[BarRecord]:
        if timeframe not in TIMEFRAME_MAP:
            raise MarketDataError(f"不支持的周期: {timeframe}")

        sym = symbol.strip().upper()
        url = f"{ALPACA_MARKET_DATA_BASE_URL}/v2/stocks/{sym}/bars"
        # Hard security assertion: only read-only market data host allowed
        if not url.startswith("https://data.alpaca.markets/v2/stocks/"):
            raise MarketDataError("安全校验失败：禁止访问非行情数据域名。")

        now_utc = datetime.now(timezone.utc)
        effective_end = end_utc or now_utc

        # On Alpaca's free plan, SIP feed requires end <= now - 15 minutes
        used_feed = self.feed
        if used_feed == "sip":
            sip_cutoff = now_utc - timedelta(minutes=16)
            if effective_end > sip_cutoff:
                effective_end = sip_cutoff

        if start_utc >= effective_end:
            return []

        records = self._request_paginated(
            url=url,
            symbol=sym,
            timeframe=timeframe,
            start_utc=start_utc,
            end_utc=effective_end,
            feed=used_feed,
        )
        return records

    def _request_paginated(
        self,
        url: str,
        symbol: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime,
        feed: str,
    ) -> list[BarRecord]:
        params: dict[str, Any] = {
            "timeframe": TIMEFRAME_MAP[timeframe],
            "start": start_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": end_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "limit": 10000,
            "adjustment": "split",
            "feed": feed,
            "sort": "asc",
        }

        all_bars: list[BarRecord] = []
        fetched_at = utc_now_iso()
        source_label = f"alpaca_{feed}"
        data_status = (
            "delayed_15m_sip" if feed == "sip" else "realtime_iex_single_exchange"
        )

        page_token: str | None = None
        for _ in range(30):  # safety cap on pagination
            if page_token:
                params["page_token"] = page_token
            else:
                params.pop("page_token", None)

            try:
                resp = requests.get(
                    url, headers=self._headers(), params=params, timeout=self.timeout
                )
            except requests.RequestException as exc:
                raise MarketDataError(f"Alpaca 网络请求异常: {exc}") from exc

            # Fallback from SIP to IEX if account tier forbids SIP
            if resp.status_code == 403 and feed == "sip":
                return self._request_paginated(
                    url=url,
                    symbol=symbol,
                    timeframe=timeframe,
                    start_utc=start_utc,
                    end_utc=end_utc,
                    feed="iex",
                )

            if resp.status_code != 200:
                raise MarketDataError(
                    f"Alpaca 行情请求失败 (HTTP {resp.status_code}): {resp.text[:250]}"
                )

            payload = resp.json()
            raw_bars = payload.get("bars") or []
            for item in raw_bars:
                dt_utc = parse_iso_utc(item["t"])
                all_bars.append(
                    BarRecord(
                        symbol=symbol,
                        timeframe=timeframe,
                        timestamp_utc=to_utc_iso(dt_utc),
                        timestamp_et=to_et_iso(dt_utc),
                        open=float(item["o"]),
                        high=float(item["h"]),
                        low=float(item["l"]),
                        close=float(item["c"]),
                        volume=float(item["v"]),
                        source=source_label,
                        data_status=data_status,
                        fetched_at_utc=fetched_at,
                    )
                )

            page_token = payload.get("next_page_token")
            if not page_token:
                break

        return all_bars
