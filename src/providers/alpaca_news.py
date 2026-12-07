"""Read-only news headlines & Chinese summaries from the Alpaca news endpoint."""

from __future__ import annotations

import html
import re
import sqlite3
from datetime import datetime, timedelta, timezone

import requests

from src.config import ALPACA_MARKET_DATA_BASE_URL, get_config

NEWS_PATH = "/v1beta1/news"
MAX_SUMMARY_ZH_LEN = 150


class AlpacaNewsError(RuntimeError):
    pass


def _clean_text(raw: str) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _truncate_zh(text: str, max_len: int = MAX_SUMMARY_ZH_LEN) -> str:
    txt = (text or "").strip()
    if len(txt) <= max_len:
        return txt
    cut = txt[: max_len - 1]
    # Try to end cleanly at Chinese punctuation if close to boundary
    for sep in ("。", "！", "？", "；", "，"):
        pos = cut.rfind(sep)
        if pos >= int(max_len * 0.65):
            return cut[: pos + 1]
    return cut + "…"


def translate_en_to_zh(text: str, timeout: int = 8) -> str:
    """Translate English news headline/summary to Simplified Chinese (MyMemory primary, GTX fallback)."""
    cleaned = _clean_text(text)
    if not cleaned:
        return ""
    # Skip if already predominantly Chinese
    zh_chars = sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff")
    if zh_chars >= max(4, len(cleaned) * 0.35):
        return cleaned

    # Primary: MyMemory free translation API (reliable, <=500 chars per query)
    try:
        resp = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": cleaned[:460], "langpair": "en|zh-CN"},
            timeout=timeout,
        )
        if resp.status_code == 200:
            payload = resp.json()
            translated = (payload.get("responseData") or {}).get("translatedText", "").strip()
            if translated and "MYMEMORY WARNING" not in translated.upper():
                return html.unescape(translated)
    except requests.RequestException:
        pass

    # Fallback: Google GTX
    try:
        resp = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "en",
                "tl": "zh-CN",
                "dt": "t",
                "q": cleaned[:600],
            },
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated = "".join(
                    seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                ).strip()
                if translated:
                    return translated
    except requests.RequestException:
        pass
    return ""


def _ensure_zh_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(market_news)").fetchall()}
    if "headline_zh" not in cols:
        conn.execute("ALTER TABLE market_news ADD COLUMN headline_zh TEXT DEFAULT ''")
    if "summary_zh" not in cols:
        conn.execute("ALTER TABLE market_news ADD COLUMN summary_zh TEXT DEFAULT ''")


def fetch_news(symbol: str, days: int = 7, limit: int = 20) -> list[dict]:
    cfg = get_config()
    if not cfg.alpaca_api_key or not cfg.alpaca_api_secret:
        raise AlpacaNewsError("ALPACA_API_KEY / ALPACA_API_SECRET 未配置。")

    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {
        "symbols": symbol,
        "start": start,
        "limit": limit,
        "sort": "desc",
        "exclude_contentless": "true",
        "include_content": "true",
    }
    try:
        resp = requests.get(
            f"{ALPACA_MARKET_DATA_BASE_URL}{NEWS_PATH}",
            params=params,
            headers={
                "APCA-API-KEY-ID": cfg.alpaca_api_key,
                "APCA-API-SECRET-KEY": cfg.alpaca_api_secret,
            },
            timeout=20,
        )
    except requests.RequestException as exc:
        raise AlpacaNewsError(f"新闻网络请求失败: {exc}") from exc

    if resp.status_code != 200:
        raise AlpacaNewsError(f"新闻接口返回 {resp.status_code}: {resp.text[:200]}")

    items = resp.json().get("news", []) or []
    out = []
    for it in items:
        raw_headline = _clean_text(it.get("headline", ""))
        raw_summary = _clean_text(it.get("summary", "") or "")
        if not raw_summary:
            raw_content = _clean_text(it.get("content", "") or "")
            raw_summary = raw_content[:420]
        out.append(
            {
                "id": str(it.get("id")),
                "headline": raw_headline,
                "summary": raw_summary,
                "source": it.get("source", ""),
                "url": it.get("url", ""),
                "published_at": it.get("created_at", ""),
                "symbols": it.get("symbols", []),
            }
        )
    return out


def save_news(db_path, symbol: str, items: list[dict], translate: bool = True) -> int:
    if not items:
        return 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = sqlite3.connect(str(db_path))
    try:
        _ensure_zh_columns(conn)
        cur = conn.cursor()
        n = 0
        for it in items:
            exists = cur.execute(
                "SELECT id, headline_zh, summary_zh FROM market_news WHERE symbol=? AND external_id=?",
                (symbol, it["id"]),
            ).fetchone()
            if exists:
                # Backfill translation if missing on existing row
                if translate and not exists[1]:
                    h_zh = translate_en_to_zh(it["headline"])
                    s_zh = _truncate_zh(translate_en_to_zh(it["summary"])) if it["summary"] else ""
                    cur.execute(
                        "UPDATE market_news SET headline_zh=?, summary_zh=? WHERE id=?",
                        (h_zh, s_zh, exists[0]),
                    )
                continue

            h_zh = translate_en_to_zh(it["headline"]) if translate else ""
            s_zh = _truncate_zh(translate_en_to_zh(it["summary"])) if (translate and it["summary"]) else ""
            cur.execute(
                """INSERT OR IGNORE INTO market_news
                   (symbol, external_id, headline, summary, headline_zh, summary_zh,
                    source_name, url, published_at_utc, fetched_at_utc)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    symbol,
                    it["id"],
                    it["headline"],
                    it["summary"],
                    h_zh,
                    s_zh,
                    it["source"],
                    it["url"],
                    it["published_at"],
                    now,
                ),
            )
            n += cur.rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def translate_missing_news(db_path, symbol: str, limit: int = 20) -> int:
    """Translate any cached news rows that do not yet have Chinese headline/summary."""
    conn = sqlite3.connect(str(db_path))
    try:
        _ensure_zh_columns(conn)
        cur = conn.cursor()
        rows = cur.execute(
            """SELECT id, headline, summary, headline_zh, summary_zh
               FROM market_news
               WHERE symbol=? AND (headline_zh IS NULL OR headline_zh='' OR (summary != '' AND (summary_zh IS NULL OR summary_zh='')))
               ORDER BY published_at_utc DESC LIMIT ?""",
            (symbol, limit),
        ).fetchall()
        updated = 0
        for row_id, headline, summary, h_zh, s_zh in rows:
            new_h = h_zh or translate_en_to_zh(headline)
            new_s = s_zh or (_truncate_zh(translate_en_to_zh(summary)) if summary else "")
            if new_h != h_zh or new_s != s_zh:
                cur.execute(
                    "UPDATE market_news SET headline_zh=?, summary_zh=? WHERE id=?",
                    (new_h, new_s, row_id),
                )
                updated += 1
        conn.commit()
        return updated
    finally:
        conn.close()


def cached_news(db_path, symbol: str, limit: int = 20) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    try:
        _ensure_zh_columns(conn)
        cur = conn.cursor()
        cur.execute(
            """SELECT headline, summary, headline_zh, summary_zh, source_name, url, published_at_utc
               FROM market_news WHERE symbol=? ORDER BY published_at_utc DESC LIMIT ?""",
            (symbol, limit),
        )
        return [
            {
                "headline": r[0],
                "summary": r[1],
                "headline_zh": r[2] or "",
                "summary_zh": _truncate_zh(r[3] or ""),
                "source": r[4],
                "url": r[5],
                "published_at": r[6],
            }
            for r in cur.fetchall()
        ]
    finally:
        conn.close()
