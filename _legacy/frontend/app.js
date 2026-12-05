const chartEl = document.getElementById('chart');
const tickerInput = document.getElementById('ticker');
const startBtn = document.getElementById('start');
const statusEl = document.getElementById('status');
const recEl = document.getElementById('recommendation');
const latestEl = document.getElementById('latest');
let chart;

function formatNumber(n){ return (Math.round(n*100)/100).toLocaleString(); }

async function fetchQuote(ticker){
  statusEl.innerText = 'fetching...';
  try{
    const res = await fetch(`/api/quote?ticker=${encodeURIComponent(ticker)}&interval=1m&period=2d`);
    const j = await res.json();
    statusEl.innerText = '';
    return j;
  }catch(e){
    statusEl.innerText = 'error: ' + e.message;
    return null;
  }
}

function updateRecommendation(signal, meta){
  recEl.className = 'rec ' + (signal || 'hold');
  recEl.innerText = (signal || 'hold').toUpperCase() + '\n' + JSON.stringify(meta);
}

async function fetchHistoryAndBuild(ticker){
  const res = await fetch(`/api/history?ticker=${encodeURIComponent(ticker)}&interval=1m&period=5d`);
  const j = await res.json();
  if(j.error) { statusEl.innerText = j.error; return; }
  const data = j.data;
  const labels = data.map(d => d.Datetime);
  const closes = data.map(d => d.Close);
  const opens = data.map(d => d.Open);
  const highs = data.map(d => d.High);
  const lows = data.map(d => d.Low);
  if(chart) chart.destroy();
  chart = new Chart(chartEl.getContext('2d'), {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: ticker + ' Close',
        data: closes,
        tension: 0.1,
      }]
    },
    options: { responsive: true, interaction: {mode:'index', intersect:false} }
  });
}

let polling = null;
startBtn.addEventListener('click', async ()=>{
  const t = tickerInput.value.trim().toUpperCase();
  if(!t) return;
  await fetchHistoryAndBuild(t);
  // fetch immediately and then poll
  const q = await fetchQuote(t);
  if(q){
    latestEl.innerText = JSON.stringify(q.latest, null, 2);
    updateRecommendation(q.signal, q.meta);
  }
  if(polling) clearInterval(polling);
  polling = setInterval(async ()=>{
    const q2 = await fetchQuote(t);
    if(q2 && q2.latest){
      latestEl.innerText = JSON.stringify(q2.latest, null, 2);
      updateRecommendation(q2.signal, q2.meta);
      // update chart by adding last close to dataset
      if(chart){
        const lastLabel = chart.data.labels[chart.data.labels.length-1];
        const newLabel = q2.latest && (q2.latest.name || new Date().toISOString());
        const newVal = q2.latest.Close;
        chart.data.labels.push(new Date().toLocaleTimeString());
        chart.data.datasets[0].data.push(newVal);
        if(chart.data.labels.length>500){
          chart.data.labels.shift();
          chart.data.datasets[0].data.shift();
        }
        chart.update('none');
      }
    }
  }, 10000);
});
