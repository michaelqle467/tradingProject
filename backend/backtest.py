"""Index-level backtests of the timing rules on SPY and QQQ.

Price-only rules can be tested honestly (no look-ahead, no survivorship bias):
signals are computed on the close and applied to the NEXT day's return, cash
earns the 13-week T-bill rate (^IRX), and every switch costs COST_BPS.

The fundamental ranking is NOT backtested here: free data has no point-in-time
fundamentals, so any such test would use today's numbers to pick past winners.

Run:  python backend/backtest.py
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import yfinance as yf

from data import DATA_DIR, _fresh
from indicators import add_all, sma

COST_BPS = 5
START = "1999-03-10"  # QQQ inception


def _load(sym: str) -> pd.DataFrame:
    df = yf.download(sym, start=START, auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna(subset=["Close"])


def _rsi2_positions(d: pd.DataFrame) -> pd.Series:
    """Buy RSI(2)<10 dips while above the 200-day SMA; exit on close above the 5-day SMA."""
    s5 = sma(d["Close"], 5)
    pos, holding = np.zeros(len(d)), False
    for i in range(len(d)):
        c, r2, s200 = d["Close"].iat[i], d["rsi2"].iat[i], d["sma200"].iat[i]
        if not holding and c > s200 and r2 < 10:
            holding = True
        elif holding and (c > s5.iat[i] or c < s200 * 0.95):
            holding = False
        pos[i] = 1.0 if holding else 0.0
    return pd.Series(pos, index=d.index)


def _hysteresis(d: pd.DataFrame, up: float = 1.01, down: float = 0.98) -> pd.Series:
    """200-day SMA filter with a band so small wiggles around the line don't trade."""
    pos, holding = np.zeros(len(d)), True
    for i in range(len(d)):
        c, s = d["Close"].iat[i], d["sma200"].iat[i]
        if np.isnan(s):
            pos[i] = 1.0
            continue
        if holding and c < s * down:
            holding = False
        elif not holding and c > s * up:
            holding = True
        pos[i] = 1.0 if holding else 0.0
    return pd.Series(pos, index=d.index)


def strategies(d: pd.DataFrame) -> dict[str, pd.Series]:
    warm = d["sma200"].notna()
    return {
        "Buy & hold": pd.Series(1.0, index=d.index),
        "200-day SMA filter": ((d["Close"] > d["sma200"]) | ~warm).astype(float),
        "200-day SMA, 1%/2% band": _hysteresis(d),
        "Golden cross (50>200 SMA)": ((d["sma50"] > d["sma200"]) | ~warm).astype(float),
        "MACD>signal & above 200": ((d["macd"] > d["macd_signal"]) & (d["Close"] > d["sma200"])).astype(float),
        "RSI(2) dip-buy above 200": _rsi2_positions(d),
    }


def _metrics(daily: pd.Series, cash: pd.Series, pos: pd.Series) -> dict:
    eq = (1 + daily).cumprod()
    years = len(daily) / 252
    vol = daily.std() * np.sqrt(252)
    excess = daily - cash
    return {
        "cagr": float(eq.iat[-1] ** (1 / years) - 1),
        "vol": float(vol),
        "sharpe": float(excess.mean() / excess.std() * np.sqrt(252)) if excess.std() > 0 else 0.0,
        "max_drawdown": float((eq / eq.cummax() - 1).min()),
        "time_invested": float(pos.mean()),
        "trades": int((pos.diff().abs() > 0).sum()),
        "growth_of_10k": float(10_000 * eq.iat[-1]),
    }


def run(symbols=("SPY", "QQQ"), force: bool = False) -> dict:
    path = DATA_DIR / "backtest.json"
    if not force and _fresh(path):
        return json.loads(path.read_text())
    try:
        loaded = {s: _load(s) for s in ("^IRX", *symbols)}
        if any(df.empty for df in loaded.values()):
            raise RuntimeError("empty download")
    except Exception:
        # 27 years of history barely changes in a day: fall back to the last result.
        if path.exists():
            return json.loads(path.read_text())
        raise
    irx = loaded["^IRX"]["Close"] / 100 / 252
    results = {}
    for sym in symbols:
        d = add_all(loaded[sym])
        ret = d["Close"].pct_change().fillna(0)
        cash = irx.reindex(d.index).ffill().fillna(0)
        rows = {}
        for name, pos in strategies(d).items():
            held = pos.shift(1).fillna(0)  # trade on the next bar
            costs = held.diff().abs().fillna(0) * COST_BPS / 1e4
            daily = held * ret + (1 - held) * cash - costs
            rows[name] = _metrics(daily, cash, held)
        results[sym] = {"start": str(d.index[0].date()), "end": str(d.index[-1].date()), "strategies": rows}
    path.write_text(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    res = run(force=True)
    for sym, r in res.items():
        print(f"\n{sym}  {r['start']} -> {r['end']}")
        print(f"{'strategy':32}{'CAGR':>8}{'MaxDD':>9}{'Sharpe':>8}{'Vol':>8}{'Invested':>10}{'Trades':>8}{'$10k->':>12}")
        for name, m in r["strategies"].items():
            print(f"{name:32}{m['cagr']:8.1%}{m['max_drawdown']:9.1%}{m['sharpe']:8.2f}{m['vol']:8.1%}"
                  f"{m['time_invested']:10.0%}{m['trades']:8d}{m['growth_of_10k']:12,.0f}")
