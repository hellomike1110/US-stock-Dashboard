"""Repository layer for reading/writing market bars, logs, symbols, and reports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from src.db.schema import get_connection, init_db
from src.utils.time_utils import utc_now_iso


@dataclass(frozen=True)
class BarRecord:
    symbol: str
    timeframe: str
    timestamp_utc: str
    timestamp_et: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str
    data_status: str
    fetched_at_utc: str


class MarketRepository:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        init_db(db_path)

    # --- Symbols ---
    def list_symbols(self, active_only: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM symbols"
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY is_active DESC, symbol ASC"
        with get_connection(self.db_path) as conn:
            rows = conn.execute(query).fetchall()
            return [dict(r) for r in rows]

    def upsert_symbol(
        self,
        symbol: str,
        name: str = "",
        cik: str = "",
        sector: str = "",
        exchange: str = "",
        is_active: int = 1,
    ) -> None:
        sym = symbol.strip().upper()
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO symbols (symbol, name, cik, sector, exchange, is_active, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE symbols.name END,
                    cik = CASE WHEN excluded.cik != '' THEN excluded.cik ELSE symbols.cik END,
                    sector = CASE WHEN excluded.sector != '' THEN excluded.sector ELSE symbols.sector END,
                    exchange = CASE WHEN excluded.exchange != '' THEN excluded.exchange ELSE symbols.exchange END,
                    is_active = excluded.is_active
                """,
                (sym, name or sym, cik, sector, exchange, is_active, utc_now_iso()),
            )
            conn.commit()

    # --- OHLCV Bars ---
    def upsert_bars(self, bars: Iterable[BarRecord]) -> int:
        """Upsert OHLCV bars and return number of newly inserted or updated rows."""
        bar_list = list(bars)
        if not bar_list:
            return 0

        # Ensure symbols exist
        unique_symbols = {b.symbol.upper() for b in bar_list}
        for sym in unique_symbols:
            self.upsert_symbol(sym, name=sym, is_active=1)

        with get_connection(self.db_path) as conn:
            before = conn.total_changes
            conn.executemany(
                """
                INSERT INTO ohlcv_bars (
                    symbol, timeframe, timestamp_utc, timestamp_et,
                    open, high, low, close, volume,
                    source, data_status, fetched_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timeframe, timestamp_utc, source) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    volume = excluded.volume,
                    data_status = excluded.data_status,
                    fetched_at_utc = excluded.fetched_at_utc
                """,
                [
                    (
                        b.symbol.upper(),
                        b.timeframe,
                        b.timestamp_utc,
                        b.timestamp_et,
                        float(b.open),
                        float(b.high),
                        float(b.low),
                        float(b.close),
                        float(b.volume),
                        b.source,
                        b.data_status,
                        b.fetched_at_utc,
                    )
                    for b in bar_list
                ],
            )
            conn.commit()
            return conn.total_changes - before

    def get_latest_timestamp(
        self, symbol: str, timeframe: str, source: str | None = None
    ) -> str | None:
        sql = """
            SELECT MAX(timestamp_utc) AS max_ts
            FROM ohlcv_bars
            WHERE symbol = ? AND timeframe = ?
        """
        params: list[Any] = [symbol.upper(), timeframe]
        if source:
            sql += " AND source = ?"
            params.append(source)
        with get_connection(self.db_path) as conn:
            row = conn.execute(sql, params).fetchone()
            return row["max_ts"] if row and row["max_ts"] else None

    def get_available_sources(self, symbol: str, timeframe: str) -> list[str]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT source
                FROM ohlcv_bars
                WHERE symbol = ? AND timeframe = ?
                ORDER BY source ASC
                """,
                (symbol.upper(), timeframe),
            ).fetchall()
            return [r["source"] for r in rows]

    def get_bars_df(
        self,
        symbol: str,
        timeframe: str,
        source: str | None = None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        """Load OHLCV bars ordered chronologically (oldest -> newest)."""
        sym = symbol.upper()
        if source is None:
            sources = self.get_available_sources(sym, timeframe)
            if not sources:
                return pd.DataFrame()
            # Prefer alpaca_sip > alpaca_iex > yfinance
            for pref in ("alpaca_sip", "alpaca_iex", "yfinance"):
                if pref in sources:
                    source = pref
                    break
            else:
                source = sources[0]

        sql = """
            SELECT symbol, timeframe, timestamp_utc, timestamp_et,
                   open, high, low, close, volume,
                   source, data_status, fetched_at_utc
            FROM ohlcv_bars
            WHERE symbol = ? AND timeframe = ? AND source = ?
            ORDER BY timestamp_utc ASC
        """
        params: list[Any] = [sym, timeframe, source]
        with get_connection(self.db_path) as conn:
            df = pd.read_sql_query(sql, conn, params=params)

        if df.empty:
            return df

        if limit and len(df) > limit:
            df = df.tail(limit).reset_index(drop=True)

        df["dt_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
        df["dt_et"] = df["dt_utc"].dt.tz_convert("America/New_York")
        return df

    def get_bars_summary(self, symbol: str) -> list[dict[str, Any]]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT timeframe, source, data_status,
                       COUNT(*) AS bar_count,
                       MIN(timestamp_utc) AS first_ts_utc,
                       MAX(timestamp_utc) AS last_ts_utc,
                       MAX(fetched_at_utc) AS last_fetched_utc
                FROM ohlcv_bars
                WHERE symbol = ?
                GROUP BY timeframe, source
                ORDER BY
                    CASE timeframe
                        WHEN '1d' THEN 1
                        WHEN '1h' THEN 2
                        WHEN '30m' THEN 3
                        WHEN '15m' THEN 4
                        WHEN '5m' THEN 5
                        WHEN '1m' THEN 6
                        ELSE 7
                    END,
                    source ASC
                """,
                (symbol.upper(),),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Fetch Logs ---
    def log_fetch(
        self,
        symbol: str,
        data_type: str,
        timeframe: str,
        source: str,
        status: str,
        rows_added: int = 0,
        message: str = "",
    ) -> None:
        self.upsert_symbol(symbol.upper(), name=symbol.upper(), is_active=1)
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO fetch_logs (
                    symbol, data_type, timeframe, source, status,
                    rows_added, message, created_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    symbol.upper(),
                    data_type,
                    timeframe,
                    source,
                    status,
                    int(rows_added),
                    message,
                    utc_now_iso(),
                ),
            )
            conn.commit()

    def get_recent_fetch_logs(self, symbol: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        sql = "SELECT * FROM fetch_logs"
        params: list[Any] = []
        if symbol:
            sql += " WHERE symbol = ?"
            params.append(symbol.upper())
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with get_connection(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_last_sync_utc(self, symbol: str, data_type: str = "ohlcv") -> str | None:
        """Return latest successful sync UTC ISO timestamp for cooldown checks."""
        sym = symbol.upper()
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT MAX(created_at_utc) AS ts
                FROM fetch_logs
                WHERE symbol = ? AND data_type = ? AND status = 'OK'
                """,
                (sym, data_type),
            ).fetchone()
            if row and row["ts"]:
                return str(row["ts"])
            if data_type == "ohlcv":
                row2 = conn.execute(
                    "SELECT MAX(fetched_at_utc) AS ts FROM ohlcv_bars WHERE symbol = ?",
                    (sym,),
                ).fetchone()
                if row2 and row2["ts"]:
                    return str(row2["ts"])
        return None

    # --- Daily Reports ---
    def save_daily_report(
        self,
        symbol: str,
        trade_date: str,
        report_dict: dict[str, Any],
        report_markdown: str,
        source_summary: str,
    ) -> None:
        sym = symbol.upper()
        self.upsert_symbol(sym, name=sym, is_active=1)
        with get_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO daily_reports (
                    symbol, trade_date, report_json, report_markdown,
                    source_summary, generated_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, trade_date) DO UPDATE SET
                    report_json = excluded.report_json,
                    report_markdown = excluded.report_markdown,
                    source_summary = excluded.source_summary,
                    generated_at_utc = excluded.generated_at_utc
                """,
                (
                    sym,
                    trade_date,
                    json.dumps(report_dict, ensure_ascii=False),
                    report_markdown,
                    source_summary,
                    utc_now_iso(),
                ),
            )
            conn.commit()

    def get_daily_report(self, symbol: str, trade_date: str) -> dict[str, Any] | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT * FROM daily_reports
                WHERE symbol = ? AND trade_date = ?
                """,
                (symbol.upper(), trade_date),
            ).fetchone()
            if not row:
                return None
            result = dict(row)
            result["report_data"] = json.loads(result["report_json"])
            return result

    def list_daily_reports(self, symbol: str, limit: int = 30) -> list[dict[str, Any]]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, symbol, trade_date, source_summary, generated_at_utc
                FROM daily_reports
                WHERE symbol = ?
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                (symbol.upper(), limit),
            ).fetchall()
            return [dict(r) for r in rows]
