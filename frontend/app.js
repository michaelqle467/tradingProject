const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v, d = 1) => (v == null ? "—" : (v * 100).toFixed(d) + "%");
const num = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
const money = (v) => (v == null ? "—" : v >= 1e12 ? "$" + (v / 1e12).toFixed(2) + "T" : "$" + (v / 1e9).toFixed(1) + "B");

let DATA = null, sortKey = "rank", sortDir = 1, charts = [], selected = null;

// ---------------------------------------------------------------- loading
async function loadScreener() {
  const res = await fetch("/api/screener");
  const j = await res.json();
  if (res.status === 202 || j.status === "building") {
    $("#regime").textContent = "Building the S&P 500 screen for the first time: " + (j.job?.message || "") + " (about a minute)";
    setTimeout(loadScreener, 3000);
    return;
  }
  DATA = j;
  renderRegime(j.regime);
  const sectors = [...new Set(j.stocks.map((s) => s.sector))].sort();
  $("#sector").innerHTML = '<option value="">All sectors</option>' + sectors.map((s) => `<option>${esc(s)}</option>`).join("");
  renderCards();
  renderTable();
  const hash = decodeURIComponent(location.hash.slice(1)).toUpperCase();
  if (hash && j.stocks.some((x) => x.symbol === hash)) showDetail(hash);
  if (j.job?.running) watchJob();
  else $("#asof").innerHTML = `Prices as of ${esc(j.as_of)} · updated ${esc(j.generated_at.replace("T", " "))}`;
  const src = j.sources || {};
  $("#sources").innerHTML = `Data: prices from <b>${esc(src.prices)}</b> · financials from <b>${esc(src.fundamentals)}</b> · index members from ${esc(src.constituents)}.
    Not financial advice.`;
}

let watching = false;
function watchJob() {
  if (watching) return; watching = true;
  $("#refresh").disabled = true;
  const tick = async () => {
    const st = await (await fetch("/api/status")).json();
    $("#asof").innerHTML = `<span class="live">● Fetching latest data: ${esc(st.message)}</span> (showing previous results until done)`;
    if (st.running) return setTimeout(tick, 2000);
    watching = false; $("#refresh").disabled = false; btLoaded = false;
    if (st.error) $("#asof").textContent = "Refresh failed: " + st.error;
    else { await loadScreener(); if (selected) showDetail(selected); if (!$("#tab-backtest").hidden) loadBacktest(); }
  };
  tick();
}

function renderRegime(r) {
  const cls = { "RISK-ON": "on", CAUTION: "caution", "RISK-OFF": "off" }[r.state];
  const idx = Object.entries(r.indexes).map(([k, v]) =>
    `<span class="idx"><b>${k}</b> ${num(v.close, 2)} · ${v.golden ? "golden cross" : "death cross"} · ${pct(v.pct_vs_200)} vs 200-day · RSI ${num(v.rsi14, 0)}</span>`).join("");
  $("#regime").className = "regime " + cls;
  const below = Object.entries(r.indexes).filter(([, v]) => !v.above200).map(([k]) => k);
  const plain = {
    "RISK-ON": below.length
      ? `The market's long-term trend is still up, so buying is allowed. But ${below.join(" and ")} ${below.length > 1 ? "have" : "has"} dropped below the 200-day average. If ${below.length > 1 ? "they stay" : "it stays"} there, a death cross may follow. Be selective; half size is reasonable.`
      : "The market's long-term trend is up and prices are above their 200-day averages. Conditions favour buying good stocks on dips.",
    CAUTION: "The two indexes disagree about the trend. Buy only the best candidates, at half size.",
    "RISK-OFF": "The market's long-term trend is down. Historically, most big crashes happened in this state. Hold cash for new money and let existing positions' risk lines do their job.",
  }[r.state];
  $("#regime").innerHTML = `<span class="state">${r.state}</span><span>${esc(r.guidance)}</span>
    <span class="plain"><b>In plain English:</b> ${esc(plain)} <a href="#" class="learn" data-goto="g-banner">What do these terms mean? →</a></span>${idx}`;
}

function renderCards() {
  const st = DATA.stocks, n = (f) => st.filter(f).length;
  const cards = [
    ["BUY", n((s) => s.action === "BUY"), "Candidate in a buy zone now", { action: "BUY" }, "up"],
    ["STARTER", n((s) => s.action === "STARTER"), "⅓ position, add on pullback", { action: "STARTER" }, "accent"],
    ["WATCHLIST", n((s) => s.action === "WATCHLIST"), "Good stock, wrong timing", { action: "WATCHLIST" }, "warn"],
    ["Undervalued", n((s) => s.undervalued), "Value ≥ 70 & Quality ≥ 50", { uv: true }, "up"],
    ["Uptrend", n((s) => s.trend === "UP"), "of 503 above rising 200-day", null, ""],
    ["Downtrend", n((s) => s.trend === "DOWN"), "below falling 200-day", null, "down"],
  ];
  $("#cards").innerHTML = cards.map(([t, v, sub, f, c], i) =>
    `<div class="card ${f ? "click" : ""} c-${c}" data-i="${i}"><span>${t}</span><b>${v}</b><small>${sub}</small></div>`).join("");
  $("#cards").onclick = (e) => {
    const el = e.target.closest(".card"); if (!el) return;
    const f = cards[+el.dataset.i][3]; if (!f) return;
    $("#action").value = f.action || ""; $("#uv").checked = !!f.uv; renderTable();
  };
}

// ---------------------------------------------------------------- table
function filtered() {
  const q = $("#q").value.trim().toLowerCase(), sec = $("#sector").value, act = $("#action").value, uv = $("#uv").checked;
  return DATA.stocks.filter((s) =>
    (!q || s.symbol.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)) &&
    (!sec || s.sector === sec) &&
    (!act || (act === "any" ? s.action : s.action === act)) &&
    (!uv || s.undervalued));
}

function renderTable() {
  const rows = filtered().sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    if (x == null) return 1; if (y == null) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
  });
  $("#count").textContent = `${rows.length} stocks`;
  $("#tbl tbody").innerHTML = rows.map((s) => `
    <tr data-s="${esc(s.symbol)}" class="${s.symbol === selected ? "sel" : ""}">
      <td>${s.rank}</td><td><b>${esc(s.symbol)}</b>${s.filing_stale ? ' <span class="stale" title="Latest SEC financials are over 5 months old">old filing</span>' : ""}</td><td class="sector">${esc(s.sector)}</td>
      <td><b>${num(s.composite, 0)}</b></td>
      <td class="${s.undervalued ? "uv" : ""}">${num(s.value, 0)}</td><td>${num(s.quality, 0)}</td>
      <td>${num(s.growth, 0)}</td><td>${num(s.momentum, 0)}</td>
      <td>${num(s.pe, 1)}</td><td>${pct(s.fcf_yield)}</td><td>${num(s.rsi14, 0)}</td>
      <td class="s-${esc((s.signal || "").replace(" ", ""))}">${esc(s.signal)}</td>
      <td>${s.action ? `<span class="pill p-${esc(s.action)}">${esc(s.action)}</span>` : ""}</td>
    </tr>`).join("");
}

$("#tbl thead").addEventListener("click", (e) => {
  const k = e.target.dataset.k; if (!k) return;
  sortDir = sortKey === k ? -sortDir : (["rank", "symbol", "sector", "pe", "signal", "action"].includes(k) ? 1 : -1);
  sortKey = k; renderTable();
});
$("#tbl tbody").addEventListener("click", (e) => {
  const tr = e.target.closest("tr"); if (tr) showDetail(tr.dataset.s);
});
["#q", "#sector", "#action", "#uv"].forEach((id) => $(id).addEventListener("input", renderTable));

// ---------------------------------------------------------------- detail
function explain(s) {
  const out = [];
  if (s.undervalued) out.push(`Undervalued: value score ${num(s.value, 0)} with quality ${num(s.quality, 0)} (cheap <i>and</i> a good business).`);
  else if (s.value >= 70) out.push(`Cheap (value ${num(s.value, 0)}) but quality only ${num(s.quality, 0)}: possible value trap.`);
  else if (s.value < 30) out.push(`Expensive versus its sector (value ${num(s.value, 0)}).`);
  if (s.pe != null) out.push(`Trades at ${num(s.pe, 1)}× trailing earnings with a ${pct(s.fcf_yield)} free-cash-flow yield.`);
  else out.push("No P/E: the company lost money over the last 12 months (or SEC data is missing).");
  if (s.filing_stale) out.push(`<span class="stale">Old data</span> Latest financials in SEC's data are for the period ending ${esc(s.period_end || "unknown")}. Check the company's newest 10-Q before acting.`);
  out.push({
    "BUY ZONE": "Uptrend, pulled back to support, and MACD is turning up: the timing rule is satisfied.",
    PULLBACK: "Uptrend with a pullback in progress. Wait for the MACD histogram to turn up.",
    UPTREND: "Healthy uptrend, not pulled back. A starter position is OK in RISK-ON; add on a pullback.",
    EXTENDED: "Stretched (RSI ≥ 70 or 15%+ above the 50-day). Don't chase.",
    BASING: "Downtrend repairing: above the 50-day and MACD above signal. Watch for a golden cross.",
    DOWNTREND: "Below a falling 200-day SMA. Cheap stocks can get cheaper. Wait for the trend to turn.",
    NEUTRAL: "No clear trend signal.",
  }[s.signal] || "");
  if (s.risk_line) out.push(`Risk line (exit on a close below): $${num(s.risk_line, 2)} (${pct(s.risk_line / s.close - 1)}).`);
  return out;
}

async function showDetail(sym) {
  selected = sym; renderTable(); history.replaceState(null, "", "#" + sym);
  const s = DATA.stocks.find((x) => x.symbol === sym);
  const bar = (label, v) => `<span>${label}</span><div class="bar"><i style="width:${v ?? 0}%"></i></div><b>${num(v, 0)}</b>`;
  $("#detail").innerHTML = `
    <h2>${esc(s.symbol)} ${s.action ? `<span class="pill p-${esc(s.action)}">${esc(s.action)}</span>` : ""}</h2>
    <div class="muted">${esc(s.name)} · ${esc(s.industry)} · ${money(s.market_cap)}</div>
    <div class="bars">${bar("Score", s.composite)}${bar("Value", s.value)}${bar("Quality", s.quality)}${bar("Growth", s.growth)}${bar("Momentum", s.momentum)}</div>
    <ul class="why">${explain(s).map((t) => `<li>${t}</li>`).join("")}</ul>
    <div class="kv">
      <div><span>Price</span>$${num(s.close, 2)}</div><div><span>P/E (TTM)</span>${num(s.pe)}</div><div><span>FCF yield</span>${pct(s.fcf_yield)}</div>
      <div><span>ROE</span>${pct(s.roe)}</div><div><span>Op. margin</span>${pct(s.operating_margin)}</div><div><span>Debt/Equity</span>${num(s.debt_to_equity, 2)}×</div>
      <div><span>Rev growth</span>${pct(s.revenue_growth)}</div><div><span>EPS growth</span>${pct(s.earnings_growth)}</div><div><span>12-1m return</span>${pct(s.momentum_12_1)}</div>
      <div><span>RSI(14)</span>${num(s.rsi14, 0)}</div><div><span>vs 200-day</span>${pct(s.pct_vs_200)}</div><div><span>Financials through</span>${esc(s.period_end || "—")}</div>
    </div>
    <canvas id="c-price" height="190"></canvas><canvas id="c-rsi" height="70"></canvas><canvas id="c-macd" height="70"></canvas>`;
  const j = await (await fetch(`/api/stock/${encodeURIComponent(sym)}`)).json();
  if (selected !== sym) return;
  drawCharts(j);
}

function drawCharts(j) {
  charts.forEach((c) => c.destroy()); charts = [];
  const S = j.series, labels = j.dates;
  const base = { animation: false, responsive: true, interaction: { mode: "index", intersect: false },
    plugins: { legend: { labels: { color: "#8a93a0", boxWidth: 10 } } },
    scales: { x: { ticks: { color: "#8a93a0", maxTicksLimit: 6 }, grid: { color: "#262c35" } }, y: { ticks: { color: "#8a93a0" }, grid: { color: "#262c35" } } },
    elements: { point: { radius: 0 }, line: { borderWidth: 1.5 } } };
  const line = (label, data, color, extra = {}) => ({ label, data, borderColor: color, backgroundColor: color, ...extra });
  charts.push(new Chart($("#c-price"), { type: "line", options: base, data: { labels, datasets: [
    line("Close", S.Close, "#e6e9ee"), line("EMA 21", S.ema21, "#8a93a0", { borderDash: [3, 3] }),
    line("SMA 50", S.sma50, "#5b9cf0"), line("SMA 200", S.sma200, "#d9a43a")] } }));
  charts.push(new Chart($("#c-rsi"), { type: "line", options: { ...base, scales: { ...base.scales, y: { ...base.scales.y, min: 0, max: 100 } } }, data: { labels, datasets: [
    line("RSI 14", S.rsi14, "#b48ef0"), line("70", labels.map(() => 70), "#e0565b55", { borderDash: [4, 4] }),
    line("45", labels.map(() => 45), "#2fb47c55", { borderDash: [4, 4] })] } }));
  charts.push(new Chart($("#c-macd"), { type: "bar", options: base, data: { labels, datasets: [
    { type: "bar", label: "Histogram", data: S.macd_hist, backgroundColor: S.macd_hist.map((v) => (v >= 0 ? "#2fb47c88" : "#e0565b88")) },
    { type: "line", ...line("MACD", S.macd, "#5b9cf0") }, { type: "line", ...line("Signal", S.macd_signal, "#d9a43a") }] } }));
}

// ---------------------------------------------------------------- backtest tab
let btLoaded = false;
async function loadBacktest() {
  if (btLoaded) return; btLoaded = true;
  const r = await (await fetch("/api/backtest")).json();
  $("#bt").innerHTML = Object.entries(r).map(([sym, v]) => {
    const rows = Object.entries(v.strategies);
    const best = rows.reduce((a, b) => (b[1].sharpe > a[1].sharpe ? b : a))[0];
    return `<h3>${sym} <span class="muted">${v.start} → ${v.end}</span></h3>
      <table><thead><tr><th>Strategy</th><th>CAGR</th><th>Max drawdown</th><th>Sharpe</th><th>Volatility</th><th>Time invested</th><th>Trades</th><th>$10k becomes</th></tr></thead><tbody>
      ${rows.map(([n, m]) => `<tr class="${n === best ? "best" : ""}"><td>${esc(n)}</td><td>${pct(m.cagr)}</td><td>${pct(m.max_drawdown)}</td><td>${num(m.sharpe, 2)}</td>
        <td>${pct(m.vol)}</td><td>${pct(m.time_invested, 0)}</td><td>${m.trades}</td><td>$${Math.round(m.growth_of_10k).toLocaleString()}</td></tr>`).join("")}
      </tbody></table>`;
  }).join("") + `<p class="note">Signals are computed on the close and traded the next day. Cash earns the 13-week T-bill rate, and each switch costs 5 bps. Dividends are included.
    Highlighted = best Sharpe. Only the price-based timing rules are tested: free data has no point-in-time fundamentals, so testing the value score on past data would be look-ahead biased. Past results don't guarantee future ones.</p>`;
}

// ---------------------------------------------------------------- tabs + refresh
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  ["screen", "congress", "backtest", "rules"].forEach((t) => ($("#tab-" + t).hidden = t !== b.dataset.tab));
  if (b.dataset.tab === "backtest") loadBacktest();
  if (b.dataset.tab === "congress") loadCongress();
}));
function openTab(name) { document.querySelector(`.tabs button[data-tab="${name}"]`).click(); }
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-goto]"); if (!a) return;
  e.preventDefault(); openTab("rules");
  document.getElementById(a.dataset.goto)?.scrollIntoView({ behavior: "smooth" });
});

// ---------------------------------------------------------------- politician trades
let CG = null, cgMember = "";
const usd = (v) => (v == null ? "—" : (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)).toLocaleString());
const range = (lo, hi) => (lo === hi ? `Over $${(lo / 1e3).toLocaleString()}k` : `$${Math.round(lo / 1e3).toLocaleString()}k–$${Math.round(hi / 1e3).toLocaleString()}k`);
const party = (p) => (p ? `<span class="party p${esc(p)}">${esc(p)}</span>` : "");
const signed = (v) => (v == null ? "—" : `<span class="${v >= 0 ? "up" : "down"}">${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%</span>`);

async function loadCongress() {
  const res = await fetch("/api/congress");
  const j = await res.json();
  if (res.status === 202) {
    $("#cg-status").innerHTML = `<span class="live">● Building the politician trade database from official House filings: ${esc(j.job?.message || "")}</span> (first run takes a few minutes)`;
    setTimeout(() => { if (!$("#tab-congress").hidden) loadCongress(); }, 3000);
    return;
  }
  CG = j;
  const c = j.coverage;
  $("#cg-cov").textContent = `· ${c.members} members · ${c.trades.toLocaleString()} trades filed ${c.filings_from} → ${c.filings_to}`;
  $("#cg-status").innerHTML = j.job?.running ? `<span class="live">● Updating: ${esc(j.job.message)}</span>` : `Updated ${esc(j.generated_at.replace("T", " "))} · prices as of ${esc(j.prices_as_of)}`;
  $("#cg-board tbody").innerHTML = j.leaderboard.map((b, i) => `
    <tr data-m="${esc(b.member)}" class="${b.member === cgMember ? "sel" : ""}">
      <td>${i + 1}</td><td><b>${esc(b.member)}</b></td><td>${party(b.party)}</td><td>${esc(b.state_dst)}</td>
      <td><b class="${b.est_gain >= 0 ? "up" : "down"}">${usd(b.est_gain)}</b></td><td>${signed(b.return)}</td><td>${signed(b.excess_vs_spy)}</td>
      <td>${pct(b.beat_spy_rate, 0)}</td><td>${b.buys}</td><td>${usd(b.est_bought)}</td>
      <td>${b.best_tickers.map(esc).join(", ")}</td><td>${esc(b.last_filed)}</td></tr>`).join("");
  renderCongressTrades();
  if (j.job?.running) setTimeout(() => { if (!$("#tab-congress").hidden) loadCongress(); }, 4000);
}

function renderCongressTrades() {
  if (!CG) return;
  const q = $("#cg-q").value.trim().toLowerCase(), ty = $("#cg-type").value, pa = $("#cg-party").value;
  const sp = $("#cg-sp").checked, big = $("#cg-big").checked;
  const rows = CG.recent.filter((t) =>
    (!cgMember || t.member === cgMember) &&
    (!q || t.member.toLowerCase().includes(q) || t.ticker.toLowerCase() === q || (t.asset || "").toLowerCase().includes(q)) &&
    (!ty || t.type.startsWith(ty)) && (!pa || t.party === pa) && (!sp || t.sp500) && (!big || t.amount_low >= 50001));
  $("#cg-count").innerHTML = `${rows.length} trades` + (cgMember ? ` by <b>${esc(cgMember)}</b> <a href="#" id="cg-clear">show all</a>` : "");
  $("#cg-recent tbody").innerHTML = rows.slice(0, 250).map((t) => `
    <tr><td>${esc(t.filed)}</td><td>${esc(t.tx_date)}</td><td class="${t.delay_days > 45 ? "down" : ""}">${t.delay_days}d</td>
      <td>${esc(t.member)} ${party(t.party)}</td>
      <td><span class="pill ${t.type === "Buy" ? "p-BUY" : t.type.startsWith("Sell") ? "p-SELL" : ""}">${esc(t.type)}</span></td>
      <td><b>${esc(t.ticker)}</b>${t.sp500 ? ' <span class="sp">S&amp;P</span>' : ""}</td>
      <td class="asset" title="${esc(t.asset)}">${esc(t.asset)}${t.asset_type !== "Stock" ? ` <span class="muted">(${esc(t.asset_type)})</span>` : ""}</td>
      <td>${esc(t.owner)}</td><td>${range(t.amount_low, t.amount_high)}</td><td>${signed(t.return_since)}</td>
      <td><a href="${esc(t.url)}" target="_blank" rel="noopener">PDF</a></td></tr>`).join("");
}
$("#cg-board tbody").addEventListener("click", (e) => {
  const tr = e.target.closest("tr"); if (!tr) return;
  cgMember = cgMember === tr.dataset.m ? "" : tr.dataset.m;
  document.querySelectorAll("#cg-board tr").forEach((r) => r.classList.toggle("sel", r.dataset.m === cgMember));
  renderCongressTrades();
  $("#cg-recent").scrollIntoView({ behavior: "smooth", block: "start" });
});
$("#cg-count").addEventListener("click", (e) => {
  if (e.target.id !== "cg-clear") return;
  e.preventDefault(); cgMember = ""; document.querySelectorAll("#cg-board tr").forEach((r) => r.classList.remove("sel")); renderCongressTrades();
});
["#cg-q", "#cg-type", "#cg-party", "#cg-sp", "#cg-big"].forEach((id) => $(id).addEventListener("input", renderCongressTrades));
if (location.hash === "#congress") openTab("congress");

$("#refresh").addEventListener("click", async () => {
  await fetch("/api/refresh", { method: "POST" });
  watchJob();
});

loadScreener();
if (location.hash === "#guide") openTab("rules");
