"""The strategy: market regime -> fundamental ranking -> technical timing -> action.

Layer 1  Regime   SPY and QQQ vs their 200-day SMA decide how aggressive to be.
Layer 2  Rank     Every S&P 500 stock gets sector-relative Value, Quality, Growth
                  scores plus a universe-wide 12-1 month Momentum score (0-100).
Layer 3  Timing   SMA50/SMA200 trend, RSI(14) pullback and MACD turn decide
                  *when* a top-ranked stock is worth buying.
Layer 4  Action   BUY / STARTER / WATCHLIST, with a risk line for exits.

See PLAN.md for the reasoning behind every rule and weight.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from indicators import add_all

WEIGHTS = {"value": 0.35, "quality": 0.30, "growth": 0.15, "momentum": 0.20}
TOP_SCORE = 70          # composite score needed to be a candidate
UNDERVALUED_VALUE = 70  # value-score threshold for the "undervalued" flag
UNDERVALUED_QUALITY = 50  # ...and the quality floor that keeps out value traps
ASSET_LIGHT_SECTORS = {"Financials", "Real Estate"}  # EV/EBITDA and FCF don't fit


# ---------------------------------------------------------------- Layer 1
def regime(index_prices: dict[str, pd.DataFrame]) -> dict:
    detail = {}
    for sym, df in index_prices.items():
        d = add_all(df).iloc[-1]
        detail[sym] = {
            "close": float(d.Close), "sma50": float(d.sma50), "sma200": float(d.sma200),
            "rsi14": float(d.rsi14), "above200": bool(d.Close > d.sma200),
            "golden": bool(d.sma50 > d.sma200),
            "pct_vs_200": float(d.Close / d.sma200 - 1),
        }
    # Golden cross (50-day SMA > 200-day SMA) was the best-performing timing rule
    # on both SPY and QQQ since 1999 (see backtest.py), so it drives the regime.
    golden = sum(v["golden"] for v in detail.values())
    state = {2: "RISK-ON", 1: "CAUTION"}.get(golden, "RISK-OFF")
    guidance = {
        "RISK-ON": "SPY and QQQ both in a golden cross (50-day SMA > 200-day SMA). Deploy new money on BUY signals at full size.",
        "CAUTION": "Only one index is in a golden cross. Half-size new positions; favour the highest Quality scores.",
        "RISK-OFF": "Both indexes in a death cross (50-day < 200-day SMA). No new buys; park new cash in T-bills until SPY's 50-day SMA crosses back above its 200-day.",
    }[state]
    if state == "RISK-ON" and not all(v["above200"] for v in detail.values()):
        guidance += " Warning: price has slipped below a 200-day SMA, which is often an early sign of a death cross."
    return {"state": state, "guidance": guidance, "indexes": detail}


# ---------------------------------------------------------------- Layer 2
def _pct_rank(s: pd.Series, groups: pd.Series | None, higher_is_better: bool = True) -> pd.Series:
    s = s.astype(float).replace([np.inf, -np.inf], np.nan)
    if not higher_is_better:
        s = -s
    r = s.groupby(groups).rank(pct=True) if groups is not None else s.rank(pct=True)
    return r.fillna(0.4)  # missing data scores slightly below the median


def split_factor(df: pd.DataFrame, since: str | None) -> float:
    """Product of stock splits after `since` (e.g. 8.0 for an 8-for-1 split)."""
    if since is None or not isinstance(since, str) or "Split" not in df:
        return 1.0
    sp = df["Split"][(df.index > pd.Timestamp(since)) & (df["Split"] > 0)]
    return float(sp.prod()) if len(sp) else 1.0


def derive_metrics(f: pd.DataFrame, price: pd.Series, price_map: dict | None = None) -> pd.DataFrame:
    """Turn raw SEC filing numbers + today's price into valuation and quality ratios."""
    n = lambda c: pd.to_numeric(f.get(c), errors="coerce")
    price = price.reindex(f.index)
    # Prices are split-adjusted but SEC share counts are as of the filing, so scale
    # the share count by any split since then.
    factor = pd.Series({s: split_factor(price_map[s], f.at[s, "shares_date"])
                        for s in f.index if price_map and s in price_map and "shares_date" in f}, dtype=float)
    shares = n("shares") * factor.reindex(f.index).fillna(1.0)
    implied = n("implied_shares") * factor.reindex(f.index).fillna(1.0)
    # A share count implying < $1B market cap is a parsing miss (e.g. one share class only).
    shares = shares.where(price * shares >= 1e9, implied)
    mcap = price * shares
    ni, rev, op = n("net_income_ttm"), n("revenue_ttm"), n("op_income_ttm")
    equity = n("equity")
    pos_eq = equity.where(equity > 0)  # ROE/leverage are meaningless with negative equity
    debt, cash = n("debt").fillna(0), n("cash").fillna(0)
    ev = mcap + debt - cash
    ebitda = op + n("da_ttm").fillna(0)
    fcf = n("ocf_ttm") - n("capex_ttm").fillna(0)
    return pd.DataFrame({
        "price": price, "market_cap": mcap,
        "pe": (mcap / ni).where(ni > 0),
        "earnings_yield": ni / mcap,
        "fcf_yield": fcf / mcap,
        "ebitda_ev": (ebitda / ev).where(ev > 0),
        "book_yield": equity / mcap,
        "roe": ni / pos_eq, "roa": ni / n("assets"),
        "operating_margin": (op / rev).where(rev > 0),
        "debt_to_equity": n("debt") / pos_eq,
        "revenue_growth": n("revenue_growth"), "earnings_growth": n("net_income_growth"),
        "period_end": f.get("period_end"), "last_filed": f.get("last_filed"),
    }, index=f.index)


def score_fundamentals(m: pd.DataFrame, momentum_12_1: pd.Series, sector: pd.Series) -> pd.DataFrame:
    """Score the ratios from derive_metrics. Value/Quality/Growth are ranked within sector."""
    g = sector
    asset_light = sector.isin(ASSET_LIGHT_SECTORS)
    cash_metric = _pct_rank(m["fcf_yield"], g).where(~asset_light, _pct_rank(m["book_yield"], g))
    ev_metric = _pct_rank(m["ebitda_ev"], g).where(~asset_light, _pct_rank(m["book_yield"], g))
    value = 0.35 * _pct_rank(m["earnings_yield"], g) + 0.35 * cash_metric + 0.30 * ev_metric

    quality = (0.35 * _pct_rank(m["roe"].clip(-1, 1), g)
               + 0.25 * _pct_rank(m["operating_margin"], g)
               + 0.20 * _pct_rank(m["roa"], g)
               + 0.20 * _pct_rank(m["debt_to_equity"], g, higher_is_better=False))

    growth = (0.5 * _pct_rank(m["revenue_growth"].clip(-1, 2), g)
              + 0.5 * _pct_rank(m["earnings_growth"].clip(-1, 3), g))

    momentum = _pct_rank(momentum_12_1.reindex(m.index), None)

    out = pd.DataFrame({"value": value, "quality": quality, "growth": growth, "momentum": momentum}) * 100
    out["composite"] = sum(out[k] * w for k, w in WEIGHTS.items())
    out["undervalued"] = (out["value"] >= UNDERVALUED_VALUE) & (out["quality"] >= UNDERVALUED_QUALITY)
    out["momentum_12_1"] = momentum_12_1.reindex(m.index)
    return out


def momentum_12_1(price_map: dict[str, pd.DataFrame]) -> pd.Series:
    """Return from 12 months ago to 1 month ago (skips the last month's reversal)."""
    out = {}
    for s, df in price_map.items():
        c = df["Close"]
        if len(c) >= 253:
            out[s] = c.iloc[-22] / c.iloc[-253] - 1
    return pd.Series(out, dtype=float)


# ---------------------------------------------------------------- Layer 3
def technical_state(df: pd.DataFrame) -> dict:
    if len(df) < 210:
        return {"signal": "NO DATA"}
    d = add_all(df)
    last, prev = d.iloc[-1], d.iloc[-2]
    up = last.Close > last.sma200 and last.sma50 > last.sma200
    down = last.Close < last.sma200 and last.sma50 < last.sma200
    trend = "UP" if up else "DOWN" if down else "MIXED"
    pullback = last.rsi14 <= 45 or last.Close <= last.sma50 * 1.02
    turning = last.macd_hist > prev.macd_hist
    extended = last.rsi14 >= 70 or last.Close >= last.sma50 * 1.15

    if up and pullback and turning:
        signal = "BUY ZONE"
    elif up and pullback:
        signal = "PULLBACK"
    elif up and extended:
        signal = "EXTENDED"
    elif up:
        signal = "UPTREND"
    elif not down and last.Close > last.sma50 and last.macd > last.macd_signal:
        signal = "BASING"
    elif down:
        signal = "DOWNTREND"
    else:
        signal = "NEUTRAL"

    risk_line = float(min(last.sma200, last.Close - 3 * last.atr14)) if up else float(last.Close - 3 * last.atr14)
    return {
        "signal": signal, "trend": trend,
        "close": float(last.Close), "sma50": float(last.sma50), "sma200": float(last.sma200),
        "ema21": float(last.ema21), "rsi14": float(last.rsi14),
        "macd": float(last.macd), "macd_signal": float(last.macd_signal), "macd_hist": float(last.macd_hist),
        "atr14": float(last.atr14), "risk_line": risk_line,
        "pct_vs_200": float(last.Close / last.sma200 - 1),
    }


# ---------------------------------------------------------------- Layer 4
def action(composite: float, undervalued: bool, signal: str, regime_state: str) -> str:
    candidate = composite >= TOP_SCORE or undervalued
    if not candidate:
        return ""
    if regime_state == "RISK-OFF":
        return "WATCHLIST"
    if signal == "BUY ZONE":
        return "BUY"
    if signal in ("UPTREND", "BASING") and regime_state == "RISK-ON":
        return "STARTER"
    return "WATCHLIST"
