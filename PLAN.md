# The S&P 500 Value + Trend Plan

*How this project finds undervalued S&P 500 stocks with long-term potential, and uses SMA, EMA, RSI and MACD to decide when to buy them.*

---

## 1. The short version

No single indicator tells you a stock is undervalued. Moving averages, RSI and MACD are all built from price alone. They can tell you a stock is **cheap compared with its own recent past** ("oversold", "below its 200-day"). They can't tell you it is **cheap compared with what the business earns**. A stock can stay oversold all the way to zero. So this plan splits the job into two parts, each handled by the tool that fits it:

1. **Fundamentals decide *what* to own.** Every one of the ~503 S&P 500 stocks gets a 0–100 long-term score built from Value, Quality, Growth and Momentum, ranked against its own sector.
2. **Line indicators decide *when* to own it.** The 50-day and 200-day SMAs set the trend, RSI(14) finds pullbacks, and MACD confirms the turn back up.
3. **SPY and QQQ decide *how much* to own.** A market-regime filter, based on the 50/200-day golden cross, sets position sizes and turns off new buying in bear markets.

This layering follows decades of published research. Value, quality and momentum are among the best-documented sources of long-run excess return (Fama-French; Asness, Moskowitz & Pedersen, *Value and Momentum Everywhere*, 2013; Novy-Marx, *The Other Side of Value*, 2013). Long-term trend filters have mainly been shown to reduce drawdowns (Faber, *A Quantitative Approach to Tactical Asset Allocation*, 2007). Each factor has gone through long dry spells on its own. Together they cover for each other: value stops you overpaying, quality stops you buying a cheap business that is dying, and momentum and trend stop you buying a falling knife.

---

## 2. Layer 1: Market regime (SPY and QQQ)

**Why first:** In the 2000–02 and 2007–09 bear markets, most stocks fell 40–80% whatever their valuation. Cheap stocks got cheaper. A regime filter is the cheapest insurance available.

**What I tested.** `backend/backtest.py` tests six price-only timing rules on SPY and QQQ from QQQ's launch (March 1999) to December 2026. That covers the dot-com crash, the 2008 crisis, the 2020 COVID crash and the 2022 bear market. Signals are computed on the close and traded the **next** day, so there is no look-ahead. Cash earns the real 13-week T-bill rate, every switch costs 5 basis points, and dividends are included.

| SPY, 1999–2026 | CAGR | Max drawdown | Sharpe | Time invested |
|---|---|---|---|---|
| Buy & hold | 8.3% | **−55.2%** | 0.41 | 100% |
| Close above 200-day SMA | 6.8% | −23.4% | 0.45 | 75% |
| **Golden cross (50-day SMA > 200-day)** | **8.6%** | −33.7% | **0.53** | 75% |
| MACD > signal and above 200-day | 3.0% | −16.9% | 0.18 | 37% |
| RSI(2) dip-buy above 200-day | 5.0% | −10.6% | 0.51 | 10% |

| QQQ, 1999–2026 | CAGR | Max drawdown | Sharpe |
|---|---|---|---|
| Buy & hold | 10.3% | **−83.0%** | 0.42 |
| Close above 200-day SMA | 9.8% | −55.8% | 0.50 |
| **Golden cross (50-day SMA > 200-day)** | **13.4%** | −36.5% | **0.64** |
| MACD > signal and above 200-day | 3.1% | −41.9% | 0.15 |

**What the data says, and what I changed because of it:**

- **The golden cross won on both indexes.** It beat buy-and-hold on return (8.6% vs 8.3% on SPY, 13.4% vs 10.3% on QQQ) and cut the worst loss roughly in half (−83% → −37% on QQQ). It made only ~30 trades in 27 years. So **the regime filter uses the golden cross**, not the more popular "price above 200-day" rule.
- **"Price above 200-day" protects you but costs return on SPY** (6.8% vs 8.3%). It makes 187 trades because the price keeps crossing back and forth over the line. Here it is only an *early warning* that shows up on the dashboard.
- **MACD alone is a poor strategy.** It traded about 500 times and lagged badly. So MACD is used only as a *confirmation* tick inside the stock-level entry rule, never on its own.
- **RSI(2) dip-buying is efficient but rarely invested.** It earned 5% while invested only 10% of the time, and its Sharpe ratio was strong. It suits a short-term trading account, not a long-term portfolio. I kept it in the backtest for reference.

**The rules:**

| State | Condition | What you do |
|---|---|---|
| **RISK-ON** | SPY *and* QQQ golden cross | Buy at full size on BUY signals; STARTER positions allowed |
| **CAUTION** | Only one in a golden cross | Half-size new positions; prefer Quality ≥ 70 |
| **RISK-OFF** | Neither | No new buys. New cash goes to T-bills. Existing holdings are managed by their own exits |

Even in RISK-OFF, keep holding positions whose risk lines haven't been hit, and keep making regular index contributions. The regime filter controls *new stock bets*. It isn't a signal to sell everything.

---

## 3. Layer 2: Finding undervalued stocks with long-term potential

Each stock gets four sub-scores from 0 to 100. Value, Quality and Growth are **percentile ranks within the stock's GICS sector**. This is the most important design choice in the scoring. Without it, "cheapest stocks" just means "all banks, energy and utilities", and "best quality" just means "all software". Sector-relative ranking asks the better question: *is this the cheapest good business in its industry?*

### Value (35% of the score): "Am I paying a fair price?"

All inputs are **trailing twelve months (TTM) from the company's own SEC filings** (10-K and 10-Q), divided by today's market cap.

| Metric | Weight | Why |
|---|---|---|
| Earnings yield (TTM net income / market cap, the inverse of P/E) | 35% | Price paid per dollar of actual earnings |
| Free-cash-flow yield ((operating cash flow − capex) / market cap) | 35% | Cash is hard to fake. This is the most reliable value signal |
| EBITDA / Enterprise Value | 30% | Counts debt, so it's fair across different capital structures |

Banks, insurers and REITs don't have meaningful EBITDA or FCF figures, so for **Financials and Real Estate** both of those slots use book yield (equity / market cap) (1 / price-to-book) instead.

### Quality (30%): "Is this a business worth owning for years?"

ROE (35%, capped at ±100% so tiny equity bases don't skew it), operating margin (25%), ROA (20%) and low debt-to-equity (20%). Quality is the defence against value traps. Most stocks that look cheap are cheap because the business is getting worse.

### Growth (15%): "Is it getting bigger?"

Year-over-year revenue growth and earnings growth, half each. This gets the smallest weight because growth estimates are the noisiest input.

### Momentum (20%): "Is the market starting to agree?"

The 12-1 month return: the price change from 12 months ago to 1 month ago. The latest month is skipped because very short-term returns tend to reverse. This is ranked across the **whole** S&P 500, not within sectors, because sector momentum is itself a real signal.

### The two outputs

- **Composite score** = 0.35·Value + 0.30·Quality + 0.15·Growth + 0.20·Momentum. A score of **70 or more** makes a stock a *candidate*.
- **Undervalued flag** = Value ≥ 70 **and** Quality ≥ 50. In plain English: top 30% cheapest in its sector, and at least an average business. Undervalued stocks are always candidates, even with a lower composite. That leaves room for a quality company that is temporarily out of favour (low momentum).

When I ran it (prices as of 4 Dec 2026, SEC filings through Q3 2026), **59 stocks** were flagged undervalued and **70** were candidates.

---

## 4. Layer 3: Timing with line indicators

A good score tells you a stock is worth owning. The timing rules tell you whether *today* is a good day to buy it. Each stock gets one signal:

| Signal | Rule | Meaning |
|---|---|---|
| **BUY ZONE** | Uptrend + pullback + MACD histogram rising today | The ideal entry: a healthy trend, a dip, and the dip turning up |
| **PULLBACK** | Uptrend + pullback, MACD still falling | Close. Wait for the turn |
| **UPTREND** | Close and 50-day SMA both above the 200-day SMA | Fine to own; better to add on a pullback |
| **EXTENDED** | RSI(14) ≥ 70 or ≥ 15% above the 50-day | Don't chase. The odds of a pullback are high |
| **BASING** | Not in a downtrend, above the 50-day, MACD above signal | A downtrend repairing. Often where value stocks turn around |
| **DOWNTREND** | Close and 50-day both below the 200-day | Avoid new buys. Cheap can get cheaper |

Definitions:
- **Uptrend** = close > 200-day SMA **and** 50-day SMA > 200-day SMA. This is the same golden-cross logic that won the index backtest, applied to each stock.
- **Pullback** = RSI(14) ≤ 45 **or** price within 2% of the 50-day SMA. In an uptrend RSI rarely reaches the textbook 30, so 40–45 marks a normal dip. The 50-day SMA is where institutions tend to defend strong trends.
- **MACD turn** = today's MACD histogram is higher than yesterday's. Selling pressure is easing.
- **EMA(21)** is drawn on the chart as the short-term trend guide. The strategy uses SMAs for structure because they whipsaw less on daily data.

Why use technicals at all for a long-term investor? Because the worst losses in value investing come from **buying too early**. A stock that is cheap and in a downtrend is usually cheap for a reason the numbers don't show yet. Waiting for the trend to repair gives up a little upside in exchange for avoiding most of the falling knives.

---

## 5. Layer 4: From signals to actions

| Action | Condition | Size |
|---|---|---|
| **BUY** | Candidate + BUY ZONE + regime not RISK-OFF | Full position (half in CAUTION) |
| **STARTER** | Candidate + UPTREND or BASING + RISK-ON | ⅓ of a position; add the rest on the next BUY ZONE |
| **WATCHLIST** | Candidate, but timing or regime is wrong | Nothing yet. Set an alert |

### Position sizing
- **Equal weight, 15–25 positions.** At most 5% of the portfolio in one stock, and at most 25% in one sector. The scoring already concentrates in whichever sectors look cheap, so the sector cap matters.
- **Risk-based check.** The dashboard shows a *risk line* for each stock: the lower of the 200-day SMA and price − 3×ATR(14). Size the position so that hitting the line costs no more than **1% of the portfolio**. If that works out smaller than 5%, use the smaller amount.

### Exits (the part most plans skip)
1. **Thesis exit (monthly):** sell if the composite score falls below **50**. The stock has become expensive, or the business is getting worse.
2. **Risk exit (daily close):** sell if the stock **closes** below its risk line. Use a close, not an intraday break, to avoid getting shaken out by noise.
3. **Trim:** if one position grows past 8% of the portfolio, cut it back to 5%.
4. **Never** average down on a stock in DOWNTREND, however good its score.

### Routine
- **Daily (2 minutes):** check the regime banner and any risk-line breaches.
- **Weekly:** review the BUY and STARTER lists and place orders after the close or at the next open.
- **Monthly:** click *Refresh data*, re-rank, run the thesis-exit check, rebalance anything over its cap.
- **Quarterly:** after earnings season, read the 10-Q of every holding. The screen is where research starts, not a replacement for it.

---

## 6. What it shows right now (4 Dec 2026)

- **Regime: RISK-ON, with a warning.** SPY and QQQ both still have their 50-day above the 200-day, but both have closed *below* the 200-day (SPY −0.6%, QQQ −4.4%). Historically that's often how a death cross starts. Be choosy and consider half size.
- **BUY signals (9):** NEM, MPC, VLO, STLD, NTAP, MDT, UHS, TEL, BR.
- **Highest-scoring but in a DOWNTREND (watchlist):** SNDK, WDC, STX, DVA, FCX, GEV. These are strong businesses at good prices whose trend hasn't repaired yet. The plan is to wait for BASING or a golden cross.

These names are **an output of the model, not a recommendation**. They will change every time the data is refreshed.

---

## 7. Honest limitations

1. **The stock-picking layer isn't backtested yet.** Testing the value score on 2015 prices with 2026 financials would be look-ahead bias, and using today's index members ignores the companies that dropped out (survivorship bias). SEC EDGAR records the date each number was *filed*, so the fix is now possible for free: rebuild the score as of each past month using only filings published before that date. Historical index membership is the remaining gap. **This is the most important next step.** Until then, the factor logic rests on published research, not on this code.
2. **Data sources and their gaps.** Prices come from Alpaca's official market data, financials from SEC EDGAR, and index members from Wikipedia. SEC's data API runs behind for some filers: about 35 companies, mostly utilities, REITs and brand-new listings. Those are marked **old filing** in the UI. One-off items still distort TTM earnings. The score uses only reported numbers, not analyst forecasts, so it is backward-looking by design.
3. **Backtests flatter.** The index results include no taxes. The golden-cross edge on QQQ comes mostly from avoiding 2000–02 and 2008, and those exact crashes won't happen again. Expect the main benefit to be **smaller drawdowns**, not higher returns.
4. **Factors underperform for years at a time.** Value lagged growth for most of 2010–2020. The plan only works if you can stick with it through that.
5. **For most people, the honest benchmark is just holding SPY.** Run this strategy alongside a core index position, for example 70% SPY/QQQ and 30% in this strategy. Track it for a year, ideally on paper first, before putting more into it.

---

## 8. Roadmap

1. **Point-in-time backtest** of the full four-layer system, using SEC filing dates (free) plus historical S&P 500 membership. Tune the weights only on 2005–2017 and check them on 2018–2026.
2. **Earnings-revision factor:** stocks with rising analyst estimates tend to outperform. This needs an estimates feed, which SEC doesn't provide.
3. **Portfolio tracker:** enter your holdings and get risk-line and score-drop alerts by email or push.
4. **Paper trading through Alpaca's API** to log real fills before using real money.
5. **Insider buying and share buybacks** as extra quality/value inputs.

*Not financial advice. This is a research tool. Every decision, and every result, is yours.*
