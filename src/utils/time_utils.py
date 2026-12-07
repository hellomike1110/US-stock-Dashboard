"""Timezone conversion utilities (UTC <-> US Eastern <-> Beijing Time)."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

TZ_UTC = timezone.utc
TZ_ET = ZoneInfo("America/New_York")
TZ_BJT = ZoneInfo("Asia/Shanghai")


def utc_now_iso() -> str:
    return datetime.now(TZ_UTC).replace(microsecond=0).isoformat()


def parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_UTC)
    return dt.astimezone(TZ_UTC)


def to_utc_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_UTC)
    return dt.astimezone(TZ_UTC).replace(microsecond=0).isoformat()


def to_et_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_UTC)
    return dt.astimezone(TZ_ET).replace(microsecond=0).isoformat()


def format_dual_tz(ts_utc_iso: str | None) -> str:
    """Format a UTC ISO timestamp as 'YYYY-MM-DD HH:MM ET (北京时间 MM-DD HH:MM)'."""
    if not ts_utc_iso:
        return "暂无数据"
    dt_utc = parse_iso_utc(ts_utc_iso)
    dt_et = dt_utc.astimezone(TZ_ET)
    dt_bjt = dt_utc.astimezone(TZ_BJT)
    tz_abbr = dt_et.tzname() or "ET"
    return f"{dt_et.strftime('%Y-%m-%d %H:%M')} {tz_abbr} (北京时间 {dt_bjt.strftime('%m-%d %H:%M')})"


def format_et_short(ts_utc_iso: str, timeframe: str = "1d") -> str:
    dt_et = parse_iso_utc(ts_utc_iso).astimezone(TZ_ET)
    if timeframe == "1d":
        return dt_et.strftime("%Y-%m-%d")
    return dt_et.strftime("%Y-%m-%d %H:%M")
