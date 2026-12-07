"""Centralized configuration and security guardrails.

SECURITY BOUNDARY:
- Read-only market data & research endpoints ONLY.
- Brokerage trading, order placement, and account-mutation endpoints are strictly prohibited.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

# Strictly allowlisted read-only market data host for Alpaca
ALPACA_MARKET_DATA_BASE_URL = "https://data.alpaca.markets"

SUPPORTED_TIMEFRAMES = ("1d", "1h", "30m", "15m", "5m", "1m")
WORKBENCH_TIMEFRAMES = ("1m", "5m", "1h", "1d")

DEFAULT_SYMBOLS = [
    {
        "symbol": "TSLA",
        "name": "Tesla, Inc.",
        "cik": "0001318605",
        "sector": "Consumer Discretionary / Automotive & Energy",
        "exchange": "NASDAQ",
        "is_active": 1,
    },
    {
        "symbol": "SPY",
        "name": "SPDR S&P 500 ETF Trust",
        "cik": "",
        "sector": "Broad Market ETF",
        "exchange": "NYSE ARCA",
        "is_active": 0,
    },
    {
        "symbol": "NVDA",
        "name": "NVIDIA Corporation",
        "cik": "0001045810",
        "sector": "Information Technology / Semiconductors",
        "exchange": "NASDAQ",
        "is_active": 0,
    },
]


def _get_setting(key: str, default: str = "") -> str:
    """Read setting from OS env / .env first, falling back to Streamlit Cloud st.secrets."""
    val = os.getenv(key)
    if val is not None and str(val).strip() != "":
        return str(val).strip()
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return default


@dataclass(frozen=True)
class AppConfig:
    project_root: Path
    db_path: Path
    market_data_provider: str
    alpaca_api_key: str
    alpaca_api_secret: str
    alpaca_data_feed: str
    tavily_api_key: str
    sec_edgar_user_agent: str
    finnhub_api_key: str
    public_read_only: bool = False
    admin_passcode: str = ""
    read_only_mode: bool = True  # Hard-coded True; trading execution disabled


def get_config() -> AppConfig:
    db_rel = _get_setting("DB_PATH", "data/market_research.db")
    db_path = Path(db_rel)
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    provider = _get_setting("MARKET_DATA_PROVIDER", "alpaca").lower()
    if provider not in ("alpaca", "yfinance"):
        provider = "alpaca"

    feed = _get_setting("ALPACA_DATA_FEED", "sip").lower()
    if feed not in ("iex", "sip"):
        feed = "sip"

    pub_ro = _get_setting("PUBLIC_READ_ONLY", "false").lower() in ("1", "true", "yes", "on")

    return AppConfig(
        project_root=PROJECT_ROOT,
        db_path=db_path,
        market_data_provider=provider,
        alpaca_api_key=_get_setting("ALPACA_API_KEY", ""),
        alpaca_api_secret=_get_setting("ALPACA_API_SECRET", ""),
        alpaca_data_feed=feed,
        tavily_api_key=_get_setting("TAVILY_API_KEY", ""),
        sec_edgar_user_agent=_get_setting(
            "SEC_EDGAR_USER_AGENT",
            "PersonalUSStockResearch/1.0 (local-user@localhost)",
        ),
        finnhub_api_key=_get_setting("FINNHUB_API_KEY", ""),
        public_read_only=pub_ro,
        admin_passcode=_get_setting("ADMIN_PASSCODE", ""),
        read_only_mode=True,
    )
