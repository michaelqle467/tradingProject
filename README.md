# S&P 500 Value + Trend

A research dashboard that ranks every S&P 500 stock on **Value, Quality, Growth and Momentum** to find undervalued companies with long-term potential. It then uses **SMA, EMA, RSI and MACD** to decide *when* to buy them, and a **SPY/QQQ golden-cross regime filter** to decide *how much*.

**Read [PLAN.md](PLAN.md) for the full strategy, the reasoning behind it, and the backtest results.**

## Data sources
| Data | Source | Key needed |
|---|---|---|
| Daily prices | [Alpaca Market Data](https://alpaca.markets) (official consolidated feed) | Free account, no funding needed |
| Company financials | SEC EDGAR XBRL filings (10-K / 10-Q) | No |
| S&P 500 members and SEC CIKs | Wikipedia | No |
| 1999+ SPY/QQQ history for the backtest | Yahoo Finance | No |
| Congressional trades | U.S. House Clerk Periodic Transaction Reports (official PDFs) | No |
| Party affiliation | unitedstates/congress-legislators (public domain) | No |

**Setup for Alpaca:** sign up at alpaca.markets and generate paper-trading API keys (they include market data). Copy `config.example.json` to `config.local.json` and paste the keys in. That file is git-ignored. Until keys are added, prices fall back to Yahoo.

## Run it

**You need:** Python 3.10 or newer ([python.org](https://www.python.org/downloads/)) and Git. On Windows, tick "Add Python to PATH" when installing.

**1. Download the project**
```bash
git clone https://github.com/michaelqle467/tradingProject.git
cd tradingProject
```

**2. (Optional) Add Alpaca keys** for reliable price data. See *Setup for Alpaca* above. Without keys it uses Yahoo.

**3. Start it.** The first run creates a `.venv` folder and installs the dependencies automatically.

Windows (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
(Plain `.\run.ps1` also works if your PC allows local scripts. The command above avoids the "running scripts is disabled" error.)

macOS / Linux:
```bash
bash run.sh
```

**4. Open http://127.0.0.1:5000** in your browser. Leave the terminal window open; closing it stops the app. Press `Ctrl+C` to stop it.

**What to expect on the first run:**
- **Screener:** about 1–2 minutes to download prices and SEC filings for ~503 stocks.
- **Politician trades:** about 5 minutes to read ~1,000 House filings. The tab shows progress, and later runs only fetch new filings.

**After that:** every start re-downloads the latest prices in the background (SEC filings at most every 12 hours), and the page shows the previous results until the new ones are ready. Use **Refresh data** to update while it's running.

**Manual setup** (if you'd rather not use the scripts):
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r backend/requirements.txt
python backend/app.py
```

## Command-line tools
```bash
python backend/screener.py [--force]   # build the screen, print the top 30
python backend/backtest.py             # SPY/QQQ timing backtests since 1999
python backend/congress.py             # politician trade leaderboard
```

## Layout
| File | What it does |
|---|---|
| `backend/data.py` | S&P 500 constituents, Alpaca prices (Yahoo fallback), disk cache |
| `backend/edgar.py` | SEC EDGAR filings → TTM revenue, earnings, cash flow, debt, equity |
| `backend/config.py` | Reads keys from `config.local.json` or environment variables |
| `backend/indicators.py` | SMA, EMA, RSI, MACD, ATR |
| `backend/strategy.py` | The four layers: regime → score → timing signal → action |
| `backend/screener.py` | Runs the strategy across the whole index and writes `data/screener.json` |
| `backend/backtest.py` | Next-day-execution backtests of the timing rules on SPY and QQQ |
| `backend/congress.py` | Downloads and parses House STOCK Act trade reports; estimates each member's profit |
| `backend/app.py` | Flask API and static file server |
| `frontend/` | Dashboard: regime banner, sortable screener, stock charts, backtest and rules tabs |
| `_legacy/` | The previous intraday RSI/EMA demo, kept for reference |

## Politician trades tab
- **Top 20 leaderboard:** the most profitable House members, ranked by estimated profit on their disclosed purchases.
- **Latest disclosures:** the most recent buys and sells, filterable by member, party, S&P 500 stocks only, or $50k+ trades.

Members disclose dollar ranges, so profit is an estimate (method in the Guide tab). Senate trades aren't included. The Senate's site requires accepting a usage agreement first. By law, this disclosure data may not be used for commercial purposes, credit ratings or fundraising.

## Disclaimer
This is a research tool, not financial advice. SEC data lags for some filers (marked *old filing*), and the fundamental ranking isn't backtested yet (see PLAN.md §7).
