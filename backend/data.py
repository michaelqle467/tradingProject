"""Data access with disk caching.

  * Constituents  Wikipedia "List of S&P 500 companies" (includes each company's SEC CIK)
  * Prices        Alpaca Market Data API (official consolidated feed, free account).
                  Falls back to Yahoo Finance when no Alpaca keys are configured.
  * Fundamentals  SEC EDGAR XBRL filings (see edgar.py). Free, official, no key.
"""
from __future__ import annotations

import io
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

import config
import edgar

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
CACHE_HOURS = 20
WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
ALPACA_BARS = "https://data.alpaca.markets/v2/stocks/bars"


def _fresh(path: Path, hours: float = CACHE_HOURS) -> bool:
    return path.exists() and (time.time() - path.stat().st_mtime) < hours * 3600


def price_source() -> str:
    return "Alpaca" if config.alpaca_keys() else "Yahoo Finance (add Alpaca keys for reliable data)"


# ------------------------------------------------------------------ universe
def sp500_constituents(force: bool = False) -> pd.DataFrame:
    path = DATA_DIR / "sp500.csv"
    if not force and _fresh(path, 24 * 7):
        df = pd.read_csv(path)
        if "cik" in df:
            return df
    try:
        html = requests.get(WIKI_URL, headers={"User-Agent": "Mozilla/5.0 (sp500-screener)"}, timeout=30).text
        t = pd.read_html(io.StringIO(html))[0]
        df = pd.DataFrame({
            "symbol": t["Symbol"].str.replace(".", "-", regex=False),  # BRK.B -> BRK-B
            "name": t["Security"],
            "gics_sector": t["GICS Sector"],
            "gics_sub_industry": t["GICS Sub-Industry"],
            "cik": pd.to_numeric(t["CIK"], errors="coerce").astype("Int64"),
        })
        df.to_csv(path, index=False)
        return df
    except Exception:
        if path.exists():  # stale beats nothing
            return pd.read_csv(path)
        raise


# ------------------------------------------------------------------ prices
def _alpaca_download(symbols: list[str], start: datetime, keys: tuple[str, str]) -> dict[str, pd.DataFrame]:
    """Daily bars, split- and dividend-adjusted, from Alpaca's SIP feed.
    Free accounts may not query the latest 15 minutes, so `end` stays 16 min back."""
    headers = {"APCA-API-KEY-ID": keys[0], "APCA-API-SECRET-KEY": keys[1]}
    end = datetime.now(timezone.utc) - timedelta(minutes=16)
    rows: dict[str, list] = {}
    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i + 100]
        alp = {s.replace("-", "."): s for s in chunk}  # Alpaca uses BRK.B
        params = {"symbols": ",".join(alp), "timeframe": "1Day", "start": start.strftime("%Y-%m-%d"),
                  "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"), "adjustment": "all", "feed": "sip", "limit": 10000}
        while True:
            for attempt in range(5):
                r = requests.get(ALPACA_BARS, headers=headers, params=params, timeout=60)
                if r.status_code == 429:
                    time.sleep(3 * (attempt + 1))
                    continue
                break
            if r.status_code in (401, 403):
                raise RuntimeError("Alpaca rejected the API keys in config.local.json (HTTP %s)." % r.status_code)
            r.raise_for_status()
            j = r.json()
            for sym, bars in (j.get("bars") or {}).items():
                rows.setdefault(alp.get(sym, sym), []).extend(bars)
            if not j.get("next_page_token"):
                break
            params["page_token"] = j["next_page_token"]
        params.pop("page_token", None)
    splits = _alpaca_splits(symbols, start, headers)
    out = {}
    for sym, bars in rows.items():
        df = pd.DataFrame(bars)
        df.index = pd.DatetimeIndex(pd.to_datetime(df["t"]).dt.tz_convert("America/New_York")
                                    .dt.tz_localize(None).dt.normalize())
        df = df.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume"})
        df = df[["Open", "High", "Low", "Close", "Volume"]].sort_index()
        df["Split"] = 0.0
        for ex_date, ratio in splits.get(sym, []):
            if ex_date in df.index:
                df.loc[ex_date, "Split"] = ratio
        out[sym] = df
    return out


def _alpaca_splits(symbols: list[str], start: datetime, headers: dict) -> dict[str, list]:
    """Forward/reverse splits from Alpaca's corporate-actions API. Best effort: on
    any error, return none (the share count simply isn't split-adjusted)."""
    out: dict[str, list] = {}
    try:
        for i in range(0, len(symbols), 100):
            alp = {s.replace("-", "."): s for s in symbols[i:i + 100]}
            params = {"symbols": ",".join(alp), "types": "forward_split,reverse_split",
                      "start": start.strftime("%Y-%m-%d"), "limit": 1000}
            while True:
                r = requests.get("https://data.alpaca.markets/v1/corporate-actions", headers=headers,
                                 params=params, timeout=60)
                r.raise_for_status()
                j = r.json()
                ca = j.get("corporate_actions", {})
                for e in ca.get("forward_splits", []) + ca.get("reverse_splits", []):
                    sym = alp.get(e["symbol"], e["symbol"])
                    out.setdefault(sym, []).append((pd.Timestamp(e["ex_date"]), e["new_rate"] / e["old_rate"]))
                if not j.get("next_page_token"):
                    break
                params["page_token"] = j["next_page_token"]
    except Exception:
        pass
    return out


def _yahoo_download(symbols: list[str], period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    out = {}
    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i + 100]
        raw = yf.download(chunk, period=period, interval="1d", auto_adjust=True, actions=True,
                          group_by="ticker", progress=False, threads=True)
        for s in chunk:
            try:
                df = raw[s] if isinstance(raw.columns, pd.MultiIndex) else raw
                df = df.rename(columns={"Stock Splits": "Split"})
                df = df[["Open", "High", "Low", "Close", "Volume", "Split"]].dropna(subset=["Close"])
            except KeyError:
                continue
            if len(df):
                out[s] = df
    return out


def prices(symbols: list[str], period: str = "2y", force: bool = False, tag: str = "universe") -> dict[str, pd.DataFrame]:
    """Daily adjusted OHLCV. A failed or partial download never erases good data:
    symbols that fail keep their last cached prices."""
    path = DATA_DIR / f"prices_{tag}_{period}.pkl"
    cached: dict = pd.read_pickle(path) if path.exists() else {}
    if not force and _fresh(path) and set(symbols).issubset(cached):
        return {s: cached[s] for s in symbols}
    keys = config.alpaca_keys()
    years = int(period.rstrip("y")) if period.endswith("y") else 2
    todo, fresh = list(symbols), {}
    for attempt in range(3):
        try:
            got = (_alpaca_download(todo, datetime.now() - timedelta(days=365 * years + 5), keys)
                   if keys else _yahoo_download(todo, period))
        except RuntimeError:
            raise
        except Exception:
            got = {}
        fresh.update(got)
        todo = [s for s in symbols if s not in fresh]
        if not todo:
            break
        time.sleep(5 * (attempt + 1))
    cached.update(fresh)
    pd.to_pickle(cached, path)
    if not fresh:
        raise RuntimeError(f"No prices returned from {price_source()}. Previous data kept; try again in a few minutes.")
    return {s: cached[s] for s in symbols if s in cached}


# ------------------------------------------------------------------ fundamentals
def fundamentals(universe: pd.DataFrame, force: bool = False, progress=None) -> pd.DataFrame:
    """SEC-filing fundamentals per symbol. Refetched when older than 12h (filings
    arrive daily during earnings season); a failed fetch keeps the old values."""
    path = DATA_DIR / "fundamentals_sec.json"
    cache: dict = json.loads(path.read_text()) if path.exists() else {}
    pairs = [(r.symbol, int(r.cik)) for r in universe.itertuples() if pd.notna(r.cik)]
    stale = (force and not _fresh(path, 12)) or not _fresh(path)
    todo = [p for p in pairs if stale or p[0] not in cache]
    if todo:
        cache.update(edgar.fetch_all(todo, progress=progress))
        path.write_text(json.dumps(cache))
    rows = [{"symbol": s, **cache.get(s, {})} for s in universe["symbol"]]
    return pd.DataFrame(rows).set_index("symbol")
