(() => {
  const data = JSON.parse(document.getElementById('qc-data').textContent);
  const colors = ['#315fc5', '#188778', '#e59a32', '#8758c7', '#cd5964', '#8c9aad'];
  const currency = new Intl.NumberFormat('vi-VN');
  const axis = new Intl.NumberFormat('vi-VN', { notation: 'compact' });
  const canvas = document.getElementById('revenue');
  const buttons = document.querySelectorAll('[data-period]');
  const empty = document.getElementById('empty-revenue');
  let chart;

  function show(period) {
    const byDay = period === 'daily';
    const values = data[period];
    const labels = values.map((_, i) => byDay ? i + 1 : 'T' + (i + 1));
    for (const b of buttons) {
      const active = b.dataset.period === period;
      b.setAttribute('aria-pressed', String(active));
      document.getElementById(b.dataset.period).hidden = !active;
    }
    if (chart) chart.destroy();
    empty.hidden = values.some(v => v > 0);
    canvas.parentElement.hidden = !empty.hidden;
    if (!empty.hidden) return;
    canvas.setAttribute('aria-label', byDay ? 'Doanh thu từng ngày tháng ' + data.month : 'Doanh thu từng tháng năm ' + data.year);
    chart = new Chart(canvas, {
      type: 'bar',
      data: { labels, datasets: [{ data: values, backgroundColor: colors[0], borderRadius: 4, maxBarThickness: 36 }] },
      options: {
        maintainAspectRatio: false, animation: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            title: items => (byDay ? 'Ngày ' + items[0].label + '/' + data.month : 'Tháng ' + (items[0].dataIndex + 1)) + '/' + data.year,
            label: item => ' ' + currency.format(item.raw) + ' ₫'
          }}
        },
        scales: {
          x: { grid: { display: false }, ticks: { maxRotation: 0 } },
          y: { beginAtZero: true, grid: { color: '#ecf0f5' }, ticks: { maxTicksLimit: 7, callback: v => axis.format(v) } }
        }
      }
    });
  }
  buttons.forEach(b => b.addEventListener('click', () => show(b.dataset.period)));
  show('daily');
  const donut = document.getElementById('products');
  if (!donut) return;
  document.querySelectorAll('.qc-legend i').forEach((dot, i) => dot.style.backgroundColor = colors[i]);
  new Chart(donut, {
    type: 'doughnut',
    data: { labels: data.top.map(row => row[0]), datasets: [{ data: data.top.map(row => row[1]), backgroundColor: colors }] },
    options: { cutout: '73%', maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } } }
  });
})();
