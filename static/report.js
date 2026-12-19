const series = window.REPORT_SERIES || [];

function setupCanvas(canvas) {
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(rect.width * ratio));
  canvas.height = Math.max(1, Math.round(rect.height * ratio));
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  return ctx;
}

function canvasSize(canvas) {
  return { width: canvas.getBoundingClientRect().width, height: canvas.getBoundingClientRect().height };
}

function formatDate(iso) {
  const date = new Date(`${iso}T12:00:00`);
  return date.toLocaleDateString('it-IT', {
    day: '2-digit',
    month: '2-digit'
  });
}

function drawGrid(ctx, width, height, left, top, chartWidth, chartHeight, maxValue) {
  ctx.strokeStyle = '#e3ddd5';
  ctx.fillStyle = '#666';
  ctx.font = '11px system-ui, sans-serif';
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';

  for (let i = 0; i <= 4; i++) {
    const y = top + chartHeight - (chartHeight * i / 4);
    const value = Math.round(maxValue * i / 4);
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(left + chartWidth, y);
    ctx.stroke();
    ctx.fillText(String(value), left - 6, y);
  }
}

function drawStackedBars() {
  const canvas = document.getElementById('consumi-chart');
  const ctx = setupCanvas(canvas);
  if (!ctx || series.length === 0) return;
  const { width, height } = canvasSize(canvas);
  const left = 34;
  const top = 12;
  const bottom = 28;
  const chartWidth = width - left - 8;
  const chartHeight = height - top - bottom;
  const maxValue = Math.max(1, ...series.map(row => row.total));

  drawGrid(ctx, width, height, left, top, chartWidth, chartHeight, maxValue);

  const slot = chartWidth / series.length;
  const barWidth = Math.max(4, Math.min(28, slot * 0.62));

  ctx.textAlign = 'center';
  ctx.textBaseline = 'top';
  ctx.fillStyle = '#666';
  ctx.font = '10px system-ui, sans-serif';

  series.forEach((row, index) => {
    const x = left + slot * index + (slot - barWidth) / 2;
    const normalHeight = chartHeight * row.normal / maxValue;
    const decafHeight = chartHeight * row.decaf / maxValue;

    if (decafHeight > 0) {
      ctx.fillStyle = '#1e6fb8';
      ctx.fillRect(x, top + chartHeight - decafHeight - normalHeight, barWidth, decafHeight);
    }
    if (normalHeight > 0) {
      ctx.fillStyle = '#7b4a24';
      ctx.fillRect(x, top + chartHeight - normalHeight, barWidth, normalHeight);
    }

    if (series.length <= 10 || index % 2 === 0) {
      ctx.fillStyle = '#666';
      ctx.fillText(formatDate(row.date), left + slot * (index + 0.5), top + chartHeight + 8);
    }
  });

  ctx.textAlign = 'left';
  ctx.fillStyle = '#7b4a24';
  ctx.fillRect(left, 2, 8, 8);
  ctx.fillStyle = '#666';
  ctx.fillText('Normale', left + 12, 6);
  ctx.fillStyle = '#1e6fb8';
  ctx.fillRect(left + 72, 2, 8, 8);
  ctx.fillStyle = '#666';
  ctx.fillText('Dek', left + 84, 6);
}

function drawDoughnut() {
  const canvas = document.getElementById('tipologia-chart');
  const ctx = setupCanvas(canvas);
  if (!ctx) return;
  const { width, height } = canvasSize(canvas);
  const normal = series.reduce((sum, row) => sum + row.normal, 0);
  const decaf = series.reduce((sum, row) => sum + row.decaf, 0);
  const total = normal + decaf;
  if (total === 0) {
    ctx.fillStyle = '#666';
    ctx.font = '14px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('Nessun consumo nel periodo', width / 2, height / 2);
    return;
  }

  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width, height) * 0.34;
  let angle = -Math.PI / 2;
  const slices = [
    { value: normal, color: '#7b4a24', label: `Normale ${normal}` },
    { value: decaf, color: '#1e6fb8', label: `Dek ${decaf}` }
  ];

  slices.forEach(slice => {
    const end = angle + (slice.value / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, radius, angle, end);
    ctx.closePath();
    ctx.fillStyle = slice.color;
    ctx.fill();
    angle = end;
  });

  ctx.beginPath();
  ctx.arc(cx, cy, radius * 0.55, 0, Math.PI * 2);
  ctx.fillStyle = '#f6f3ee';
  ctx.fill();

  ctx.fillStyle = '#333';
  ctx.font = '800 20px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(String(total), cx, cy);
  ctx.font = '11px system-ui, sans-serif';
  ctx.fillStyle = '#666';
  ctx.fillText('totali', cx, cy + 18);

  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  ctx.font = '11px system-ui, sans-serif';
  ctx.fillStyle = '#7b4a24';
  ctx.fillText(slices[0].label, cx - 45, height - 4);
  ctx.fillStyle = '#1e6fb8';
  ctx.fillText(slices[1].label, cx + 45, height - 4);
}

function drawTokensLine() {
  const canvas = document.getElementById('gettoni-chart');
  const ctx = setupCanvas(canvas);
  if (!ctx || series.length === 0) return;
  const { width, height } = canvasSize(canvas);
  const left = 34;
  const top = 12;
  const bottom = 28;
  const chartWidth = width - left - 8;
  const chartHeight = height - top - bottom;
  const maxValue = Math.max(1, ...series.map(row => row.granted));

  drawGrid(ctx, width, height, left, top, chartWidth, chartHeight, maxValue);

  if (series.length === 1) {
    ctx.beginPath();
    ctx.arc(left + chartWidth / 2, top + chartHeight - chartHeight * series[0].granted / maxValue, 4, 0, Math.PI * 2);
    ctx.fillStyle = '#1b7f3a';
    ctx.fill();
  } else {
    ctx.beginPath();
    ctx.strokeStyle = '#1b7f3a';
    ctx.lineWidth = 2.5;
    series.forEach((row, index) => {
      const x = left + chartWidth * index / (series.length - 1);
      const y = top + chartHeight - chartHeight * row.granted / maxValue;
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.fillStyle = '#1b7f3a';
    series.forEach((row, index) => {
      const x = left + chartWidth * index / (series.length - 1);
      const y = top + chartHeight - chartHeight * row.granted / maxValue;
      ctx.beginPath();
      ctx.arc(x, y, 3, 0, Math.PI * 2);
      ctx.fill();
    });
  }

  ctx.fillStyle = '#666';
  ctx.font = '10px system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'top';
  series.forEach((row, index) => {
    if (series.length <= 10 || index % 2 === 0) {
      const x = series.length === 1
        ? left + chartWidth / 2
        : left + chartWidth * index / (series.length - 1);
      ctx.fillText(formatDate(row.date), x, top + chartHeight + 8);
    }
  });
}

function drawCharts() {
  drawStackedBars();
  drawDoughnut();
  drawTokensLine();
}

drawCharts();
window.addEventListener('resize', () => {
  window.requestAnimationFrame(drawCharts);
});
