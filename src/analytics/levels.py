"""Structured support/resistance built from observable price structure.

Sources of level (each level carries its `kind` so the reader knows *why*):
  today      - 当日最高/最低
  swing      - 近 N 日波段高/低（局部极值）
  round      - 整数关口（10 的倍数）
  gap        - 未回补跳空缺口
  ma         - 关键均线
"""

from __future__ import annotations

import pandas as pd


def _pct(price: float, ref: float) -> float:
    return (price - ref) / ref * 100.0 if ref else 0.0


def detect_gaps(df: pd.DataFrame, lookback: int = 60, tol_pct: float = 0.15) -> list[dict]:
    """Unfilled gaps over the lookback window.

    A gap-up is unfilled while the low never trades back to the prior close;
    a gap-down is unfilled while the high never trades back to it.
    """
    if df is None or len(df) < 3:
        return []
    d = df.tail(lookback + 1).reset_index(drop=True)
    out = []
    for i in range(1, len(d)):
        prev_close = float(d.loc[i - 1, "close"])
        o = float(d.loc[i, "open"])
        if prev_close <= 0:
            continue
        gap_pct = (o - prev_close) / prev_close * 100.0
        if abs(gap_pct) < tol_pct:
            continue
        after = d.loc[i:]
        if gap_pct > 0:
            if float(after["low"].min()) > prev_close:
                out.append({"price": round(prev_close, 2), "kind": "gap", "direction": "up",
                            "gap_pct": round(gap_pct, 2),
                            "note": f"{str(d.loc[i,'trade_date'])} 向上跳空 {gap_pct:+.2f}%，缺口未回补"})
        else:
            if float(after["high"].max()) < prev_close:
                out.append({"price": round(prev_close, 2), "kind": "gap", "direction": "down",
                            "gap_pct": round(gap_pct, 2),
                            "note": f"{str(d.loc[i,'trade_date'])} 向下跳空 {gap_pct:+.2f}%，缺口未回补"})
    return out[-4:]


def build_levels(df: pd.DataFrame, close: float, max_each: int = 4) -> dict:
    """Return {'resistances': [...], 'supports': [...]} sorted by distance."""
    recent = df.tail(20).reset_index(drop=True)
    today = df.iloc[-1]
    raw: list[dict] = []

    raw.append({"price": float(today["high"]), "kind": "today", "note": "当日最高"})
    raw.append({"price": float(today["low"]), "kind": "today", "note": "当日最低"})

    for i in range(1, len(recent) - 1):
        h, l = float(recent.loc[i, "high"]), float(recent.loc[i, "low"])
        if h >= float(recent["high"].max()) * 0.985:
            raw.append({"price": h, "kind": "swing", "note": f"{str(recent.loc[i,'trade_date'])} 波段高点"})
        if l <= float(recent["low"].min()) * 1.015:
            raw.append({"price": l, "kind": "swing", "note": f"{str(recent.loc[i,'trade_date'])} 波段低点"})

    base = 10.0 if close >= 100 else (5.0 if close >= 20 else 1.0)
    for k in (-2, -1, 1, 2):
        raw.append({"price": round(close / base) * base + k * base, "kind": "round",
                    "note": f"整数关口 {round(close / base) * base + k * base:.0f}"})

    for g in detect_gaps(df):
        raw.append({"price": g["price"], "kind": "gap", "note": g["note"]})

    for n, col in ((20, "ma20"), (50, "ma50")):
        if col in df.columns and not pd.isna(today.get(col)):
            raw.append({"price": float(today[col]), "kind": "ma", "note": f"MA{n}"})

    # de-duplicate near-identical prices, keep the most informative kind
    priority = {"gap": 0, "today": 1, "swing": 2, "ma": 3, "round": 4}
    dedup: list[dict] = []
    for item in sorted(raw, key=lambda x: priority.get(x["kind"], 9)):
        if item["price"] <= 0:
            continue
        if any(abs(item["price"] - d["price"]) / close < 0.002 for d in dedup):
            continue
        dedup.append(item)

    res = [x for x in dedup if x["price"] > close * 1.001]
    sup = [x for x in dedup if x["price"] < close * 0.999]
    res.sort(key=lambda x: x["price"])
    sup.sort(key=lambda x: -x["price"])

    for lst in (res, sup):
        for x in lst:
            x["distance_pct"] = round(_pct(x["price"], close), 2)
    return {"resistances": res[:max_each], "supports": sup[:max_each]}
