"""Congressional stock trades from official STOCK Act disclosures.

Source: the House Clerk's Periodic Transaction Reports (PTRs), the official
filings members must submit within 45 days of a trade:
  index  https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{year}FD.zip
  report https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{DocID}.pdf
Party affiliation comes from the public-domain unitedstates/congress-legislators dataset.

Legal note (5 U.S.C. 13107): disclosure data may not be used for any unlawful
purpose, commercial purpose, credit rating, or fundraising/solicitation.
Personal research is fine.

Profit is an ESTIMATE: members disclose dollar ranges, not exact amounts or prices.
Each purchase is valued at the range midpoint, bought at the close on the trade
date, and held until the member's next disclosed sale of that ticker (or today).

Run:  python backend/congress.py
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pandas as pd
import requests

import data

BASE = "https://disclosures-clerk.house.gov/public_disc"
LEGISLATORS = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
UA = {"User-Agent": "Mozilla/5.0 (personal research; sp500-screener)"}
DIR = data.DATA_DIR / "congress"
DIR.mkdir(exist_ok=True)
OUT = data.DATA_DIR / "congress.json"
MIN_BUYS = 3  # members need at least this many priced purchases to be ranked

TX = re.compile(
    r"\((?P<ticker>[A-Z][A-Z0-9.\-]{0,7})\)\s*\[(?P<atype>[A-Z]{2})\]\s*"
    r"(?P<type>P|S \(partial\)|S|E)\s+(?P<tx>\d{2}/\d{2}/\d{4})\s+(?P<notif>\d{2}/\d{2}/\d{4})\s+"
    r"(?P<amt>Over \$[\d,]+|\$[\d,]+\s*-\s*\$[\d,]+|\$[\d,]+)")
TYPES = {"P": "Buy", "S": "Sell", "S (partial)": "Sell (partial)", "E": "Exchange"}
ATYPES = {"ST": "Stock", "OP": "Option", "EF": "ETF", "GS": "Gov. security", "CS": "Corp. bond"}


# ------------------------------------------------------------------ download + parse
def _index(year: int) -> list[dict]:
    path = DIR / f"{year}FD.zip"
    if not data._fresh(path, 12 if year == date.today().year else 24 * 365):
        r = requests.get(f"{BASE}/financial-pdfs/{year}FD.zip", headers=UA, timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read(f"{year}FD.xml"))
    out = []
    for m in root.findall("Member"):
        if m.findtext("FilingType") != "P":
            continue
        out.append({
            "doc_id": m.findtext("DocID"), "year": year,
            "first": (m.findtext("First") or "").strip(), "last": (m.findtext("Last") or "").strip(),
            "state_dst": m.findtext("StateDst") or "",
            "filed": datetime.strptime(m.findtext("FilingDate"), "%m/%d/%Y").date().isoformat(),
        })
    return out


def _amount(s: str) -> tuple[float, float]:
    nums = [float(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", s)]
    if s.startswith("Over"):
        return nums[0], nums[0]
    return (nums[0], nums[-1]) if nums else (0.0, 0.0)


def _asset_name(text: str, start: int) -> tuple[str, str]:
    """Asset description = the lines just before '(TICKER)', minus filing metadata."""
    lines = text[max(0, start - 400):start].split("\n")
    keep = []
    for line in reversed(lines):
        if ":" in line or "$200?" in line or re.search(r"\$[\d,]+$", line.strip()) or "[" in line:
            break
        keep.insert(0, line.strip())
        if len(keep) >= 5:
            break
    name = " ".join(keep).strip()
    owner = "Self"
    m = re.match(r"^(SP|JT|DC)\s+(.*)", name)
    if m:
        owner, name = {"SP": "Spouse", "JT": "Joint", "DC": "Dependent"}[m.group(1)], m.group(2)
    return owner, name


def parse_ptr(text: str) -> list[dict]:
    out = []
    for m in TX.finditer(text):
        owner, asset = _asset_name(text, m.start())
        lo, hi = _amount(m.group("amt"))
        out.append({
            "ticker": m.group("ticker").replace(".", "-"),
            "asset": asset, "owner": owner,
            "asset_type": ATYPES.get(m.group("atype"), m.group("atype")),
            "type": TYPES[m.group("type")],
            "tx_date": datetime.strptime(m.group("tx"), "%m/%d/%Y").date().isoformat(),
            "notified": datetime.strptime(m.group("notif"), "%m/%d/%Y").date().isoformat(),
            "amount_low": lo, "amount_high": hi,
        })
    return out


_lock = threading.Lock()
_last = [0.0]


def _fetch_report(f: dict) -> list[dict] | None:
    """Parsed trades for one filing; cached forever because filings never change."""
    path = DIR / f"{f['year']}_{f['doc_id']}.json"
    if path.exists():
        return json.loads(path.read_text())
    import pypdf
    url = f"{BASE}/ptr-pdfs/{f['year']}/{f['doc_id']}.pdf"
    for attempt in range(3):
        try:
            with _lock:  # be polite to the Clerk's server: ~4 requests/second
                wait = 0.25 - (time.time() - _last[0])
                if wait > 0:
                    time.sleep(wait)
                _last[0] = time.time()
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 404:
                trades = []
                break
            r.raise_for_status()
            text = "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(io.BytesIO(r.content)).pages)
            trades = parse_ptr(text)  # scanned paper filings have no text -> []
            break
        except Exception:
            time.sleep(2 * (attempt + 1))
    else:
        return None  # retry next run
    path.write_text(json.dumps(trades))
    return trades


def _legislators() -> dict:
    """(last name, state) -> (official name, party letter) for current and recent House members."""
    out = {}
    for fname, url in (("legislators_historical.json", LEGISLATORS.replace("current", "historical")),
                       ("legislators.json", LEGISLATORS)):  # current last, so it wins
        path = DIR / fname
        if not data._fresh(path, 24 * 7):
            try:
                path.write_text(requests.get(url, timeout=120).text, encoding="utf-8")
            except Exception:
                pass
        if not path.exists():
            continue
        for p in json.loads(path.read_text(encoding="utf-8")):
            reps = [t for t in p["terms"] if t["type"] == "rep" and t["end"] >= "2023-01-01"]
            if not reps:
                continue
            t = reps[-1]
            n = p["name"]
            full = n.get("official_full") or f"{n.get('nickname') or n['first']} {n['last']}"
            out[(n["last"].lower(), t["state"])] = (full, t.get("party", "")[:1])
    return out


def _match(leg: dict, last: str, state: str):
    """Clerk names are messy ('Scott Franklin' as a last name), so try each word."""
    words = last.lower().replace(",", " ").split()
    for key in [last.lower()] + words[::-1]:
        if (key, state) in leg:
            return leg[(key, state)]
    return None


def load_trades(years: list[int], progress=None) -> pd.DataFrame:
    filings = [f for y in years for f in _index(y)]
    rows, done = [], 0
    with ThreadPoolExecutor(4) as ex:
        for f, trades in zip(filings, ex.map(_fetch_report, filings)):
            done += 1
            if progress and done % 25 == 0:
                progress(f"House disclosures {done}/{len(filings)}")
            for t in trades or []:
                rows.append({**t, "member": f"{f['first']} {f['last']}".strip(), "last": f["last"],
                             "state_dst": f["state_dst"], "filed": f["filed"], "doc_id": f["doc_id"],
                             "url": f"{BASE}/ptr-pdfs/{f['year']}/{f['doc_id']}.pdf"})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    leg = _legislators()
    matched = [_match(leg, l, sd[:2]) for l, sd in zip(df["last"], df["state_dst"])]
    df["member"] = [m[0] if m else name for m, name in zip(matched, df["member"])]
    df["party"] = [m[1] if m else "" for m in matched]
    df["chamber"] = "House"
    return df


# ------------------------------------------------------------------ performance
def _close_on(px: pd.DataFrame, day: str) -> float | None:
    """Close on the trade date, or the next trading day."""
    s = px["Close"][px.index >= pd.Timestamp(day)]
    return float(s.iloc[0]) if len(s) else None


def analyze(df: pd.DataFrame, progress=None) -> dict:
    sp500 = set(data.sp500_constituents()["symbol"])
    stocks = df[df["asset_type"].isin(["Stock", "ETF"])]
    tickers = sorted(set(stocks["ticker"]) | {"SPY"})
    if progress:
        progress(f"Pricing {len(tickers)} traded tickers...")
    px = data.prices(tickers, period="3y", tag="congress", force=True)
    spy = px["SPY"]
    today = str(spy.index[-1].date())

    df = df.sort_values(["tx_date", "doc_id"]).reset_index(drop=True)
    df["amount_mid"] = (df["amount_low"] + df["amount_high"]) / 2
    df["sp500"] = df["ticker"].isin(sp500)
    df["delay_days"] = (pd.to_datetime(df["filed"]) - pd.to_datetime(df["tx_date"])).dt.days

    # Return since the trade, for every priced stock trade (buys and sells).
    since, entry = [], []
    for t in df.itertuples():
        p = px.get(t.ticker) if t.asset_type in ("Stock", "ETF") else None
        c0 = _close_on(p, t.tx_date) if p is not None else None
        entry.append(c0)
        since.append(float(p["Close"].iloc[-1]) / c0 - 1 if c0 else None)
    df["entry_price"], df["return_since"] = entry, since

    # Purchases: hold until the member's next sale of the same ticker, else today.
    sells = df[df["type"].str.startswith("Sell")]
    pos = []
    for t in df[(df["type"] == "Buy") & df["entry_price"].notna()].itertuples():
        later = sells[(sells["member"] == t.member) & (sells["ticker"] == t.ticker) & (sells["tx_date"] > t.tx_date)]
        exit_day = later["tx_date"].iloc[0] if len(later) else today
        p = px[t.ticker]
        exit_px = _close_on(p, exit_day) if exit_day != today else float(p["Close"].iloc[-1])
        s0, s1 = _close_on(spy, t.tx_date), (_close_on(spy, exit_day) if exit_day != today else float(spy["Close"].iloc[-1]))
        if not exit_px or not s0 or not s1:
            continue
        ret = exit_px / t.entry_price - 1
        pos.append({"member": t.member, "party": t.party, "state_dst": t.state_dst, "ticker": t.ticker,
                    "mid": t.amount_mid, "ret": ret, "excess": ret - (s1 / s0 - 1),
                    "gain": t.amount_mid * ret, "closed": exit_day != today})
    p = pd.DataFrame(pos)

    board = []
    if not p.empty:
        for member, g in p.groupby("member"):
            if len(g) < MIN_BUYS:
                continue
            mt = df[df["member"] == member]
            w = g["mid"].sum()
            top = g.groupby("ticker")["gain"].sum().sort_values(ascending=False)
            board.append({
                "member": member, "party": g["party"].iloc[0], "state_dst": g["state_dst"].iloc[0],
                "est_gain": float(g["gain"].sum()), "est_bought": float(w),
                "return": float(g["gain"].sum() / w), "excess_vs_spy": float((g["excess"] * g["mid"]).sum() / w),
                "beat_spy_rate": float((g["excess"] > 0).mean()), "buys": int(len(g)),
                "trades": int(len(mt)), "last_filed": str(mt["filed"].max()),
                "best_tickers": [k for k, v in top.head(3).items() if v > 0],
            })
    board.sort(key=lambda b: b["est_gain"], reverse=True)

    cols = ["member", "party", "state_dst", "chamber", "ticker", "asset", "asset_type", "type", "owner",
            "tx_date", "filed", "delay_days", "amount_low", "amount_high", "sp500", "return_since", "url"]
    recent = df.sort_values(["filed", "tx_date"], ascending=False)[cols].head(400)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"), "prices_as_of": today,
        "source": "U.S. House Clerk Periodic Transaction Reports (STOCK Act)",
        "coverage": {"filings_from": str(df["filed"].min()), "filings_to": str(df["filed"].max()),
                     "trades": int(len(df)), "members": int(df["member"].nunique()),
                     "priced_buys": int(len(p))},
        "leaderboard": board[:20], "ranked_members": len(board),
        "recent": recent.to_dict(orient="records"),
    }


def build(progress=None) -> dict:
    from screener import _clean
    say = progress or (lambda m: print(m, flush=True))
    year = date.today().year
    say("Reading House disclosure index...")
    df = load_trades([year - 1, year], progress=say)
    if df.empty:
        raise RuntimeError("No congressional trades could be parsed.")
    res = _clean(analyze(df, progress=say))
    OUT.write_text(json.dumps(res, allow_nan=False))
    return res


def load() -> dict | None:
    return json.loads(OUT.read_text()) if OUT.exists() else None


if __name__ == "__main__":
    r = build()
    print(json.dumps(r["coverage"], indent=1))
    for i, b in enumerate(r["leaderboard"], 1):
        print(f"{i:2} {b['member']:28} {b['party']:1} {b['state_dst']:5} est ${b['est_gain']:>12,.0f}  "
              f"ret {b['return']:6.1%}  vs SPY {b['excess_vs_spy']:+6.1%}  buys {b['buys']:3}  {b['best_tickers']}")
