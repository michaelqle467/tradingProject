"""Company fundamentals straight from SEC EDGAR XBRL filings (10-K / 10-Q).

Free, official, no API key. Every number comes from what the company filed with
the SEC, with its period end and filing date, so the same code can later be used
for point-in-time backtests.

Flow items (revenue, income, cash flow) are trailing-twelve-month (TTM):
    TTM = last annual + current year-to-date - prior year-to-date
Balance-sheet items (equity, debt, cash, assets) are the latest reported value.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests

import config

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# Companies switch tags over time, so each item lists alternatives; the tag with
# the most recent data wins.
FLOW = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                "RevenuesNetOfInterestExpense", "TotalRevenuesAndOtherIncome"],
    "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "op_income": ["OperatingIncomeLoss",
                  "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsForCapitalImprovements"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
           "DepreciationAmortizationAndAccretionNet", "Depreciation"],
}
INSTANT = {
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assets": ["Assets"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "lt_debt": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"],
    "lt_debt_noncurrent": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligationsNoncurrent"],
    "lt_debt_current": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "st_debt": ["ShortTermBorrowings", "CommercialPaper"],
}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(f: dict) -> int:
    return (_d(f["end"]) - _d(f["start"])).days


def _usd(gaap: dict, tag: str) -> list[dict]:
    """Facts for one tag, de-duplicated by period (latest filing wins)."""
    units = gaap.get(tag, {}).get("units", {})
    facts = units.get("USD") or next(iter(units.values()), [])
    best: dict = {}
    for f in facts:
        if f.get("form", "").startswith(("10-K", "10-Q", "20-F", "40-F")) or "form" not in f:
            key = (f.get("start"), f["end"])
            if key not in best or f["filed"] > best[key]["filed"]:
                best[key] = f
    return sorted(best.values(), key=lambda f: f["end"])


def _pick(gaap: dict, tags: list[str]) -> list[dict]:
    """Merge the candidate tags into one series. Companies switch tags over time
    (e.g. Revenues -> RevenueFromContractWithCustomer...), so the tag with the most
    recent data takes priority for each period and the others fill the gaps."""
    series = [(f[-1]["end"], -i, f) for i, t in enumerate(tags) if (f := _usd(gaap, t))]
    merged: dict = {}
    for _, _, facts in sorted(series, reverse=True):
        for f in facts:
            merged.setdefault((f.get("start"), f["end"]), f)
    return sorted(merged.values(), key=lambda f: f["end"])


def _near(a: date, b: date, tol: int = 12) -> bool:
    return abs((a - b).days) <= tol


def ttm(facts: list[dict], end: date | None = None) -> tuple[float | None, str | None]:
    """Trailing-twelve-month value ending at `end` (default: latest period)."""
    dur = [f for f in facts if "start" in f]
    if not dur:
        return None, None
    if end is None:
        end = max(_d(f["end"]) for f in dur if 80 <= _days(f) <= 380)
    at_end = [f for f in dur if _near(_d(f["end"]), end, 5)]
    annual = [f for f in at_end if 350 <= _days(f) <= 380]
    if annual:
        return float(annual[-1]["val"]), str(end)
    ytd = max((f for f in at_end if 80 <= _days(f) < 350), key=_days, default=None)
    if ytd is None:
        return None, None
    fy_start = _d(ytd["start"])
    prior_annual = next((f for f in dur if 350 <= _days(f) <= 380 and _near(_d(f["end"]), fy_start, 10)), None)
    prior_ytd = next((f for f in dur if _near(_d(f["end"]), _d(ytd["end"]) - timedelta(days=365), 12)
                      and abs(_days(f) - _days(ytd)) <= 12), None)
    if prior_annual and prior_ytd:
        return float(prior_annual["val"] + ytd["val"] - prior_ytd["val"]), str(end)
    # Fallback: sum four consecutive ~quarterly periods.
    quarters, cursor = [], end
    for _ in range(4):
        q = next((f for f in dur if 80 <= _days(f) <= 100 and _near(_d(f["end"]), cursor, 10)), None)
        if q is None:
            return None, None
        quarters.append(q["val"])
        cursor = _d(q["start"])
    return float(sum(quarters)), str(end)


def _latest_instant(facts: list[dict]) -> float | None:
    inst = [f for f in facts if "start" not in f]
    return float(inst[-1]["val"]) if inst else None


def _instant_end(facts: list[dict]) -> str:
    inst = [f for f in facts if "start" not in f]
    return inst[-1]["end"] if inst else ""


def _shares(facts: dict, symbol: str, period_end: str | None) -> tuple[float | None, str | None]:
    """Total common shares, from the most recent of: cover page (all classes summed),
    weighted diluted shares, weighted basic shares."""
    cands = []
    dei = facts.get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if dei:
        latest = max(dei, key=lambda f: (f["filed"], f["end"]))
        vals = [f["val"] for f in dei if f["accn"] == latest["accn"] and f["end"] == latest["end"]]
        cands.append((latest["end"], float(sum(vals)), "cover"))
    gaap = facts.get("us-gaap", {})
    for tag in ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"):
        u = gaap.get(tag, {}).get("units", {}).get("shares", [])
        if u:
            f = max(u, key=lambda f: (f["end"], f["filed"]))
            cands.append((f["end"], float(f["val"]), "weighted"))
    if not cands:
        return None, None
    end, val, src = max(cands, key=lambda c: c[0])  # most recent wins; ties keep order
    if symbol == "BRK-B" and val < 5e6:
        val *= 1500  # Berkshire reports Class A-equivalent shares; one A = 1,500 B
    return val, end


def _growth(cur: float | None, prior: float | None) -> float | None:
    if cur is None or prior is None or prior == 0:
        return None
    return (cur - prior) / abs(prior)


def metrics(facts: dict, symbol: str) -> dict:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    out: dict = {}
    period_end = None
    for name, tags in FLOW.items():
        f = _pick(gaap, tags)
        val, end = ttm(f)
        out[f"{name}_ttm"] = val
        if name in ("revenue", "net_income"):
            out[f"{name}_growth"] = None
        if name in ("revenue", "net_income") and end:
            e = _d(end)
            prior, _ = ttm(f, e - timedelta(days=365))
            out[f"{name}_growth"] = _growth(val, prior)
        if name in ("revenue", "net_income") and end and (period_end is None or end > period_end):
            period_end = end
    ends = {}
    for name, tags in INSTANT.items():
        facts_ = _pick(gaap, tags)
        out[name] = _latest_instant(facts_)
        ends[name] = _instant_end(facts_)
    # Total long-term debt, or noncurrent + current, whichever was reported more recently.
    split = None if out["lt_debt_noncurrent"] is None else out["lt_debt_noncurrent"] + (out["lt_debt_current"] or 0)
    if out["lt_debt"] is not None and (split is None or ends["lt_debt"] >= ends["lt_debt_noncurrent"]):
        lt = out["lt_debt"]
    else:
        lt = split
    out["debt"] = None if lt is None and out["st_debt"] is None else (lt or 0) + (out["st_debt"] or 0)
    out["shares"], out["shares_date"] = _shares(facts.get("facts", {}), symbol, period_end)
    # Cross-check: net income / EPS implies a share count (used if the count above is implausible).
    eps, _ = ttm(_pick(gaap, ["EarningsPerShareDiluted", "EarningsPerShareBasic"]))
    ni = out.get("net_income_ttm")
    out["implied_shares"] = ni / eps if ni and eps and ni > 0 and eps > 0 else None
    out["period_end"] = period_end
    filed = [f["filed"] for t in FLOW["net_income"] for f in _usd(gaap, t)]
    out["last_filed"] = max(filed) if filed else None
    return out


# ------------------------------------------------------------------ fetching
_rate_lock = threading.Lock()
_last_call = [0.0]


def _throttled_get(url: str) -> requests.Response:
    with _rate_lock:  # SEC allows 10 requests/second; stay well under
        wait = 0.15 - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
    return requests.get(url, headers={"User-Agent": config.sec_user_agent(), "Accept-Encoding": "gzip"}, timeout=30)


def fetch(symbol: str, cik: int) -> dict:
    for attempt in range(3):
        try:
            r = _throttled_get(FACTS_URL.format(cik=int(cik)))
            if r.status_code == 404:
                return {}
            r.raise_for_status()
            return metrics(r.json(), symbol)
        except Exception:
            time.sleep(2 * (attempt + 1))
    return {}


def fetch_all(pairs: list[tuple[str, int]], workers: int = 6, progress=None) -> dict[str, dict]:
    out, done = {}, 0
    with ThreadPoolExecutor(workers) as ex:
        for (sym, _), m in zip(pairs, ex.map(lambda p: fetch(*p), pairs)):
            if m:
                out[sym] = m
            done += 1
            if progress:
                progress(done, len(pairs))
    return out


if __name__ == "__main__":
    print(json.dumps(fetch("AAPL", 320193), indent=2))
