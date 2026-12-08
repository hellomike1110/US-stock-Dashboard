"""Read-only news headlines & Chinese summaries from the Alpaca news endpoint."""

from __future__ import annotations

import hashlib
import html
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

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


def _parse_any_date_to_utc_iso(raw_date: str) -> str:
    if not raw_date:
        return ""
    s = raw_date.strip()
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ""


def fetch_tavily_news(symbol: str, days: int = 7, limit: int = 12) -> list[dict]:
    """Fetch breaking financial news from Tavily News Search API."""
    cfg = get_config()
    if not cfg.tavily_api_key:
        return []

    sym = symbol.strip().upper()
    query_map = {
        "TSLA": "Tesla TSLA stock breaking news price move",
        "NVDA": "NVIDIA NVDA stock breaking news",
        "SPY": "S&P 500 SPY US stock market news",
    }
    query = query_map.get(sym, f"{sym} US stock breaking news")

    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": cfg.tavily_api_key,
                "query": query,
                "topic": "news",
                "days": max(1, min(days, 14)),
                "max_results": limit,
            },
            timeout=20,
        )
    except requests.RequestException:
        return []

    if resp.status_code != 200:
        return []

    out: list[dict] = []
    for it in resp.json().get("results", []) or []:
        title = _clean_text(it.get("title", ""))
        url = (it.get("url") or "").strip()
        pub_iso = _parse_any_date_to_utc_iso(it.get("published_date", ""))
        content = _clean_text(it.get("content", "") or "")
        # Skip generic topic landing pages without a real headline or publish date
        if not title or len(title) < 12 or not pub_iso or not url:
            continue
        domain = urlparse(url).netloc.replace("www.", "") or "tavily"
        ext_id = "tavily_" + hashlib.md5(url.encode("utf-8")).hexdigest()[:16]
        out.append(
            {
                "id": ext_id,
                "headline": title,
                "summary": content[:420],
                "source": f"{domain} (Tavily)",
                "url": url,
                "published_at": pub_iso,
                "symbols": [sym],
            }
        )
    return out


def fetch_news(symbol: str, days: int = 7, limit: int = 20) -> list[dict]:
    """Fetch combined breaking news from Tavily (broad web) + Alpaca News (wire)."""
    cfg = get_config()
    combined: list[dict] = []
    seen_urls: set[str] = set()

    # 1. Tavily breaking news (captures Reuters, CNBC, IBD, Bloomberg, etc.)
    for it in fetch_tavily_news(symbol, days=days, limit=min(12, limit)):
        if it["url"] not in seen_urls:
            seen_urls.add(it["url"])
            combined.append(it)

    # 2. Alpaca News wire (fiscal.ai / benzinga)
    if cfg.alpaca_api_key and cfg.alpaca_api_secret:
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
            if resp.status_code == 200:
                for it in resp.json().get("news", []) or []:
                    url = (it.get("url") or "").strip()
                    if url and url in seen_urls:
                        continue
                    if url:
                        seen_urls.add(url)
                    raw_headline = _clean_text(it.get("headline", ""))
                    raw_summary = _clean_text(it.get("summary", "") or "")
                    if not raw_summary:
                        raw_summary = _clean_text(it.get("content", "") or "")[:420]
                    combined.append(
                        {
                            "id": str(it.get("id")),
                            "headline": raw_headline,
                            "summary": raw_summary,
                            "source": it.get("source", ""),
                            "url": url,
                            "published_at": it.get("created_at", ""),
                            "symbols": it.get("symbols", []),
                        }
                    )
        except requests.RequestException:
            if not combined:
                raise AlpacaNewsError("新闻网络请求失败。")

    if not combined and not (cfg.alpaca_api_key or cfg.tavily_api_key):
        raise AlpacaNewsError("ALPACA_API_KEY 与 TAVILY_API_KEY 均未配置。")

    combined.sort(key=lambda x: x.get("published_at", ""), reverse=True)
    return combined[:limit]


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


def get_last_news_fetch_utc(db_path, symbol: str) -> str | None:
    """Return latest UTC ISO timestamp when news for symbol was fetched."""
    conn = sqlite3.connect(str(db_path))
    try:
        _ensure_zh_columns(conn)
        row = conn.execute(
            "SELECT MAX(fetched_at_utc) FROM market_news WHERE symbol=?",
            (symbol.upper(),),
        ).fetchone()
        return str(row[0]) if row and row[0] else None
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
