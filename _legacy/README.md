# Stock-Trader (Demo)
**A simple Python + Flask project with a frontend that fetches price data from Yahoo Finance (yfinance), calculates indicators (RSI, EMA), and gives simple buy/sell/hold suggestions.**

## Features
- Fetches near-live price data from Yahoo Finance using `yfinance`.
- Calculates RSI and EMA indicators and gives a simple signal based on:
  - RSI oversold/overbought levels (default 30/70)
  - EMA crossover (fast vs slow)
  - Basic price action candle check (bullish/bearish engulfing)
- Small frontend (Chart.js) to view OHLC, indicators, and current recommendation.
- Polls the backend for updates (configurable interval).

## Project structure
- `backend/` — Flask backend and indicator code
  - `app.py` — main Flask app, serves frontend and API endpoints
  - `indicators.py` — indicator implementations (EMA, RSI, simple candlestick checks)
  - `requirements.txt` — pip dependencies
- `frontend/` — static frontend (HTML, JS, CSS)
  - `index.html`, `app.js`, `style.css`
- `run.sh` — helper to create venv, install deps, and run the server (Linux/macOS)
- `stock-trader.zip` — this packaged archive (downloadable)

## Quick start (Linux / macOS)
1. Make sure you have Python 3.9+ installed.
2. Unzip the project or clone into your repo.
3. From the project root run:
   ```bash
   bash run.sh
   ```
   This will create a venv, install dependencies, and run the Flask server on `http://127.0.0.1:5000/`.
4. Open your browser to `http://127.0.0.1:5000/` and enter a ticker (e.g. AAPL).

## Quick start (Windows - PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r backend\requirements.txt
python backend\app.py
```

## Notes & Limitations
- `yfinance` provides near-real-time data but may be delayed depending on the ticker and exchange. This demo is **not** financial advice.
- The buy/sell rules are intentionally simple for demonstration. Real trading requires much more robust strategies, backtesting, risk controls, and error handling.
- To connect to a broker or trade automatically you'll need an API from a broker (e.g., Alpaca, Interactive Brokers) and implement authentication + order management. This demo **does not** place real orders.

## Files to customize
- `backend/indicators.py` — tweak indicator parameters and strategy rules.
- `frontend/app.js` — change UI, polling interval, or charts.

## License
MIT
