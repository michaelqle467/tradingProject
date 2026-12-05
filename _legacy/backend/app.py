from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import yfinance as yf
import pandas as pd
import os
from indicators import strategy_signal, rsi, ema

app = Flask(__name__, static_folder='../frontend', static_url_path='/')
CORS(app)

@app.route('/')
def index():
    return send_from_directory('../frontend', 'index.html')

@app.route('/api/history')
def history():
    """Return recent OHLC data for a ticker.
    Query parameters:
     - ticker (str)
     - interval (str) e.g. '1m','2m','5m','15m','1h','1d'
     - period (str) e.g. '1d','5d','60d'
    """
    ticker = request.args.get('ticker', 'AAPL').upper()
    interval = request.args.get('interval', '1m')
    period = request.args.get('period', '5d')
    try:
        data = yf.download(tickers=ticker, period=period, interval=interval, progress=False, threads=False)
        if data.empty:
            return jsonify({'error': 'no data returned for ticker'}), 404
        data = data.reset_index()
        # convert timestamps to ISO strings
        data['Datetime'] = data['Datetime'].astype(str)
        result = data[['Datetime','Open','High','Low','Close','Volume']].tail(500).to_dict(orient='records')
        return jsonify({'ticker': ticker, 'data': result})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/quote')
def quote():
    """Return latest candle(s), indicators, and a strategy signal."""
    ticker = request.args.get('ticker', 'AAPL').upper()
    interval = request.args.get('interval', '1m')
    period = request.args.get('period', '2d')
    try:
        data = yf.download(tickers=ticker, period=period, interval=interval, progress=False, threads=False)
        if data.empty:
            return jsonify({'error': 'no data returned for ticker'}), 404
        # keep last 200 rows
        data = data.tail(200)
        # ensure columns
        df = data[['Open','High','Low','Close','Volume']].copy()
        signal, meta = strategy_signal(df)
        latest = df.iloc[-1].to_dict()
        # include indicators (last values)
        rsi_series = rsi(df['Close'])
        ema_fast = ema(df['Close'], span=12)
        ema_slow = ema(df['Close'], span=26)
        out = {
            'ticker': ticker,
            'signal': signal,
            'meta': meta,
            'latest': {k: float(v) for k,v in latest.items()},
            'rsi': float(rsi_series.iloc[-1]),
            'ema_fast': float(ema_fast.iloc[-1]),
            'ema_slow': float(ema_slow.iloc[-1])
        }
        return jsonify(out)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    # Flask debug disabled for production; enabled here for convenience.
    app.run(host='0.0.0.0', port=port, debug=True)
