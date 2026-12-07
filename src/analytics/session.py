"""US equity trading-session calendar and volume normalization.

Why this module exists
----------------------
A full NYSE/Nasdaq session is 6.5h (09:30-16:00 ET) but there are *early-close*
days (13:00 ET, 3.5h) and full closures. Comparing a half-day's raw volume with a
6.5h rolling average produces a false "low volume" reading. Everything here is
deterministic and offline (no API calls).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    _ET = None

# Full-day closures (2026 + early 2027). Extend as needed.
MARKET_HOLIDAYS: set[str] = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18",
}

# Early closes: 13:00 ET (3.5h session)
EARLY_CLOSES: set[str] = {
    "2026-11-27",  # day after Thanksgiving
    "2026-12-24",  # Christmas Eve
    "2027-11-26",
}

NORMAL_OPEN = "09:30"
NORMAL_CLOSE = "16:00"
EARLY_CLOSE_AT = "13:00"
NORMAL_HOURS = 6.5
EARLY_HOURS = 3.5


def _to_date_str(d) -> str:
    if isinstance(d, str):
        return d[:10]
    if isinstance(d, (date, datetime)):
        return d.strftime("%Y-%m-%d")
    return str(d)[:10]


def classify_session(trade_date) -> dict:
    """Return session metadata for one US trading date (ET convention)."""
    ds = _to_date_str(trade_date)
    try:
        wd = datetime.strptime(ds, "%Y-%m-%d").weekday()
    except ValueError:
        return {"date": ds, "status": "unknown", "open": NORMAL_OPEN,
                "close": NORMAL_CLOSE, "hours": NORMAL_HOURS, "label": "未知交易日历"}

    if ds in MARKET_HOLIDAYS:
        return {"date": ds, "status": "closed", "open": None, "close": None,
                "hours": 0.0, "label": "休市（法定假日）"}
    if wd >= 5:
        return {"date": ds, "status": "closed", "open": None, "close": None,
                "hours": 0.0, "label": "休市（周末）"}
    if ds in EARLY_CLOSES:
        return {"date": ds, "status": "early_close", "open": NORMAL_OPEN,
                "close": EARLY_CLOSE_AT, "hours": EARLY_HOURS,
                "label": "半日市（13:00 ET 提前收盘）"}
    return {"date": ds, "status": "normal", "open": NORMAL_OPEN,
            "close": NORMAL_CLOSE, "hours": NORMAL_HOURS, "label": "正常交易日"}


def rth_hour_range(session: dict) -> tuple[int, int]:
    """Inclusive-exclusive hour window (ET) that belongs to the regular session.

    Hour-stamped bars (09:00, 10:00 ...) are treated as covering [hh:00, hh+1:00),
    so the 09:00 bar contains the 09:30 open.
    """
    if session["status"] == "closed":
        return (0, 0)
    return (9, 13 if session["status"] == "early_close" else 16)


def filter_rth(df_intraday, session: dict, ts_col: str = "timestamp_et"):
    """Keep only bars inside the regular session for the given date."""
    if df_intraday is None or df_intraday.empty:
        return df_intraday
    lo, hi = rth_hour_range(session)
    if lo == hi:
        return df_intraday.iloc[0:0]
    hours = df_intraday[ts_col].astype(str).str.slice(11, 13).astype(int)
    return df_intraday[(hours >= lo) & (hours < hi)]


def session_volume(df_intraday, session: dict, ts_col: str = "timestamp_et") -> float | None:
    """Sum regular-session volume from intraday bars (None when unavailable)."""
    if df_intraday is None or df_intraday.empty or "volume" not in df_intraday:
        return None
    sub = filter_rth(df_intraday, session, ts_col)
    if sub is None or sub.empty:
        return None
    try:
        return float(sub["volume"].sum())
    except Exception:
        return None


def pace_rvol(raw_rvol: float | None, session: dict, base_hours: float = NORMAL_HOURS) -> float | None:
    """Volume pace per trading hour vs the (full-day) rolling average pace.

    pace = (volume / session_hours) / (avg_daily_volume / base_hours)
    """
    if raw_rvol is None or session["hours"] <= 0:
        return None
    return float(raw_rvol) * (base_hours / session["hours"])


def volume_state_from_pace(pace: float | None) -> str:
    if pace is None:
        return "量能数据不足"
    if pace >= 1.5:
        return "显著放量"
    if pace >= 1.15:
        return "温和放量"
    if pace <= 0.75:
        return "明显缩量"
    return "常态量能"


def upcoming_sessions(start_date, n: int = 10) -> list[str]:
    ds = datetime.strptime(_to_date_str(start_date), "%Y-%m-%d")
    out, step = [], 0
    while len(out) < n and step < 60:
        d = (ds + timedelta(days=step)).strftime("%Y-%m-%d")
        if classify_session(d)["status"] != "closed":
            out.append(d)
        step += 1
    return out
