"""Flask server for the S&P 500 value + trend dashboard.

Run:  python backend/app.py   then open http://127.0.0.1:5000
Every launch refreshes prices, SEC filings, the backtest and congressional
trades in the background; previous results are served until new ones are ready.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import pandas as pd
from flask import Flask, abort, jsonify, send_from_directory

import backtest
import congress
import data
import screener
from indicators import add_all

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="")

_jobs = {name: {"running": False, "message": "", "error": None} for name in ("screen", "congress")}
_lock = threading.Lock()


def _run(name: str, fn) -> None:
    job = _jobs[name]
    job.update(running=True, message="Starting...", error=None)
    try:
        fn(lambda m: job.update(message=m))
        job["message"] = "Done"
    except Exception as e:  # surfaced to the UI
        job["error"] = str(e)
    finally:
        job["running"] = False


def _screen_work(say):
    screener.build(force=True, progress=say)
    say("Updating backtest...")
    try:
        backtest.run(force=True)  # long-history index data still comes from Yahoo
    except Exception:
        pass  # the backtest keeps its last result


def _start(names: list[str]) -> bool:
    """Run the named jobs one after another in a background thread."""
    with _lock:
        if any(_jobs[n]["running"] for n in names):
            return False
        for n in names:
            _jobs[n].update(running=True, message="Queued...", error=None)
    work = {"screen": _screen_work, "congress": lambda say: congress.build(progress=say)}

    def chain():
        for n in names:
            _run(n, work[n])

    threading.Thread(target=chain, daemon=True).start()
    return True


@app.get("/")
def index():
    return send_from_directory(FRONTEND, "index.html")


@app.get("/api/screener")
def get_screener():
    res = screener.load()
    if res is None:
        _start(["screen"])
        return jsonify({"status": "building", "job": _jobs["screen"]}), 202
    return jsonify({**res, "job": _jobs["screen"]})


@app.post("/api/refresh")
def refresh():
    return jsonify({"started": _start(["screen", "congress"]), "job": _jobs["screen"]})


@app.get("/api/status")
def status():
    return jsonify(_jobs["screen"])


@app.get("/api/congress")
def get_congress():
    res = congress.load()
    if res is None:
        if not _jobs["congress"]["running"]:
            _start(["congress"])
        return jsonify({"status": "building", "job": _jobs["congress"]}), 202
    return jsonify({**res, "job": _jobs["congress"]})


@app.get("/api/congress/status")
def congress_status():
    return jsonify(_jobs["congress"])


@app.get("/api/stock/<symbol>")
def stock(symbol: str):
    symbol = symbol.upper().replace(".", "-")
    res = screener.load() or {"stocks": []}
    row = next((s for s in res["stocks"] if s["symbol"] == symbol), None)
    if row is None and symbol not in ("SPY", "QQQ"):
        abort(404, "Not an S&P 500 constituent")
    # Reuse the universe price cache, which is re-downloaded on every server start.
    uni_path = data.DATA_DIR / "prices_universe_2y.pkl"
    px = pd.read_pickle(uni_path).get(symbol) if uni_path.exists() else None
    if px is None:
        px = data.prices([symbol], period="2y", force=True, tag=f"single_{symbol}").get(symbol)
    if px is None:
        abort(404, "No price data")
    d = add_all(px).tail(400)
    d.index = d.index.strftime("%Y-%m-%d")
    cols = ["Close", "sma50", "sma200", "ema21", "rsi14", "macd", "macd_signal", "macd_hist"]
    series = {c: [None if pd.isna(v) else round(float(v), 4) for v in d[c]] for c in cols}
    return jsonify({"symbol": symbol, "row": row, "dates": list(d.index), "series": series})


@app.get("/api/backtest")
def get_backtest():
    return jsonify(backtest.run())


if __name__ == "__main__":
    # Every launch pulls the latest data in the background, screen first.
    _start(["screen", "congress"])
    print("Dashboard: http://127.0.0.1:%s  (refreshing data in the background...)" % os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
