"""SQLite database schema initialization (WAL mode, multi-phase extensible)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from src.config import DEFAULT_SYMBOLS
from src.utils.time_utils import utc_now_iso

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS symbols (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    cik TEXT DEFAULT '',
    sector TEXT DEFAULT '',
    exchange TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ohlcv_bars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL CHECK(timeframe IN ('1d', '1h', '30m', '15m', '5m', '1m')),
    timestamp_utc TEXT NOT NULL,
    timestamp_et TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    source TEXT NOT NULL,
    data_status TEXT NOT NULL,
    fetched_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
    UNIQUE(symbol, timeframe, timestamp_utc, source)
);

CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup
    ON ohlcv_bars(symbol, timeframe, source, timestamp_utc);

CREATE TABLE IF NOT EXISTS fetch_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    data_type TEXT NOT NULL,
    timeframe TEXT DEFAULT '',
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    rows_added INTEGER NOT NULL DEFAULT 0,
    message TEXT DEFAULT '',
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS daily_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    report_json TEXT NOT NULL,
    report_markdown TEXT NOT NULL,
    source_summary TEXT NOT NULL,
    generated_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
    UNIQUE(symbol, trade_date)
);

-- Phase 2 tables (pre-provisioned for smooth evolution)
CREATE TABLE IF NOT EXISTS financial_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    period_type TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL,
    fiscal_quarter TEXT NOT NULL,
    period_end TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL,
    unit TEXT DEFAULT '',
    form_type TEXT DEFAULT '',
    accession_no TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
    UNIQUE(symbol, period_type, fiscal_year, fiscal_quarter, metric_name, accession_no)
);

CREATE TABLE IF NOT EXISTS operational_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL,
    fiscal_quarter TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL,
    unit TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    updated_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
    UNIQUE(symbol, fiscal_year, fiscal_quarter, metric_name)
);

CREATE TABLE IF NOT EXISTS market_news (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    external_id TEXT NOT NULL,
    headline TEXT NOT NULL,
    summary TEXT DEFAULT '',
    source_name TEXT DEFAULT '',
    url TEXT DEFAULT '',
    published_at_utc TEXT NOT NULL,
    fetched_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
    UNIQUE(symbol, external_id)
);

-- Phase 3 tables (pre-provisioned, manual local journal only — never broker-connected)
CREATE TABLE IF NOT EXISTS trade_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    portfolio_type TEXT NOT NULL CHECK(portfolio_type IN ('LONG_TERM', 'SWING_SHORT')),
    trade_datetime_et TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('BUY', 'SELL')),
    price REAL NOT NULL,
    quantity REAL NOT NULL,
    commission REAL NOT NULL DEFAULT 0.0,
    rationale TEXT DEFAULT '',
    target_plan TEXT DEFAULT '',
    risk_control TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'CLOSED', 'PARTIAL')),
    realized_pnl REAL,
    review_notes TEXT DEFAULT '',
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE
);
"""


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _migrate_ohlcv_timeframes_if_needed(conn: sqlite3.Connection) -> None:
    """Safely widen ohlcv_bars timeframe CHECK constraint to include 5m and 1m."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='ohlcv_bars'"
    ).fetchone()
    if not row or not row["sql"]:
        return
    if "'1m'" in row["sql"] and "'5m'" in row["sql"]:
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executescript(
        """
        BEGIN TRANSACTION;
        CREATE TABLE ohlcv_bars_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL CHECK(timeframe IN ('1d', '1h', '30m', '15m', '5m', '1m')),
            timestamp_utc TEXT NOT NULL,
            timestamp_et TEXT NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            source TEXT NOT NULL,
            data_status TEXT NOT NULL,
            fetched_at_utc TEXT NOT NULL,
            FOREIGN KEY(symbol) REFERENCES symbols(symbol) ON DELETE CASCADE,
            UNIQUE(symbol, timeframe, timestamp_utc, source)
        );
        INSERT INTO ohlcv_bars_new (
            id, symbol, timeframe, timestamp_utc, timestamp_et,
            open, high, low, close, volume,
            source, data_status, fetched_at_utc
        )
        SELECT
            id, symbol, timeframe, timestamp_utc, timestamp_et,
            open, high, low, close, volume,
            source, data_status, fetched_at_utc
        FROM ohlcv_bars;
        DROP TABLE ohlcv_bars;
        ALTER TABLE ohlcv_bars_new RENAME TO ohlcv_bars;
        CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup
            ON ohlcv_bars(symbol, timeframe, source, timestamp_utc);
        COMMIT;
        """
    )
    conn.execute("PRAGMA foreign_keys = ON;")


def init_db(db_path: Path) -> None:
    """Create tables if they do not exist, run safe migrations, and seed default symbols."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_ohlcv_timeframes_if_needed(conn)
        now = utc_now_iso()
        for item in DEFAULT_SYMBOLS:
            conn.execute(
                """
                INSERT OR IGNORE INTO symbols (symbol, name, cik, sector, exchange, is_active, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["symbol"],
                    item["name"],
                    item["cik"],
                    item["sector"],
                    item["exchange"],
                    item["is_active"],
                    now,
                ),
            )
        conn.commit()
