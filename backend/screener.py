"""Build the full S&P 500 screen and cache it to data/screener.json.

Run:  python backend/screener.py            (uses caches younger than 20h)
      python backend/screener.py --force    (re-downloads everything)
"""
from __future__ import annotations

import json
import math
import sys
import time

import pandas as pd

import data
import strategy

INDEXES = ["SPY", "QQQ"]
OUT = data.DATA_DIR / "screener.json"


def build(force: bool = False, progress=None) -> dict:
    t0 = time.time()
    uni = data.sp500_constituents(force=force)
    symbols = uni["symbol"].tolist()

    say = progress or (lambda msg: print(msg, flush=True))
    say(f"Downloading 2y of daily prices for {len(symbols)} stocks + {INDEXES}...")
    px = data.prices(symbols + INDEXES, period="2y", force=force)
    missing_idx = [s for s in INDEXES if s not in px]
    if missing_idx or len(px) < 0.9 * len(symbols):
        # Keep the previous screen instead of publishing one built on partial data.
        raise RuntimeError(f"Only got prices for {len(px)} symbols (missing {missing_idx or 'many stocks'}) "
                           f"from {data.price_source()}. Previous results kept; try Refresh in a few minutes.")
    reg = strategy.regime({s: px[s] for s in INDEXES})

    say("Reading company filings from SEC EDGAR...")
    fund = data.fundamentals(uni, force=force,
                             progress=lambda d, n: d % 25 == 0 and say(f"SEC filings {d}/{n}"))

    last_price = pd.Series({s: float(df["Close"].iloc[-1]) for s, df in px.items()})
    metrics = strategy.derive_metrics(fund, last_price, px)
    sector = uni.set_index("symbol")["gics_sector"].reindex(metrics.index)
    scores = strategy.score_fundamentals(metrics, strategy.momentum_12_1(px), sector)
    meta_all = uni.set_index("symbol")
    stale_cutoff = str((pd.Timestamp.now() - pd.Timedelta(days=150)).date())

    rows = []
    for sym in symbols:
        tech = strategy.technical_state(px[sym]) if sym in px else {"signal": "NO DATA"}
        meta = meta_all.loc[sym]
        m, sc = metrics.loc[sym], scores.loc[sym]
        row = {
            "symbol": sym, "name": meta["name"], "sector": meta["gics_sector"],
            "industry": meta["gics_sub_industry"],
            **{k: m[k] for k in ["market_cap", "pe", "earnings_yield", "fcf_yield", "ebitda_ev", "roe", "roa",
                                 "operating_margin", "debt_to_equity", "revenue_growth", "earnings_growth",
                                 "period_end", "last_filed"]},
            **{k: (bool(v) if k == "undervalued" else v) for k, v in sc.items()},
            **tech,
        }
        pe_ = row["period_end"]
        row["filing_stale"] = not isinstance(pe_, str) or pe_ < stale_cutoff
        row["action"] = strategy.action(row["composite"], row["undervalued"], tech["signal"], reg["state"])
        rows.append(row)

    rows.sort(key=lambda r: r["composite"] or 0, reverse=True)
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    result = {
        "generated_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "as_of": str(px["SPY"].index[-1].date()),
        "regime": reg, "weights": strategy.WEIGHTS, "stocks": rows,
        "sources": {"prices": data.price_source(), "fundamentals": "SEC EDGAR (10-K/10-Q filings)",
                    "constituents": "Wikipedia S&P 500 list"},
        "build_seconds": round(time.time() - t0, 1),
    }
    result = _clean(result)
    # allow_nan=False guarantees strict JSON that browsers can parse.
    OUT.write_text(json.dumps(result, allow_nan=False))
    return result


def _clean(o):
    """Recursively turn NaN/inf/numpy scalars into JSON-safe Python values."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (bool, str)) or o is None:
        return o
    if hasattr(o, "item"):  # numpy scalar
        o = o.item()
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, int):
        return o
    return str(o)


def load() -> dict | None:
    return _clean(json.loads(OUT.read_text())) if OUT.exists() else None


if __name__ == "__main__":
    res = build(force="--force" in sys.argv)
    reg = res["regime"]
    print(f"\nRegime: {reg['state']} - {reg['guidance']}\n")
    print(f"{'#':>3} {'sym':6} {'sector':24} {'comp':>5} {'val':>5} {'qual':>5} {'grw':>5} {'mom':>5}  {'signal':10} action")
    for r in res["stocks"][:30]:
        flag = "*" if r["undervalued"] else " "
        print(f"{r['rank']:>3} {r['symbol']:6} {str(r['sector'])[:24]:24} {r['composite']:5.0f} {r['value']:5.0f}"
              f"{flag}{r['quality']:5.0f} {r['growth']:5.0f} {r['momentum']:5.0f}  {r['signal']:10} {r['action']}")
    print(f"\n* = undervalued (value>=70 and quality>=50).  Built in {res['build_seconds']}s.")
