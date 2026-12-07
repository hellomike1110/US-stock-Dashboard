"""CLI helper to sync TSLA real market data into local SQLite and verify contents."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics.daily_report import generate_daily_report
from src.config import SUPPORTED_TIMEFRAMES, get_config
from src.db.repository import MarketRepository
from src.providers.sync_service import sync_symbol_timeframes


def main() -> None:
    config = get_config()
    repo = MarketRepository(config.db_path)

    print("=== 1. Syncing real TSLA market data (1d, 1h, 30m, 15m) ===")
    results = sync_symbol_timeframes(
        repo=repo,
        config=config,
        symbol="TSLA",
        timeframes=SUPPORTED_TIMEFRAMES,
    )
    for r in results:
        print(f"[{r['status']}] {r['symbol']} {r['timeframe']} ({r['source']}): {r['message']}")

    print("\n=== 2. SQLite Summary for TSLA ===")
    for row in repo.get_bars_summary("TSLA"):
        print(
            f"  {row['timeframe']:>3} | source={row['source']} | status={row['data_status']} "
            f"| bars={row['bar_count']} | {row['first_ts_utc']} -> {row['last_ts_utc']}"
        )

    df_1d = repo.get_bars_df("TSLA", "1d")
    if not df_1d.empty:
        latest = df_1d.iloc[-1]
        print(
            f"\nLatest 1D TSLA bar: {latest['timestamp_et']} | "
            f"O={latest['open']:.2f} H={latest['high']:.2f} L={latest['low']:.2f} "
            f"C={latest['close']:.2f} V={latest['volume']:,.0f}"
        )
        tf_map = {tf: repo.get_bars_df("TSLA", tf) for tf in SUPPORTED_TIMEFRAMES}
        rep = generate_daily_report("TSLA", df_1d, tf_raw_map=tf_map)
        repo.save_daily_report(
            symbol="TSLA",
            trade_date=rep["trade_date"],
            report_dict=rep["report_dict"],
            report_markdown=rep["report_markdown"],
            source_summary=rep["source_summary"],
        )
        print(f"Generated & saved Daily Report for trade_date={rep['trade_date']}")


if __name__ == "__main__":
    main()
