// Funciones compartidas por la página de inicio y las páginas de cada serie.
// Requiere que la página defina antes la constante P (datos de resumen del portal).
const S = P.series;
const COLORES = ['#0A3A82', '#49A6E9', '#B4590F', '#2E8B6E', '#7A4FB0', '#C2185B'];
const PERIODOS = {'6M': 183, '1A': 366, '2A': 731, '5A': 1827, '10A': 3653, 'Todo': 99999};
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const DIA = 864e5;

const fmtN = (v, d) => v == null || isNaN(v) ? '–' : v.toLocaleString('es-AR', {minimumFractionDigits: d, maximumFractionDigits: d});
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const urlSerie = id => `serie.html?id=${encodeURIComponent(id)}`;
const esTasa = m => m.tasa || m.unidad.toLowerCase().includes('pea');

function decimales(v, unidad) {
  const u = unidad.toLowerCase();
  if (u.startsWith('%') || u.includes('pea')) return 2;
  if (u.includes('puntos básicos') || Math.abs(v) >= 10000) return 0;
  return Math.abs(v) >= 1 ? 2 : 4;
}
// Valor formateado y unidad corta, para un número cualquiera de la serie
function formatear(v, m) {
  const ul = m.unidad.toLowerCase();
  if (v == null || isNaN(v)) return ['–', ''];
  if (ul.includes('millones de ars') && Math.abs(m.ultimo) >= 1e6) return [fmtN(v / 1e6, 2), 'billones de $'];
  if (ul.includes('millones de usd')) return [fmtN(v, 0), 'US$ M'];
  if (ul.includes('ars por usd')) return [fmtN(v, 2), '$/US$'];
  if (ul === 'ars') return [fmtN(v, 2), '$'];
  if (ul === 'usd') return [fmtN(v, v < 10 ? 3 : 2), 'US$'];
  if (ul === 'usd por 100 vn') return [fmtN(v, 2), 'US$ c/100 VN'];
  if (ul === 'ars por 100 vn') return [fmtN(v, 2), '$ c/100 VN'];
  if (ul.startsWith('puntos')) return [fmtN(v, ul.includes('usd') ? 1 : 0), ul.includes('usd') ? 'pts USD' : 'pts'];
  if (ul.includes('puntos básicos')) return [fmtN(v, 0), 'pb'];
  if (ul.startsWith('%') || ul.includes('pea')) return [fmtN(v, ul.includes('pea') ? 1 : 2), '%'];
  return [fmtN(v, decimales(v, m.unidad)), ''];
}
const valor = id => {
  const r = formatear(S[id].ultimo, S[id]);
  if (r[1] === 'billones de $') r[0] = fmtN(S[id].ultimo / 1e6, 1);
  return r;
};
function variacion(v, m) {
  if (v == null || isNaN(v)) return '–';
  const ul = m.unidad.toLowerCase();
  const suf = ul.includes('puntos básicos') ? ' pb' : (esTasa(m) ? ' pp' : '%');
  const dec = ul.includes('puntos básicos') ? 0 : 1;
  const r = Math.round(v * 10 ** dec) / 10 ** dec;  // evita "−0,0"
  return (r > 0 ? '+' : r < 0 ? '−' : '') + fmtN(Math.abs(r), dec) + suf;
}
function fechaTxt(f, frec) {
  if (!f) return '–';
  const [y, m, d] = f.split('-').map(Number);
  if (frec === 'M') return `${MESES[m - 1]} ${y}`;
  if (frec === 'T') return `${['I', 'II', 'III', 'IV'][Math.floor((m - 1) / 3)]} trim ${y}`;
  return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}/${y}`;
}
const FRECUENCIAS = {D: 'Diaria', M: 'Mensual', T: 'Trimestral'};

// ---------------------------------------------------------------- datos
const cacheSeries = {};
function cargarSerie(id) {
  if (!cacheSeries[id]) {
    cacheSeries[id] = fetch(`data/${id}.json`).then(r => r.json())
      .then(d => d.f.map((f, i) => ({x: Date.parse(f + 'T12:00:00'), f, y: d.v[i]})));
  }
  return cacheSeries[id];
}
// Valor de un año antes para cada punto (por posición en mensuales/trimestrales; por fecha en diarias)
function conAnterior(pts, m) {
  const lag = m.frecuencia === 'M' ? 12 : m.frecuencia === 'T' ? 4 : null;
  let j = 0;
  return pts.map((p, i) => {
    let ia = null;
    if (lag) { if (i >= lag) ia = pts[i - lag].y; }
    else {
      const obj = p.x - 365 * DIA;
      while (j < i && pts[j + 1].x <= obj) j++;
      if (pts[j].x <= obj && obj - pts[j].x < 10 * DIA) ia = pts[j].y;
    }
    return {...p, ant: i > 0 ? pts[i - 1].y : null, ia};
  });
}
const cambio = (a, b, tasa) => b == null || (!tasa && b === 0) ? null : (tasa ? a - b : (a / b - 1) * 100);

function transformar(pts, m, tr, desde) {
  if (tr === 'Nivel') return pts;
  if (tr === 'Base 100') {
    const base = pts.find(p => p.x >= desde);
    return base ? pts.map(p => ({...p, y: p.y / base.y * 100})) : pts;
  }
  const tasa = esTasa(m);
  return conAnterior(pts, m).filter(p => p.ia != null).map(p => ({...p, y: cambio(p.y, p.ia, tasa)})).filter(p => p.y != null);
}
function unidadDe(id, tr) {
  const m = S[id];
  if (tr === 'Base 100') return 'Base 100';
  if (tr === 'Interanual') return esTasa(m) ? 'pp' : '%';
  return m.unidad;
}

// ---------------------------------------------------------------- gráficos
// series: [{id, pts, color}]; devuelve el objeto Chart
function crearGrafico(canvas, series, {tr = 'Nivel', desde, barras = false, previo = null}) {
  if (previo) previo.destroy();
  const unidades = [...new Set(series.map(s => unidadDe(s.id, tr)))];
  const sets = series.map((s, k) => ({
    label: S[s.id].nombre, data: s.pts, borderColor: s.color || COLORES[k % COLORES.length],
    backgroundColor: s.color || COLORES[k % COLORES.length], borderWidth: barras ? 0 : 2, pointRadius: 0,
    pointHoverRadius: 4, tension: 0, unidad: unidadDe(s.id, tr), frec: S[s.id].frecuencia,
    yAxisID: unidades.length === 2 && unidadDe(s.id, tr) === unidades[1] ? 'y2' : 'y',
    barPercentage: 0.8, categoryPercentage: 0.9}));
  const minX = Math.min(...sets.map(d => d.data.length ? d.data[0].x : Infinity));
  const ejeY = (pos, u) => ({position: pos, grid: {color: pos === 'left' ? '#EEF1F5' : 'transparent'}, border: {display: false},
    ticks: {color: '#8C97AB', font: {size: 11}, callback: v => fmtN(v, Math.abs(v) >= 10 ? 0 : 1)},
    title: {display: true, text: u, color: '#8C97AB', font: {size: 11}}});
  const chart = new Chart(canvas, {
    type: barras ? 'bar' : 'line',
    data: {datasets: sets},
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, normalized: true,
      interaction: {mode: 'nearest', axis: 'x', intersect: false},
      plugins: {legend: {display: false},
        tooltip: {backgroundColor: '#0B1220', padding: 10, displayColors: sets.length > 1,
          callbacks: {title: it => { const d = new Date(it[0].parsed.x); return it[0].dataset.frec === 'M' ? `${MESES[d.getMonth()]} ${d.getFullYear()}` : d.toLocaleDateString('es-AR'); },
                      label: it => ` ${it.dataset.label}: ${fmtN(it.parsed.y, 2)} ${it.dataset.unidad === 'ARS por USD' ? '$/US$' : it.dataset.unidad}`}}},
      scales: {
        x: {type: 'linear', min: Math.max(desde, minX) - (barras ? 15 * DIA : 0), max: Date.now() + (barras ? 15 * DIA : 0),
            grid: {display: false}, border: {color: '#C9D2E0'},
            ticks: {color: '#8C97AB', font: {size: 11}, maxTicksLimit: 7, maxRotation: 0,
                    callback: v => { const d = new Date(v); return `${MESES[d.getMonth()]} ${String(d.getFullYear()).slice(2)}`; }}},
        y: ejeY('left', unidades[0]),
        ...(unidades.length === 2 ? {y2: ejeY('right', unidades[1])} : {})
      }
    }
  });
  chart.$unidades = unidades;
  return chart;
}

// ---------------------------------------------------------------- encabezado y buscador
function armarCabecera() {
  const NOM = {tc_mayorista: 'MAYORISTA', dolar_mep: 'MEP', dolar_ccl: 'CCL', dolar_blue: 'BLUE', riesgo_pais: 'RIESGO PAÍS', tamar: 'TAMAR'};
  const hora = (P.actualizado || '').split(' ')[1] || '';
  document.getElementById('cinta').innerHTML = (hora ? `<span class="hora">ACT. ${hora}</span>` : '') + P.ticker.map(id => {
    const m = S[id], [v] = valor(id), va = m.var_ant;
    const cls = id === 'riesgo_pais' ? (va > 0 ? 'baja' : 'sube') : 'sube';
    return `<a href="${urlSerie(id)}">${NOM[id] || m.nombre} <b>${v}${id === 'tamar' ? '%' : ''}</b> <span class="${cls}">${id === 'tamar' ? '' : variacion(va, m)}</span></a>`;
  }).join('');
  document.getElementById('lista-series').innerHTML = Object.entries(S).filter(([, m]) => !m.alt)
    .map(([id, m]) => `<option value="${esc(m.nombre)}">${esc(m.seccion)}</option>`).join('');
  document.querySelectorAll('[data-buscar]').forEach(inp => inp.addEventListener('change', ev => {
    const q = ev.target.value.trim().toLowerCase();
    const id = Object.keys(S).find(k => !S[k].alt && S[k].nombre.toLowerCase() === q) || Object.keys(S).find(k => !S[k].alt && S[k].nombre.toLowerCase().includes(q));
    if (id) location.href = urlSerie(id);
  }));
}

// Moneda elegida para acciones, CEDEARs y bonos en dólares (se recuerda en el navegador)
let MONEDA = 'USD';
try { MONEDA = localStorage.getItem('colter_moneda') || 'USD'; } catch (e) { /* sin almacenamiento */ }
function guardarMoneda(m) { MONEDA = m; try { localStorage.setItem('colter_moneda', m); } catch (e) { /* nada */ } }
const enMoneda = id => (S[id] && S[id].moneda && S[id].moneda !== MONEDA && S[id].par) ? S[id].par : id;
