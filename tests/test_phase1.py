"""Unit tests for Phase 1: DB deduplication, indicators, technical rules, and daily report."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.analytics.daily_report import generate_daily_report
from src.analytics.indicators import compute_indicators
from src.analytics.technical_rules import (
    analyze_multi_timeframe,
    analyze_volume_price_patterns,
    classify_trend,
    detect_support_resistance,
)
from src.db.repository import BarRecord, MarketRepository
from src.utils.time_utils import to_et_iso, to_utc_iso, utc_now_iso


def _make_synthetic_df(n: int = 240, start_price: float = 200.0, slope: float = 0.5) -> pd.DataFrame:
    """Deterministic price series purely for mathematical unit-testing of formulas."""
    base_dt = datetime(2025, 1, 2, 21, 0, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        dt = base_dt + timedelta(days=i)
        wave = 8.0 * np.sin(i / 6.0)
        close = start_price + slope * i + wave
        open_p = close - 1.0
        high = max(open_p, close) + 2.5
        low = min(open_p, close) - 2.5
        vol = 50_000_000.0 + (i % 5) * 2_000_000.0
        rows.append(
            {
                "symbol": "TEST",
                "timeframe": "1d",
                "timestamp_utc": to_utc_iso(dt),
                "timestamp_et": to_et_iso(dt),
                "open": open_p,
                "high": high,
                "low": low,
                "close": close,
                "volume": vol,
                "source": "unit_test",
                "data_status": "eod",
                "fetched_at_utc": utc_now_iso(),
            }
        )
    return pd.DataFrame(rows)


def test_sqlite_upsert_and_deduplication(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    repo = MarketRepository(db_file)
    dt = datetime(2026, 11, 20, 21, 0, tzinfo=timezone.utc)
    bar = BarRecord(
        symbol="TSLA",
        timeframe="1d",
        timestamp_utc=to_utc_iso(dt),
        timestamp_et=to_et_iso(dt),
        open=300.0,
        high=310.0,
        low=295.0,
        close=305.0,
        volume=80_000_000.0,
        source="alpaca_sip",
        data_status="delayed_15m_sip",
        fetched_at_utc=utc_now_iso(),
    )
    repo.upsert_bars([bar])
    repo.upsert_bars([bar])  # duplicate must not create second row

    df = repo.get_bars_df("TSLA", "1d", source="alpaca_sip")
    assert len(df) == 1
    assert df.iloc[0]["close"] == pytest.approx(305.0)
    assert df.iloc[0]["data_status"] == "delayed_15m_sip"


def test_indicator_calculations_accuracy() -> None:
    df = _make_synthetic_df(240, start_price=200.0, slope=0.4)
    res = compute_indicators(df)

    # Verify MA5, MA20, MA200 match exact rolling means
    assert res["ma5"].iloc[-1] == pytest.approx(df["close"].tail(5).mean(), rel=1e-6)
    assert res["ma20"].iloc[-1] == pytest.approx(df["close"].tail(20).mean(), rel=1e-6)
    assert res["ma200"].iloc[-1] == pytest.approx(df["close"].tail(200).mean(), rel=1e-6)

    # Verify Bollinger Bands (20, 2)
    std20 = df["close"].tail(20).std(ddof=0)
    assert res["bb_upper"].iloc[-1] == pytest.approx(res["ma20"].iloc[-1] + 2.0 * std20, rel=1e-6)
    assert res["bb_lower"].iloc[-1] == pytest.approx(res["ma20"].iloc[-1] - 2.0 * std20, rel=1e-6)

    # Verify RSI bounded in [0, 100]
    valid_rsi = res["rsi14"].dropna()
    assert not valid_rsi.empty
    assert (valid_rsi >= 0.0).all() and (valid_rsi <= 100.0).all()

    # Verify Vol MA20 & RVOL
    expected_vma20 = df["volume"].tail(20).mean()
    assert res["vol_ma20"].iloc[-1] == pytest.approx(expected_vma20, rel=1e-6)
    assert res["rvol"].iloc[-1] == pytest.approx(df["volume"].iloc[-1] / expected_vma20, rel=1e-6)


def test_technical_rules_and_daily_report() -> None:
    df = _make_synthetic_df(240, start_price=200.0, slope=0.6)
    ind = compute_indicators(df)

    trend = classify_trend(ind, timeframe="1d")
    assert trend["direction"] == "上升趋势"
    assert len(trend["evidence"]) >= 3

    sr = detect_support_resistance(ind, timeframe="1d")
    assert isinstance(sr["supports"], list)
    assert isinstance(sr["resistances"], list)

    patterns = analyze_volume_price_patterns(ind, sr, timeframe="1d")
    assert set(patterns.keys()) == {
        "high_volume_breakout",
        "low_volume_pullback",
        "retest_confirmation",
        "false_breakout_risk",
    }

    mtf = analyze_multi_timeframe({"1d": ind, "1h": ind})
    assert mtf["is_aligned"] is True

    report_bundle = generate_daily_report("TEST", df, tf_raw_map={"1d": df, "1h": df})
    md = report_bundle["report_markdown"]
    for heading in (
        "## 1. 当日价格表现",
        "## 2. 成交量与历史均值对比",
        "## 3. 技术指标变化",
        "## 4. 关键支撑和压力",
        "## 5. 多周期趋势分析",
        "## 6. 下一交易日观察重点",
        "## 7. 三种情景推演及成立条件",
    ):
        assert heading in md


def test_extended_hours_and_optional_subplots(tmp_path: Path) -> None:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
    from ui_helpers import build_technical_chart, classify_session_et

    # Verify 1m & 5m storage works in SQLite + 1D range anchors to full RTH day (ignoring overnight-only next day)
    from ui_helpers import filter_df_by_range
    repo = MarketRepository(tmp_path / "test_intraday.db")
    dt_pre = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)    # 2026-12-04 08:00 EST (盘前)
    dt_rth = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)    # 2026-12-04 10:00 EST (盘中)
    dt_post = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)   # 2026-12-04 17:00 EST (盘后)
    dt_night = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)   # 2026-12-07 01:00 EST (夜盘)
    bars = [
        BarRecord("TSLA", "5m", to_utc_iso(dt), to_et_iso(dt), 400.0, 402.0, 399.0, 401.0, 10000.0, "alpaca_sip", "delayed_15m_sip", utc_now_iso())
        for dt in (dt_pre, dt_rth, dt_post, dt_night)
    ]
    repo.upsert_bars(bars)
    df = compute_indicators(repo.get_bars_df("TSLA", "5m", source="alpaca_sip"))
    assert len(df) == 4

    sessions = classify_session_et(df["dt_et"], "5m").tolist()
    assert sessions == ["盘前", "盘中", "盘后", "夜盘"]

    # Default (include_extended=False): 1D shows ONLY 2026-12-04 regular hours
    rth_only = filter_df_by_range(df, "1D", "5m", include_extended=False)
    assert rth_only["session_label"].tolist() == ["盘中"]

    # With include_extended=True: 1D shows 盘前 -> 盘中 -> 盘后 of the SAME day 2026-12-04
    full_day = filter_df_by_range(df, "1D", "5m", include_extended=True)
    assert full_day["session_label"].tolist() == ["盘前", "盘中", "盘后"]

    # Default chart: 2 rows (K-line + Volume), no MACD/RSI
    fig_base = build_technical_chart(full_day, "TSLA", "5m", show_macd=False, show_rsi=False)
    assert fig_base.layout.height == 640
    assert fig_base.layout.xaxis.showticklabels is True
    assert fig_base.layout.xaxis2.showticklabels is False
    # Pre-market and after-hours should generate shaded vrect shapes
    assert len(fig_base.layout.shapes) >= 2

    # With both MACD and RSI enabled + show_high_low across 3 sessions on 1 day:
    fig_full = build_technical_chart(full_day, "TSLA", "5m", show_macd=True, show_rsi=True, show_high_low=True)
    assert fig_full.layout.height == 920
    hl_traces = [t for t in fig_full.data if t.name in ("最高点 (H)", "最低点 (L)")]
    assert len(hl_traces) == 2
    assert len(hl_traces[0].x) == 3  # 盘前 / 盘中 / 盘后 each gets an H marker
    assert len(hl_traces[1].x) == 3  # 盘前 / 盘中 / 盘后 each gets an L marker


def test_upcoming_events_excludes_closed_day_and_past() -> None:
    from src.analytics.events import upcoming

    evs = upcoming("2026-12-10", days=90, symbol="TSLA")
    dates = [e["date"] for e in evs]
    assert "2026-12-03" not in dates
    assert "2026-12-10" not in dates
    assert "2026-12-15" in dates
    assert evs[0]["date"] == "2026-12-15"
    assert evs[0]["importance"] == 5

