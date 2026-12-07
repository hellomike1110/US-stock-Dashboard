"""Abstract base interface for read-only market data providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from src.db.repository import BarRecord


class MarketDataError(RuntimeError):
    """Raised when a market data provider fails to retrieve valid bars."""


class MarketDataProvider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch_bars(
        self,
        symbol: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime | None = None,
    ) -> list[BarRecord]:
        """Fetch OHLCV bars for symbol & timeframe in [start_utc, end_utc]."""
