import numpy as np
import pandas as pd

def ema(series: pd.Series, span: int):
    """Exponential moving average using pandas ewm."""
    return series.ewm(span=span, adjust=False).mean()

def rsi(series: pd.Series, period: int = 14):
    """Compute RSI (Relative Strength Index) for given price series."""
    delta = series.diff()
    up = delta.clip(lower=0)
    down = -1 * delta.clip(upper=0)
    ma_up = up.ewm(alpha=1/period, adjust=False).mean()
    ma_down = down.ewm(alpha=1/period, adjust=False).mean()
    rs = ma_up / (ma_down.replace(0, np.nan))
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)

def last_candles(df, n=3):
    """Return last n candles as DataFrame (expects columns ['Open','High','Low','Close'])."""
    return df[['Open','High','Low','Close']].tail(n)

def simple_candle_signal(df):
    """A tiny price-action check returning 'bullish', 'bearish', or 'neutral' depending on simple patterns.
    - bullish engulfing
    - bearish engulfing
    If no clear pattern, return 'neutral'.
    """
    if len(df) < 2:
        return 'neutral'
    last = df.iloc[-1]
    prev = df.iloc[-2]
    # bullish candle: close > open
    last_bull = last['Close'] > last['Open']
    prev_bull = prev['Close'] > prev['Open']

    # engulfing: body of last completely contains body of prev in opposite direction
    last_body_low = min(last['Open'], last['Close'])
    last_body_high = max(last['Open'], last['Close'])
    prev_body_low = min(prev['Open'], prev['Close'])
    prev_body_high = max(prev['Open'], prev['Close'])

    if (last_bull and not prev_bull) and (last_body_low < prev_body_low and last_body_high > prev_body_high):
        return 'bullish'
    if (not last_bull and prev_bull) and (last_body_low < prev_body_low and last_body_high > prev_body_high):
        return 'bearish'
    return 'neutral'

def strategy_signal(df, rsi_period=14, rsi_oversold=30, rsi_overbought=70, ema_fast=12, ema_slow=26):
    """Return a simple strategy signal: 'buy', 'sell', or 'hold' based on indicators."""
    close = df['Close']
    rsi_vals = rsi(close, rsi_period)
    ema_f = ema(close, ema_fast)
    ema_s = ema(close, ema_slow)
    latest_rsi = float(rsi_vals.iloc[-1])
    latest_ema_f = float(ema_f.iloc[-1])
    latest_ema_s = float(ema_s.iloc[-1])

    # EMA crossover check (fast over slow => bullish)
    ema_signal = 'bullish' if latest_ema_f > latest_ema_s else 'bearish'

    # RSI check
    rsi_signal = 'oversold' if latest_rsi < rsi_oversold else ('overbought' if latest_rsi > rsi_overbought else 'neutral')

    candle = simple_candle_signal(df)

    # decision matrix (very simple and conservative)
    if ema_signal == 'bullish' and rsi_signal == 'oversold' and candle == 'bullish':
        return 'buy', {'ema_signal': ema_signal, 'rsi': latest_rsi, 'candle': candle}
    if ema_signal == 'bearish' and rsi_signal == 'overbought' and candle == 'bearish':
        return 'sell', {'ema_signal': ema_signal, 'rsi': latest_rsi, 'candle': candle}
    # milder signals
    if ema_signal == 'bullish' and rsi_signal == 'neutral':
        return 'buy', {'ema_signal': ema_signal, 'rsi': latest_rsi, 'candle': candle}
    if ema_signal == 'bearish' and rsi_signal == 'neutral':
        return 'sell', {'ema_signal': ema_signal, 'rsi': latest_rsi, 'candle': candle}
    return 'hold', {'ema_signal': ema_signal, 'rsi': latest_rsi, 'candle': candle}
