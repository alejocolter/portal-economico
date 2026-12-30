// Funciones compartidas por la página de inicio y las páginas de cada serie.
// Requiere que la página defina antes la constante P (datos de resumen del portal).
const S = P.series;
// Últimos valores en vivo de esta sesión (menos de 15 minutos): se aplican antes de armar la página
try { const V = JSON.parse(localStorage.getItem('colter_vivo') || '{}');
  for (const [id, x] of Object.entries(V)) if (S[id] && Date.now() - x.t < 9e5 && x.t > Date.parse((P.generado || '').replace(' ', 'T') + '-03:00')) Object.assign(S[id], x.m); } catch (e) { /* nada */ }
// Estilo visual elegido (cálido por defecto o azul); cambia la paleta de los gráficos
const ESTILO = document.documentElement.dataset.estilo === 'azul' ? 'azul' : 'calido';
const COLORES = ESTILO === 'azul' ? ['#0A3A82', '#49A6E9', '#B4590F', '#2E8B6E', '#7A4FB0', '#C2185B']
  : ['#E8552D', '#0F5C6E', '#D69A1E', '#2F8F5B', '#6B4FA0', '#8C5A3C'];
const RGB_P = ESTILO === 'azul' ? '10,58,130' : '232,85,45', RGB_N = ESTILO === 'azul' ? '232,85,45' : '15,92,110';
const C_NEG = `rgb(${RGB_N})`;
if (window.Chart) Chart.defaults.font.family = "'Schibsted Grotesk', system-ui, sans-serif";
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
  if (ul === 'puntos porcentuales') return [fmtN(v, 2), 'pp'];
  if (ul === 'puntos' && m.seccion === 'Internacional') return [fmtN(v, Math.abs(m.ultimo) < 1000 ? 2 : 0), 'pts'];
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
    // Las especies de IOL que no están en el catálogo (mk_SIMBOLO) traen su historia diaria de IOL, vía la función de cotizaciones
    const url = /^mk_/.test(id) ? `${SUPA_URL}/functions/v1/cotizaciones?historia=${encodeURIComponent(id.slice(3))}` : `data/${id}.json`;
    cacheSeries[id] = fetch(url).then(r => r.ok ? r.json() : Promise.reject(r.status)).then(d => {
        if (!d.f || !d.f.length) throw new Error('sin historia');
        if (/^mk_/.test(id)) { const u = new Map(); d.f.forEach((f, i) => u.set(f, d.v[i])); d = {f: [...u.keys()], v: [...u.values()]}; }   // IOL a veces trae dos barras por día
        return d; })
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
  const sub = document.querySelector('.subnav div'), pag = location.pathname.split('/').pop();
  if (sub && !sub.querySelector('.der')) sub.insertAdjacentHTML('beforeend', `<span class="der"></span>` +
    [['lista.html', 'Mi lista'], ['calendario.html', 'Calendario'], ['glosario.html', 'Glosario']].map(([h, l]) => `<a href="${h}" class="${pag === h ? 'on' : ''}">${l}</a>`).join(''));
  const barra = document.querySelector('header.top .barra');
  if (barra && !document.getElementById('tema')) {
    const ses = sesionLocal(), nom = ses ? (ses.user.user_metadata?.full_name || ses.user.email || '?') : '';
    barra.insertAdjacentHTML('beforeend', `<a id="cuenta-btn" class="btn-cuenta${ses ? ' con' : ''}" href="cuenta.html" title="${ses ? 'Mi cuenta' : 'Ingresar'}" aria-label="${ses ? 'Mi cuenta' : 'Ingresar'}">${ses ? esc(nom.trim().charAt(0).toUpperCase()) : '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></svg><span>Ingresar</span>'}</a>`);
    if (ses) armarPanelCuenta(nom);
    barra.insertAdjacentHTML('beforeend', '<button id="estilo" class="btn-tema btn-estilo" type="button"></button><button id="tema" class="btn-tema" type="button" aria-label="Cambiar entre modo claro y oscuro"></button>');
    const be = document.getElementById('estilo'), otro = ESTILO === 'azul' ? 'cálido' : 'azul';
    be.innerHTML = '<i class="e1"></i><i class="e2"></i>'; be.title = `Cambiar al estilo ${otro}`; be.setAttribute('aria-label', `Cambiar al estilo ${otro}`);
    be.addEventListener('click', () => { try { localStorage.setItem('colter_estilo', ESTILO === 'azul' ? 'calido' : 'azul'); } catch (e) { /* nada */ } location.reload(); });
    const pintarTema = () => { const o = document.documentElement.dataset.tema === 'oscuro'; const b = document.getElementById('tema'); b.textContent = o ? '☀' : '☾'; b.title = o ? 'Modo claro' : 'Modo oscuro'; };
    document.getElementById('tema').addEventListener('click', () => {
      const t = document.documentElement.dataset.tema === 'oscuro' ? 'claro' : 'oscuro';
      document.documentElement.dataset.tema = t; try { localStorage.setItem('colter_tema', t); } catch (e) { /* nada */ } pintarTema();
    });
    pintarTema();
  }
  armarApp();
  const NOM = {tc_mayorista: 'Mayorista', dolar_mep: 'MEP', dolar_ccl: 'CCL', dolar_blue: 'Blue', riesgo_pais: 'Riesgo país', tamar: 'TAMAR'};
  const hora = (P.actualizado || '').split(' ')[1] || '';
  const cinta = document.getElementById('cinta');
  const pintarCinta = () => { if (cinta) cinta.innerHTML = (VIVO.hora ? `<span class="hora vivo" title="Riesgo país y mayorista: Ámbito · blue: DolarAPI · acciones, bonos, letras, MEP y CCL: IOL">● En vivo ${VIVO.hora} h</span>` : hora ? `<span class="hora">Actualizado ${hora} h</span>` : '') + P.ticker.map(id => {
    const m = S[id], [v] = valor(id), va = m.var_ant;
    const cls = id === 'riesgo_pais' ? (va > 0 ? 'baja' : 'sube') : 'sube';
    return `<a href="${urlSerie(id)}"${m.vivo ? ` title="En vivo · ${esc(m.vivo)}"` : ''}>${NOM[id] || m.nombre} <b>${v}${id === 'tamar' ? '%' : ''}</b> <span class="${cls}">${id === 'tamar' ? '' : variacion(va, m)}</span></a>`;
  }).join(''); };
  pintarCinta(); document.addEventListener('vivo', pintarCinta); enVivo();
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
// Serie en la moneda elegida. En dólar cable se parte de la serie en pesos y se convierte al CCL.
const enMoneda = id => { const mon = MONEDA === 'CCL' ? 'ARS' : MONEDA; return (S[id] && S[id].moneda && S[id].moneda !== mon && S[id].par) ? S[id].par : id; };

// Pestañas: cada sección de la página se muestra sola; el índice lateral (o la barra en el
// celular) funciona como lista de pestañas y la dirección (#seccion) permite volver y compartir.
function pestanas() {
  const secs = [...document.querySelectorAll('main section#hoy, main section.tema')];
  const ids = secs.map(s => s.id);
  const nombre = id => { const a = document.querySelector(`.indice a[data-sec="${id}"]`); return a ? a.textContent.replace(/^\d+\s·\s/, '') : id; };
  const pie = document.createElement('nav');
  pie.className = 'pie-pestana';
  pie.setAttribute('aria-label', 'Pestañas anterior y siguiente');
  document.querySelector('main').insertBefore(pie, document.getElementById('pie'));
  document.querySelectorAll('.indice a[data-sec]').forEach(a => a.setAttribute('href', '#' + a.dataset.sec));
  function mostrar(destino, desplazar) {
    let id = ids.includes(destino) ? destino : null, interno = null;
    if (!id && destino) { const el = document.getElementById(destino); const sec = el && el.closest('section#hoy, section.tema'); if (sec) { id = sec.id; interno = el; } }
    id = id || ids[0];
    secs.forEach(s => { s.hidden = s.id !== id; });
    document.querySelectorAll('.indice a[data-sec]').forEach(a => {
      const on = a.dataset.sec === id; a.classList.toggle('on', on);
      if (on) { a.setAttribute('aria-current', 'page'); if (window.innerWidth <= 960) { const c = document.getElementById('indice'); c.scrollTo({left: a.offsetLeft - c.clientWidth / 2 + a.clientWidth / 2}); } }
      else a.removeAttribute('aria-current');
    });
    const k = ids.indexOf(id), ant = ids[k - 1], sig = ids[k + 1];
    pie.innerHTML = `<span>${ant ? `<a href="#${ant}">← ${esc(nombre(ant))}</a>` : ''}</span>
      <a class="volver" href="index.html">Volver a la portada</a>
      <span>${sig ? `<a href="#${sig}">${esc(nombre(sig))} →</a>` : ''}</span>`;
    window.dispatchEvent(new Event('resize'));
    if (interno) setTimeout(() => interno.scrollIntoView(), 0); else if (desplazar !== null) setTimeout(() => window.scrollTo(0, 0), 0);
  }
  window.addEventListener('hashchange', () => mostrar(location.hash.slice(1), true));
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  mostrar(location.hash.slice(1), true);
}

// Mosaico de secciones para la pestaña Resumen
function mosaicoHTML(items) {
  return `<div class="mosaico">${items.map(it => `<a class="mos" href="#${it.id}">
    <div class="mos-cab"><span class="num">${it.num}</span><b>${esc(it.nombre)}</b></div>
    <div class="mos-desc">${esc(it.desc || '')}</div>
    <div class="mos-dato n">${it.dato || ''}</div></a>`).join('')}</div>`;
}

// ---------------------------------------------------------------- hitos en los gráficos
let HITOS_ON = false;
try { HITOS_ON = localStorage.getItem('colter_hitos') === '1'; } catch (e) { /* nada */ }
function guardarHitos(v) { HITOS_ON = v; try { localStorage.setItem('colter_hitos', v ? '1' : '0'); } catch (e) { /* nada */ } }
const COLOR_HITO = {politica: '#7A4FB0', cambiario: '#E8552D', deuda: '#2E8B6E', crisis: '#B4590F'};
const pluginHitos = {id: 'hitos', afterDatasetsDraw(ch) {
  if (!HITOS_ON || !P.hitos || !ch.scales.x || ch.scales.x.type !== 'linear') return;
  const {ctx, chartArea: a, scales: {x}} = ch; let ultX = -1e9;
  ctx.save(); ctx.font = "500 10px 'Schibsted Grotesk', sans-serif";
  for (const h of P.hitos) {
    const t = Date.parse(h.f + 'T12:00:00'); if (t < x.min || t > x.max) continue;
    const px = x.getPixelForValue(t), col = COLOR_HITO[h.k] || '#8C97AB';
    ctx.strokeStyle = col; ctx.globalAlpha = .7; ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
    if (px - ultX > 13) { ctx.globalAlpha = 1; ctx.fillStyle = col; ctx.save(); ctx.translate(px + 3, a.top + 4); ctx.rotate(Math.PI / 2);
      ctx.fillText(h.t.length > 28 ? h.t.slice(0, 27) + '…' : h.t, 0, 0); ctx.restore(); ultX = px; }
  }
  ctx.restore();
}};
if (window.Chart) Chart.register(pluginHitos);
const botonHitos = () => `<button class="b-hitos ${HITOS_ON ? 'on' : ''}" data-hitos title="Marcar cambios de gobierno, devaluaciones, cepos y acuerdos de deuda">Hitos</button>`;
document.addEventListener('click', ev => {
  if (!ev.target.closest('[data-hitos]')) return;
  guardarHitos(!HITOS_ON);
  document.querySelectorAll('[data-hitos]').forEach(b => b.classList.toggle('on', HITOS_ON));
  if (window.Chart) Object.values(Chart.instances).forEach(c => c.update('none'));
});

// ---------------------------------------------------------------- favoritos
// ---------------------------------------------------------------- cuentas de usuario (Supabase)
const SUPA_URL = 'https://mwweryeytekabnoomtht.supabase.co', SUPA_KEY = 'sb_publishable_gG1BzxZfwNOcOmDbHdGHIw__igV5JZG';
const SUPA_LS = 'sb-mwweryeytekabnoomtht-auth-token';
function sesionLocal() { try { const t = JSON.parse(localStorage.getItem(SUPA_LS) || 'null'); return t && t.user ? t : null; } catch (e) { return null; } }
let _supa;
function supa() {
  if (!_supa) _supa = new Promise((ok, mal) => {
    const crear = () => ok(window.supabase.createClient(SUPA_URL, SUPA_KEY, {auth: {persistSession: true, detectSessionInUrl: true, flowType: 'pkce'}}));
    if (window.supabase) return crear();
    const sc = document.createElement('script'); sc.src = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.js';
    sc.onload = crear; sc.onerror = mal; document.head.appendChild(sc);
  });
  return _supa;
}
// Favoritos guardados en la cuenta: se unen con los de este navegador
async function sincronizarFavoritos() {
  const ses = sesionLocal(); if (!ses) return;
  try {
    const sb = await supa(), uid = ses.user.id;
    const {data, error} = await sb.from('favoritos').select('serie_id').eq('user_id', uid); if (error) return;
    const rem = data.map(r => r.serie_id), loc = favoritos(), faltan = loc.filter(id => !rem.includes(id));
    if (faltan.length) await sb.from('favoritos').upsert(faltan.map(serie_id => ({user_id: uid, serie_id})));
    localStorage.setItem('colter_favs', JSON.stringify([...new Set([...loc, ...rem])].filter(id => S[id] || esMk(id)).slice(0, 100)));
  } catch (e) { /* sin conexión: queda lo local */ }
}
function registrarHistorial(tipo, valor) {
  const ses = sesionLocal(); if (!ses || !valor) return;
  supa().then(sb => sb.from('historial').insert({user_id: ses.user.id, tipo, valor: String(valor).slice(0, 200)})).catch(() => {});
}
function favoritos() { try { return JSON.parse(localStorage.getItem('colter_favs') || '[]').filter(id => S[id] || /^mk_/.test(id)); } catch (e) { return []; } }
function alternarFavorito(id) { const f = favoritos(), k = f.indexOf(id); if (k >= 0) f.splice(k, 1); else f.unshift(id);
  try { localStorage.setItem('colter_favs', JSON.stringify(f.slice(0, 100))); } catch (e) { /* nada */ }
  document.dispatchEvent(new CustomEvent('favoritos'));
  const ses = sesionLocal();
  if (ses) supa().then(sb => k < 0 ? sb.from('favoritos').upsert({user_id: ses.user.id, serie_id: id}) : sb.from('favoritos').delete().eq('user_id', ses.user.id).eq('serie_id', id)).catch(() => {});
  return k < 0; }

// ---------------------------------------------------------------- cartera del usuario (compartida por todas las páginas)
// Las cantidades y los costos dependen solo de los movimientos: se calculan en Mi cuenta (o en segundo plano) y se
// guardan en el navegador. El valor y la variación del día se recalculan con los precios de cada página, sin esperar al servidor.
const CLASES = {acc_: ['accion', 'Acción'], ced_: ['cedear', 'CEDEAR'], sob_: ['bono', 'Bono soberano'], cer_: ['bono', 'Bono CER'], on_: ['on', 'Obligación negociable']};
// Universo completo de acciones y CEDEARs que cotizan (IOL): los que no están en el catálogo del portal se cargan como mk_SIMBOLO.
// Se guarda en el navegador para valuar al instante y se renueva cada 10 minutos (cada minuto durante la rueda).
let UNIV = {};
try { const u = JSON.parse(localStorage.getItem('colter_univ') || 'null'); if (u && u.X) UNIV = u.X; if (u && u.v !== 2) localStorage.removeItem('colter_univ'); } catch (e) { /* nada */ }
function guardarUniverso(X) {
  const U = {};
  // Acciones y CEDEARs con nombre (se pueden cargar en el portfolio); del resto, precio y moneda para cotejar especies D y C
  // Las especies en pesos guardan el nombre (se pueden seguir y cargar en el portfolio); las D y C, solo precio y moneda
  for (const [k, v] of Object.entries(X)) U[k] = v.m === 'ARS' ? {p: v.p, v: v.v, n: v.n, m: v.m, k: v.k} : {p: v.p, v: v.v, m: v.m, k: v.k};
  if (!Object.keys(U).length) return;
  UNIV = U; try { localStorage.setItem('colter_univ', JSON.stringify({t: Date.now(), v: 2, X: U})); } catch (e) { /* nada */ }
}
async function cargarUniverso(forzar = false) {
  try { const u = JSON.parse(localStorage.getItem('colter_univ') || 'null'); if (!forzar && u && Date.now() - u.t < 6e5) return UNIV; } catch (e) { /* nada */ }
  try { const r = await fetch(SUPA_URL + '/functions/v1/cotizaciones'); if (r.ok) { const d = await r.json(); if (d.precios) { guardarUniverso(d.precios); document.dispatchEvent(new CustomEvent('cartera')); } } } catch (e) { /* nada */ }
  return UNIV;
}
// Efectivo del portfolio: dólares (en cuenta o billete) y pesos (en cuenta, plazo fijo o billete). Se valúan igual,
// pero se cargan y se muestran por separado.
const esUSD = id => id === 'USD' || id === 'USD_BILLETE';
const esARS = id => id === 'ARS' || id === 'ARS_BILLETE';
const esCaja = id => esUSD(id) || esARS(id);
const NOMBRE_CAJA = {USD: 'Dólares en cuenta', USD_BILLETE: 'Dólares billete', ARS: 'Pesos en cuenta', ARS_BILLETE: 'Pesos billete'};
const esMk = id => /^mk_/.test(id);
const kMk = id => (UNIV[id.slice(3)] || {}).k;
// Activos de BYMA (tienen especies en pesos, MEP y cable): los del catálogo de Finanzas y los del universo de IOL
const esByma = id => esMk(id) || /^(acc|ced|sob|cer|on|let)_/.test(id);
const esOnId = id => /^on_/.test(id) || (esMk(id) && kMk(id) === 'obligaciones_negociables');
// Moneda en que cotiza una serie: la que indica el catálogo o, si no, la de su unidad (USD por onza, USD…)
const monedaDe = id => { if (esMk(id)) return 'ARS'; const m = S[id]; return !m ? 'ARS' : m.moneda || (/^USD\b/.test(m.unidad || '') ? 'USD' : 'ARS'); };
// Especie real según la moneda en que se mira: pesos (AAPL, AL30, YMCXO), dólar MEP (AAPLD, AL30D, YMCXD) o cable (AAPLC, AL30C, YMCXC).
// Se coteja contra las especies que cotizan; si la variante no existe (por ejemplo un bono CER en dólares) devuelve null.
function especie(raiz, mon, on = false) {
  raiz = String(raiz || '').toUpperCase(); if (!raiz) return null;
  const hay = sym => !Object.keys(UNIV).length || !!UNIV[sym];   // sin lista todavía: se asume que existe
  if (mon === 'ARS') return on && hay(raiz + 'O') ? raiz + 'O' : raiz;
  const suf = mon === 'CCL' ? 'C' : 'D';
  // Algunas especies en pesos ya terminan en D (YPFD): la de dólares agrega otra D (YPFDD)
  return hay(raiz + suf) ? raiz + suf : null;
}
// Raíz (ticker sin la letra de la moneda) de una serie del portal o de un activo cargado
const raizDe = id => esMk(id) ? (esOnId(id) ? id.slice(3).replace(/O$/, '') : id.slice(3)) : ((S[id]?.nombre || '').match(/\(([A-Z0-9]+)\)\s*$/) || [])[1] || id.replace(/^[a-z]+_/, '').replace(/_(usd|ars)$/, '').toUpperCase();
// Ticker a mostrar para una serie según la moneda: si no hay especie en esa moneda, queda la raíz
const tickerEn = (id, mon) => (esByma(id) && especie(raizDe(id), mon, esOnId(id))) || raizDe(id);
// Precio real de la especie en dólares (D o C) si cotiza; si no, null
const precioEspecie = (id, mon) => { if (!esByma(id)) return null; const s = especie(raizDe(id), mon, esOnId(id)); return s && UNIV[s] && UNIV[s].m === 'USD' ? UNIV[s].p : null; };
const simMk = id => id.slice(3);
// Clases de IOL: acciones, cedears, bonos, obligaciones_negociables y letras
const KMK = {acciones: ['accion', 'Acción'], cedears: ['cedear', 'CEDEAR'], bonos: ['bono', 'Bono'], obligaciones_negociables: ['on', 'Obligación negociable'], letras: ['letra', 'Letra']};
const claseDe = id => esUSD(id) ? 'dolar' : esARS(id) ? 'efectivo' : esMk(id) ? (KMK[kMk(id)] || ['accion'])[0] : /^us_acc_/.test(id) ? 'accion'
  : (CLASES[Object.keys(CLASES).find(p => id.startsWith(p))] || ['otro'])[0];
// Bonos, ONs y letras cotizan cada 100 de valor nominal
const esBono = id => /^(sob_|cer_|on_)/.test(id) || (esMk(id) && ['bonos', 'obligaciones_negociables', 'letras'].includes(kMk(id)));
// Lo que se puede cargar en el portfolio: todo lo que se compra y se vende en un mercado
const esInvertible = id => (/^(acc_|ced_|sob_|cer_|on_)/.test(id) && !/_(usd|ars)$/.test(id)) || esMk(id) || /^(us_acc_|com_)/.test(id) || id === 'int_btc';
const baseInvertible = id => id.replace(/_(usd|ars)$/, '');
const tick = id => esMk(id) ? simMk(id) : (S[id]?.nombre.match(/\(([^)]+)\)\s*$/) || [])[1] || id.replace(/^[a-z]+_/, '');
const nombreLimpio = n => String(n || '').replace(/^Cedear\s+/i, '');
const nombreDe = id => esCaja(id) ? NOMBRE_CAJA[id] : esMk(id) ? `${simMk(id)} · ${nombreLimpio(UNIV[simMk(id)]?.n) || 'sin cotización'}` : `${tickDe(id)} · ${(S[id]?.nombre || id).replace(/\s*\([^)]*\)\s*$/, '')}`;
const MEP = () => S.dolar_mep.ultimo;
// Especie en dólares (D) de una acción o CEDEAR: PAMP → PAMPD, YPFD → YPFDD
const simD = sym => UNIV[sym + 'D'] ? sym + 'D' : null;
function precioActual(id) {
  if (esUSD(id)) return {ars: MEP(), usd: 1};
  if (esARS(id)) return {ars: 1, usd: 1 / MEP()};
  if (esMk(id)) { const x = UNIV[simMk(id)]; if (!x) return null; const f = esBono(id) ? 100 : 1; return {ars: x.p / f, usd: x.p / f / MEP()}; }   // bonos, ONs y letras: cada 100 VN
  const m = S[id]; if (!m) return null;
  const f = esBono(id) ? 100 : 1, par = esBono(id) && m.par && S[m.par] ? S[m.par].ultimo : null;
  const mon = monedaDe(id);
  const usd = mon === 'USD' ? m.ultimo : (par ?? m.ultimo / MEP());
  const ars = mon === 'USD' ? (par ?? m.ultimo * MEP()) : m.ultimo;
  return {ars: ars / f, usd: usd / f};
}
// Variación de la última rueda, medida en pesos y en dólares (MEP)
function varDia(id) {
  const dm = (S.dolar_mep.var && S.dolar_mep.var.dia) || 0, dc = (S.dolar_ccl.var && S.dolar_ccl.var.dia) || 0;
  const en = (a, b) => ((1 + a / 100) / (1 + b / 100) - 1) * 100, r = ars => ({ars, usd: en(ars, dm), ccl: en(ars, dc)});
  if (esARS(id)) return r(0);
  if (esUSD(id)) return {ars: dm, usd: 0, ccl: en(dm, dc)};
  if (esMk(id)) return r(UNIV[simMk(id)]?.v || 0);
  const m = S[id]; if (!m) return {ars: 0, usd: 0, ccl: 0};
  const d = (m.var && m.var.dia) || 0, par = m.par && S[m.par] && S[m.par].var ? S[m.par].var.dia : null;
  // Bonos en dólares: la variación en pesos es la de su especie en pesos (o el precio en dólares por el MEP)
  return monedaDe(id) === 'USD' ? r(par ?? ((1 + d / 100) * (1 + dm / 100) - 1) * 100) : r(d);
}
const enFecha = (pts, f) => { let v = null; for (const p of pts) { if (p.f > f) break; v = p.y; } return v ?? (pts[0] && pts[0].y); };
// Movimientos → posiciones (cantidad, costo en pesos, en dólares MEP del día de la compra y ajustado por inflación)
// Cupones y amortizaciones automáticos: para cada bono del catálogo con cronograma (S[id].pagos, cada 100 VN original),
// lo que cobró el usuario según cuántos nominales tenía antes de cada fecha de pago. Si ya cargó a mano un cobro de ese
// bono cerca de esa fecha, no se duplica.
const TIPOS_COBRO = ['dividendo', 'amortizacion', 'renta'];
function cobrosAutomaticos(MOV) {
  const hoy = new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10), out = [];
  for (const id of new Set(MOV.map(m => m.activo))) {
    const P = S[id] && S[id].pagos; if (!P || !P.length) continue;
    const mov = MOV.filter(m => m.activo === id && !m.auto);
    const manual = mov.filter(m => TIPOS_COBRO.includes(m.tipo)).map(m => Date.parse(m.fecha));
    for (const [f, int, am] of P) {
      if (f > hoy) break;
      const vn = mov.filter(m => m.fecha < f).reduce((t, m) => t + (m.tipo === 'compra' ? +m.cantidad : m.tipo === 'venta' ? -m.cantidad : 0), 0);
      if (vn <= 1e-9 || manual.some(t => Math.abs(t - Date.parse(f)) < 12 * 864e5)) continue;
      if (int > 0) out.push({activo: id, tipo: 'renta', cantidad: vn / 100 * int, moneda: 'USD', fecha: f, auto: true});
      if (am > 0) out.push({activo: id, tipo: 'amortizacion', cantidad: vn / 100 * am, moneda: 'USD', fecha: f, auto: true});
    }
  }
  return out;
}
// Próximos pagos de los bonos que tiene el usuario (en dólares, por la tenencia de hoy)
function proximosCobros(pos, dias = 120) {
  const hoy = new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10), lim = new Date(Date.now() + dias * 864e5).toISOString().slice(0, 10), out = [];
  for (const p of pos) { const P = S[p.id] && S[p.id].pagos; if (!P || p.cant <= 0) continue;
    const x = P.find(([f]) => f > hoy); if (x && x[0] <= lim) out.push({id: p.id, fecha: x[0], renta: p.cant / 100 * x[1], amort: p.cant / 100 * x[2]}); }
  return out.sort((a, b) => a.fecha.localeCompare(b.fecha));
}
function posicionesDe(MOV, mepPts, ipcPts, cclPts = []) {
  MOV = [...MOV, ...cobrosAutomaticos(MOV)].sort((a, b) => a.fecha < b.fecha ? -1 : a.fecha > b.fecha ? 1 : 0);
  const pos = {}; let cobradoArs = 0, realizadoArs = 0, cobradoAuto = 0;
  const ipcU = ipcPts.length ? ipcPts[ipcPts.length - 1].y : null;
  for (const m of MOV) {
    const id = m.activo, p = pos[id] ||= {id, cant: 0, costoArs: 0, costoUsd: 0, costoCcl: 0, costoReal: 0, cobArs: 0, cobUsd: 0, cobCcl: 0};
    const mep = enFecha(mepPts, m.fecha), ccl = cclPts.length ? enFecha(cclPts, m.fecha) : null;
    const ipcF = ipcPts.length ? enFecha(ipcPts, m.fecha.slice(0, 7) + '-01') : null, ajuste = ipcF && ipcU ? ipcU / ipcF : 1;
    // Bonos, ONs y letras: el precio es cada 100 nominales. La clase guardada en el movimiento sirve aunque todavía
    // no haya llegado la lista de IOL (sin ella no se sabe que mk_CS47O es una ON y el costo quedaba 100 veces más alto)
    const cant = +m.cantidad, f = esBono(id) || ['bono', 'on', 'letra'].includes(m.clase) ? 100 : 1, pr = m.precio == null ? null : +m.precio / f;
    // Precio en pesos de la operación: en pesos tal cual; en dólar MEP × MEP del día; en cable × CCL del día
    const prArs = pr == null ? (esUSD(id) ? mep : 1) : m.moneda === 'USD' ? pr * mep : m.moneda === 'CCL' ? pr * (ccl || mep) : pr;
    const prUsd = prArs / mep, prCcl = ccl ? prArs / ccl : prUsd;
    if (m.tipo === 'compra' || m.tipo === 'deposito') { p.cant += cant; p.costoArs += cant * prArs; p.costoUsd += cant * prUsd; p.costoCcl += cant * prCcl; p.costoReal += cant * prArs * ajuste; }
    else if (m.tipo === 'venta' || m.tipo === 'retiro') {
      const frac = p.cant ? Math.min(cant / p.cant, 1) : 0;
      realizadoArs += cant * prArs - p.costoArs * frac;
      p.costoArs *= 1 - frac; p.costoUsd *= 1 - frac; p.costoCcl *= 1 - frac; p.costoReal *= 1 - frac; p.cant -= cant;
    } else {   // renta, amortización, dividendo: suman al resultado del activo
      const v = cant * (m.moneda === 'USD' ? mep : m.moneda === 'CCL' ? (ccl || mep) : 1);
      cobradoArs += v; if (m.auto) cobradoAuto += v;
      p.cobArs += v; p.cobUsd += v / mep; p.cobCcl += v / (ccl || mep);
    }
  }
  return {pos: Object.values(pos).filter(p => Math.abs(p.cant) > 1e-9), cobradoArs, cobradoAuto, realizadoArs, n: MOV.filter(m => !m.auto).length};
}
// Posiciones → valor de hoy, resultado y variación del día
function valuarCartera(c) {
  if (c.pos.some(p => esMk(p.id) && !UNIV[simMk(p.id)]) && !valuarCartera.pide) { valuarCartera.pide = 1; cargarUniverso(true); }
  const filas = c.pos.map(p => {
    // Sin precio todavía (la lista de IOL no llegó): se valúa al costo para no mostrar −100% mientras carga
    const pa = precioActual(p.id) || {ars: p.cant ? p.costoArs / p.cant : 0, usd: p.cant ? p.costoUsd / p.cant : 0, sin: true}, d = pa.sin ? {ars: 0, usd: 0, ccl: 0} : varDia(p.id), valArs = p.cant * pa.ars, valUsd = valArs / MEP(), valCcl = valArs / S.dolar_ccl.ultimo;   // en dólares: al último MEP o CCL
    return {...p, costoCcl: p.costoCcl ?? p.costoUsd, pa, d, valArs, valUsd, valCcl, diaArs: valArs * d.ars / (100 + d.ars), diaUsd: valUsd * d.usd / (100 + d.usd), diaCcl: valCcl * d.ccl / (100 + d.ccl)};
  }).sort((a, b) => b.valArs - a.valArs);
  const T = {valArs: 0, valUsd: 0, valCcl: 0, costoArs: 0, costoUsd: 0, costoCcl: 0, costoReal: 0, diaArs: 0, diaUsd: 0, diaCcl: 0, cobArs: 0, cobUsd: 0, cobCcl: 0};
  filas.forEach(p => Object.keys(T).forEach(k => { T[k] += p[k] || 0; }));
  T.diaPct = T.valArs ? T.diaArs / (T.valArs - T.diaArs) * 100 : 0;
  T.diaPctUsd = T.valUsd ? T.diaUsd / (T.valUsd - T.diaUsd) * 100 : 0;
  T.diaPctCcl = T.valCcl ? T.diaCcl / (T.valCcl - T.diaCcl) * 100 : 0;
  // El resultado suma lo cobrado (cupones, amortizaciones y dividendos) de los activos que se tienen hoy
  T.resCcl = T.costoCcl ? ((T.valCcl + T.cobCcl) / T.costoCcl - 1) * 100 : null;
  T.resArs = T.costoArs ? ((T.valArs + T.cobArs) / T.costoArs - 1) * 100 : null;
  T.resUsd = T.costoUsd ? ((T.valUsd + T.cobUsd) / T.costoUsd - 1) * 100 : null;
  T.resReal = T.costoReal ? ((T.valArs + T.cobArs) / T.costoReal - 1) * 100 : null;
  T.cobradoArs = c.cobradoArs; T.cobradoAuto = c.cobradoAuto || 0; T.realizadoArs = c.realizadoArs;
  T.proximos = proximosCobros(filas);
  return {filas, T};
}
function carteraLocal() {
  const ses = sesionLocal(); if (!ses) return null;
  try { const c = JSON.parse(localStorage.getItem('colter_cartera') || 'null'); return c && c.uid === ses.user.id ? c : null; } catch (e) { return null; }
}
function guardarCartera(c) {
  const ses = sesionLocal(); if (!ses) return;
  try { localStorage.setItem('colter_cartera', JSON.stringify({...c, uid: ses.user.id, t: Date.now()})); } catch (e) { /* nada */ }
  document.dispatchEvent(new CustomEvent('cartera'));
}
async function refrescarCartera() {
  const ses = sesionLocal(); if (!ses) return null;
  try {
    const sb = await supa();
    const [{data, error}, mep, ipc, ccl] = await Promise.all([
      sb.from('movimientos').select('fecha,tipo,activo,clase,cantidad,precio,moneda,id').eq('user_id', ses.user.id).order('fecha').order('id'),
      cargarSerie('dolar_mep'), cargarSerie('ipc_nivel').catch(() => []), cargarSerie('dolar_ccl').catch(() => [])]);
    if (error) return null;
    if (data.some(m => esMk(m.activo))) await cargarUniverso();
    const c = posicionesDe(data, mep, ipc, ccl); guardarCartera(c); return c;
  } catch (e) { return null; }
}
const fmtPct = v => v == null || !isFinite(v) ? '–' : (v > 0.05 ? '+' : v < -0.05 ? '−' : '') + fmtN(Math.abs(v), 1) + '%';
const fmtMonto = (v, mon = '$') => v == null || !isFinite(v) ? '–' : `${v < 0 ? '−' : ''}${mon} ${fmtN(Math.abs(v), Math.abs(v) < 100 && mon === 'US$' ? 2 : 0)}`;
// Tarjeta chica del portfolio (inicio, panel de la cuenta)
function tarjetaCartera(c, {compacta = false} = {}) {
  if (!c || !c.pos.length) return `<a class="mi-cart vacia" href="cuenta.html#portfolio"><span class="mc-tit">Tu portfolio</span><span class="mc-vacio">Cargá tus inversiones y seguí cuánto valen y cuánto rinden, todos los días.</span><span class="mc-ir">Empezar →</span></a>`;
  const {filas, T} = valuarCartera(c), cl = v => v > 0.05 ? 'bien' : v < -0.05 ? 'mal' : '';
  return `<a class="mi-cart" href="cuenta.html#portfolio">
    <span class="mc-tit">Tu portfolio</span>
    <span class="mc-val">${fmtMonto(T.valArs)}</span><span class="mc-usd">${fmtMonto(T.valUsd, 'US$')}</span>
    <span class="mc-fila"><span>Última rueda</span><b class="${cl(T.diaPct)}">${fmtPct(T.diaPct)}</b><small>${fmtMonto(T.diaArs)}</small></span>
    <span class="mc-fila"><span>Resultado en dólares</span><b class="${cl(T.resUsd)}">${fmtPct(T.resUsd)}</b><small>${fmtMonto(T.valUsd - T.costoUsd, 'US$')}</small></span>
    ${compacta ? '' : `<span class="mc-pos">${filas.slice(0, 4).map(p => `<span><i>${esc(esUSD(p.id) || esARS(p.id) ? nombreDe(p.id) : tick(p.id))}</i><b class="${cl(p.d.ars)}">${esARS(p.id) ? '' : fmtPct(p.d.ars)}</b></span>`).join('')}</span>`}
  </a>`;
}

try { if (sesionLocal() && Date.now() - (+sessionStorage.getItem('colter_sync') || 0) > 6e5) { sessionStorage.setItem('colter_sync', Date.now()); setTimeout(() => { sincronizarFavoritos(); sincronizarLista(); refrescarEstadoCuenta(); if (!/cuenta\.html$/.test(location.pathname)) refrescarCartera(); }, 1500); } } catch (e) { /* nada */ }

// ---------------------------------------------------------------- web instalable (funciona sin conexión con los últimos datos)
// La app instalada (y una pestaña que quedó abierta) vuelve del segundo plano con la página vieja:
// si pasaron más de 10 minutos, se recarga para traer los datos y las noticias nuevas.
{ let oculto = 0;
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) oculto = Date.now();
    else if (oculto && Date.now() - oculto > 6e5 && !document.querySelector('input:focus, textarea:focus')) location.reload();
  }); }
if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(() => {});


// ---------- Mensajes y análisis entre cada usuario y el administrador
// Estado de la cuenta guardado en el navegador: si es administrador y cuántos mensajes/análisis hay sin leer
function estadoCuenta() { try { const e = JSON.parse(localStorage.getItem('colter_cta') || 'null'), ses = sesionLocal(); return e && ses && e.uid === ses.user.id ? e : {admin: false, sinLeer: 0}; } catch (e) { return {admin: false, sinLeer: 0}; } }
async function refrescarEstadoCuenta() {
  const ses = sesionLocal(); if (!ses) return null;
  try {
    const sb = await supa(), uid = ses.user.id;
    const {data: pf} = await sb.from('perfiles').select('es_admin').eq('id', uid).maybeSingle();
    const admin = !!(pf && pf.es_admin);
    let q = sb.from('mensajes').select('id', {count: 'exact', head: true}).eq('leido', false).neq('autor', uid);
    if (!admin) q = q.eq('user_id', uid);
    const [{count: m}, {count: n}] = await Promise.all([q, admin ? {count: 0} : sb.from('notas').select('id', {count: 'exact', head: true}).eq('user_id', uid).eq('leida', false)]);
    const e = {uid, admin, sinLeer: (m || 0) + (n || 0), t: Date.now()};
    localStorage.setItem('colter_cta', JSON.stringify(e)); document.dispatchEvent(new CustomEvent('estado-cuenta')); return e;
  } catch (e) { return null; }
}
const horaMsj = f => { const d = new Date(f), hoy = new Date().toDateString() === d.toDateString();
  return hoy ? d.toLocaleTimeString('es-AR', {hour: '2-digit', minute: '2-digit', hour12: false}) : d.toLocaleString('es-AR', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false}); };
// Texto con saltos de línea y enlaces, sin HTML
const textoMsj = t => esc(t).replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>').replace(/\n/g, '<br>');
// Chat de una conversación (dueño = usuario). Lo usan Mi cuenta (el usuario) y el panel (el administrador).
async function armarChat(cont, {dueno, otroNombre, vacio}) {
  const sb = await supa(), yo = sesionLocal().user.id;
  cont.innerHTML = `<div class="chat"><div class="chat-lista" aria-live="polite"><p class="chat-nada">Cargando…</p></div>
    <form class="chat-form"><textarea name="t" rows="2" maxlength="4000" placeholder="Escribí un mensaje…" aria-label="Mensaje"></textarea><button class="boton" type="submit">Enviar</button></form></div>`;
  const lista = cont.querySelector('.chat-lista'), form = cont.querySelector('form'), M = new Map();
  const pintar = () => {
    const v = [...M.values()].sort((a, b) => a.creado < b.creado ? -1 : 1);
    lista.innerHTML = v.length ? v.map(m => `<div class="msj ${m.autor === yo ? 'mio' : ''}"><div class="msj-c">${textoMsj(m.cuerpo)}</div><span>${m.autor === yo ? 'Vos' : esc(otroNombre)} · ${horaMsj(m.creado)}${m.autor === yo && m.leido ? ' · leído' : ''}</span></div>`).join('')
      : `<p class="chat-nada">${vacio}</p>`;
    lista.scrollTop = lista.scrollHeight;
  };
  const marcar = async () => { const ids = [...M.values()].filter(m => m.autor !== yo && !m.leido).map(m => m.id);
    if (ids.length && !document.hidden) { await sb.from('mensajes').update({leido: true}).in('id', ids); ids.forEach(i => { M.get(i).leido = true; }); refrescarEstadoCuenta(); } };
  const {data} = await sb.from('mensajes').select('*').eq('user_id', dueno).order('creado').limit(500);
  (data || []).forEach(m => M.set(m.id, m)); pintar(); marcar();
  const canal = sb.channel('chat-' + dueno + '-' + Math.random().toString(36).slice(2))
    .on('postgres_changes', {event: '*', schema: 'public', table: 'mensajes', filter: `user_id=eq.${dueno}`}, ev => { if (ev.new && ev.new.id) { M.set(ev.new.id, ev.new); pintar(); marcar(); } })
    .subscribe();
  document.addEventListener('visibilitychange', marcar);
  const enviar = async ev => {
    ev && ev.preventDefault(); const t = form.t.value.trim(); if (!t) return;
    form.t.value = ''; form.t.disabled = true;
    const {data: m, error} = await sb.from('mensajes').insert({user_id: dueno, cuerpo: t}).select().single();
    form.t.disabled = false; form.t.focus();
    if (error) { form.t.value = t; alert('No se pudo enviar el mensaje. Probá de nuevo.'); return; }
    M.set(m.id, m); pintar();
  };
  form.onsubmit = enviar;
  form.t.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey && !matchMedia('(max-width: 760px)').matches) enviar(ev); });
  return () => sb.removeChannel(canal);
}
// Un análisis (nota) sobre un activo
function notaHTML(n, {admin = false} = {}) {
  const act = n.activo && S[n.activo] ? `<a class="nota-act" href="${urlSerie(n.activo)}">${esc(esUSD(n.activo) || esARS(n.activo) ? nombreDe(n.activo) : tick(n.activo))}</a>` : '';
  return `<article class="nota ${n.leida || admin ? '' : 'nueva'}" data-nota="${n.id}"><div class="nota-cab">${act}<b>${esc(n.titulo)}</b><span>${new Date(n.creado).toLocaleDateString('es-AR', {day: 'numeric', month: 'short', year: 'numeric'})}${admin ? (n.leida ? ' · leída' : ' · sin leer') : ''}</span></div>
    <div class="nota-c">${textoMsj(n.cuerpo)}</div>${admin ? `<button class="lnk" data-borrar-nota="${n.id}" type="button">Borrar</button>` : ''}</article>`;
}

// ---------- Cotizaciones en vivo (cada minuto, mientras la página está a la vista)
// Riesgo país y dólar mayorista: Ámbito. Blue: DolarAPI. Si una fuente no responde, queda el último dato del portal.
const VIVO = {hora: ''};
function aplicarVivo(id, valorN, pct, fuente, cuando) {
  const m = S[id]; if (!m || !isFinite(valorN) || valorN <= 0) return false;
  const prev = isFinite(pct) ? valorN / (1 + pct / 100) : null;
  m.ultimo = valorN; m.vivo = `${fuente} ${cuando || ''}`.trim();
  if (prev != null) { const bp = m.unidad.toLowerCase().includes('puntos básicos'); m.var_ant = bp ? Math.round(valorN - prev) : pct; m.var = {...(m.var || {}), dia: pct}; }
  try { const V = JSON.parse(localStorage.getItem('colter_vivo') || '{}'); V[id] = {t: Date.now(), m: {ultimo: m.ultimo, var_ant: m.var_ant, var: m.var, vivo: m.vivo, fecha: m.fecha}};
    localStorage.setItem('colter_vivo', JSON.stringify(V)); } catch (e) { /* nada */ }
  return true;
}
// Rueda de BYMA: días hábiles de 10:55 a 17:20 (hora argentina)
function ruedaAbierta() {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', {timeZone: 'America/Argentina/Buenos_Aires', weekday: 'short', hour: 'numeric', minute: 'numeric', hour12: false})
    .formatToParts(new Date()).map(x => [x.type, x.value]));
  const m = (+p.hour % 24) * 60 + +p.minute;
  return !['Sat', 'Sun'].includes(p.weekday) && m >= 655 && m <= 1040;
}
// Acciones, CEDEARs, bonos, letras y ONs desde IOL (función "cotizaciones" de Supabase, un dato por minuto)
async function preciosIOL() {
  let d;
  try { const r = await fetch(SUPA_URL + '/functions/v1/cotizaciones'); if (!r.ok) return false; d = await r.json(); } catch (e) { return false; }
  const X = d.precios || {}; if (!Object.keys(X).length) return false;
  guardarUniverso(X);
  const hora = new Date(d.t).toLocaleTimeString('es-AR', {hour: '2-digit', minute: '2-digit', hour12: false});
  let n = 0;
  // MEP y CCL con la misma regla que el portal: AL30 contra AL30D y AL30C
  if (X.AL30 && X.AL30D) n += aplicarVivo('dolar_mep', X.AL30.p / X.AL30D.p, ((1 + X.AL30.v / 100) / (1 + X.AL30D.v / 100) - 1) * 100, 'IOL', hora);
  if (X.AL30 && X.AL30C) n += aplicarVivo('dolar_ccl', X.AL30.p / X.AL30C.p, ((1 + X.AL30.v / 100) / (1 + X.AL30C.v / 100) - 1) * 100, 'IOL', hora);
  for (const id of Object.keys(S)) {
    const mt = id.match(/^(acc|ced|sob|cer|on|let)_([A-Z0-9]+)(_ars)?$/); if (!mt) continue;
    // ONs: la especie en dólares termina en D y la de pesos en O (VSCXD / VSCXO)
    const sim = mt[2], on = mt[1] === 'on', usd = S[id].moneda === 'USD' || (on && !mt[3]);
    const x = usd ? (X[sim + 'D'] || null) : (on ? X[sim + 'O'] : X[sim]);
    if (x) n += aplicarVivo(id, x.p, x.v, 'IOL', hora);
  }
  // Acciones y CEDEARs en dólares: precio en pesos / MEP, como en el resto del portal
  for (const id of Object.keys(S)) if (/^(acc|ced)_.+_usd$/.test(id)) {
    const b = S[id.replace(/_usd$/, '')]; if (b && b.vivo && S.dolar_mep.vivo) n += aplicarVivo(id, b.ultimo / S.dolar_mep.ultimo, ((1 + (b.var?.dia || 0) / 100) / (1 + (S.dolar_mep.var?.dia || 0) / 100) - 1) * 100, 'IOL', hora);
  }
  return n > 0;
}
// Mercados del mundo (función "mundo" de Supabase, Yahoo Finance, un dato por minuto): las 50 empresas más grandes del
// S&P 500, índices de Wall Street, rendimientos del Tesoro, bitcoin y futuros de fondos federales.
const MUNDO_IDS = {'^GSPC': 'int_sp500', '^IXIC': 'int_nasdaq', '^DJI': 'int_dow', '^VIX': 'int_vix', 'DX-Y.NYB': 'int_dxy', 'BTC-USD': 'int_btc',
  '^FVX': 'us_t5a', '^TNX': 'us_t10a', '^TYX': 'us_t30a', 'GC=F': 'com_oro', 'SI=F': 'com_plata', 'CL=F': 'com_wti', 'BZ=F': 'com_brent'};
let MUNDO = null;
try { MUNDO = JSON.parse(localStorage.getItem('colter_mundo') || 'null'); } catch (e) { /* nada */ }
const idMundo = sim => MUNDO_IDS[sim] || (S['us_acc_' + sim.toLowerCase().replace('-', '_')] ? 'us_acc_' + sim.toLowerCase().replace('-', '_') : null);
const fechaNY = ts => new Intl.DateTimeFormat('en-CA', {timeZone: 'America/New_York'}).format(new Date(ts * 1000));
function aplicarMundo(id, x, hora) {
  const m = S[id]; if (!m || !(x.p > 0)) return false;
  const f = x.ts ? fechaNY(x.ts) : m.fecha;
  if (m.fecha && f < m.fecha) return false;   // nunca un dato más viejo que el del portal
  m._base ??= {ultimo: m.ultimo, var: {...(m.var || {})}};
  const B = m._base, tasa = esTasa(m);
  // En el año y en 12 meses: se mueven con el precio de hoy respecto del último cierre que tiene el portal
  const mover = v => v == null ? null : tasa ? v + (x.p - B.ultimo) : ((1 + v / 100) * (x.p / B.ultimo) - 1) * 100;
  m.ultimo = x.p; m.fecha = f; m.vivo = `Yahoo Finance ${hora}`;
  m.var_ant = tasa ? x.c : x.v;
  m.var = {...B.var, dia: m.var_ant, ytd: mover(B.var.ytd), anio: mover(B.var.anio), mes: mover(B.var.mes), semana: mover(B.var.semana)};
  try { const V = JSON.parse(localStorage.getItem('colter_vivo') || '{}'); V[id] = {t: Date.now(), m: {ultimo: m.ultimo, var_ant: m.var_ant, var: m.var, vivo: m.vivo, fecha: m.fecha}};
    localStorage.setItem('colter_vivo', JSON.stringify(V)); } catch (e) { /* nada */ }
  return true;
}
async function preciosMundo() {
  let d;
  try { const r = await fetch(SUPA_URL + '/functions/v1/mundo'); if (!r.ok) return false; d = await r.json(); } catch (e) { return false; }
  if (!d || !d.precios) return false;
  MUNDO = d; try { localStorage.setItem('colter_mundo', JSON.stringify(d)); } catch (e) { /* nada */ }
  const hora = new Date(d.t).toLocaleTimeString('es-AR', {hour: '2-digit', minute: '2-digit', hour12: false});
  let n = 0;
  for (const [sim, x] of Object.entries(d.precios)) { const id = idMundo(sim); if (id) n += aplicarMundo(id, x, hora); }
  document.dispatchEvent(new CustomEvent('mundo'));
  return n > 0;
}
// Estado de Wall Street según Yahoo: PRE (antes de la apertura), REGULAR (abierta), POST y CLOSED
const ESTADO_NY = {PRE: 'Preapertura', PREPRE: 'Preapertura', REGULAR: 'Abierto', POST: 'Fuera de hora', POSTPOST: 'Cerrado', CLOSED: 'Cerrado'};
const quiereMundo = () => { const pag = location.pathname.split('/').pop() || 'index.html', id = new URLSearchParams(location.search).get('id');
  return ['internacional.html', 'index.html', 'lista.html'].includes(pag) || (pag === 'serie.html' && S[id]?.seccion === 'Internacional')
    || (typeof lista === 'function' && lista().some(x => S[x]?.seccion === 'Internacional') && pag !== 'cuenta.html'); };
async function enVivo() {
  if (enVivo.t) return; enVivo.t = 1;
  const num = x => parseFloat(String(x).replace(/\./g, '').replace(',', '.'));
  const json = u => fetch(u, {cache: 'no-store'}).then(r => r.ok ? r.json() : Promise.reject(r.status));
  const tick = async () => {
    if (document.hidden) return;
    const [rp, my, dl] = await Promise.allSettled([json('https://mercados.ambito.com//riesgopais/variacion'),
      json('https://mercados.ambito.com//dolar/mayorista/variacion'), json('https://dolarapi.com/v1/dolares/blue')]);
    let ok = false;
    if (rp.status === 'fulfilled') ok = aplicarVivo('riesgo_pais', num(rp.value.ultimo), num(rp.value.variacion), 'Ámbito', rp.value.fecha) || ok;
    if (my.status === 'fulfilled') ok = aplicarVivo('tc_mayorista', num(my.value.venta), num(my.value.variacion), 'Ámbito', my.value.fecha) || ok;
    if (dl.status === 'fulfilled' && S.dolar_blue) { const b = dl.value, ant = S.dolar_blue._cierre ??= S.dolar_blue.ultimo;
      ok = aplicarVivo('dolar_blue', +b.venta, (b.venta / ant - 1) * 100, 'DolarAPI', new Date(b.fechaActualizacion).toLocaleTimeString('es-AR', {hour: '2-digit', minute: '2-digit', hour12: false})) || ok; }
    if (ruedaAbierta()) ok = (await preciosIOL()) || ok;
    if (quiereMundo()) ok = (await preciosMundo()) || ok;
    if (ok) { VIVO.hora = new Date().toLocaleTimeString('es-AR', {hour: '2-digit', minute: '2-digit', hour12: false}); document.dispatchEvent(new CustomEvent('vivo')); document.dispatchEvent(new CustomEvent('cartera')); }
  };
  tick(); setInterval(tick, 60000); document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
}

// ---------- Panel de la cuenta (web): portfolio, favoritos y accesos sin salir de la página
function armarPanelCuenta(nom) {
  const btn = document.getElementById('cuenta-btn'); if (!btn) return;
  btn.setAttribute('aria-haspopup', 'true'); btn.setAttribute('aria-expanded', 'false');
  document.body.insertAdjacentHTML('beforeend', '<div class="panel-cta" id="panel-cta" role="dialog" aria-label="Tu cuenta" hidden></div>');
  const pan = document.getElementById('panel-cta');
  const pintar = () => {
    const c = carteraLocal(), F = favoritos().slice(0, 6);
    pan.innerHTML = `<div class="pc-cab"><b>${esc(nom.split(' ')[0])}</b><a href="cuenta.html#perfil">Mi cuenta</a></div>
      ${c ? tarjetaCartera(c) : '<div class="mi-cart cargando">Cargando tu portfolio…</div>'}
      <div class="pc-acc"><a href="cuenta.html#cargar" class="boton">Cargar una operación</a><a href="cuenta.html#movimientos" class="boton-sec">Movimientos</a></div>
      <div class="pc-tit">Tus favoritos</div>
      ${F.length ? `<div class="pc-favs">${F.map(id => { const a = activo(id); if (!a) return ''; return `<a href="${S[id] ? urlSerie(id) : 'lista.html'}"><span>${esc(S[id] ? S[id].nombre.replace(/\s*\(.*\)$/, '') : a.tick + ' · ' + a.nombre)}</span><b>${precioTxt(a).join(' ')}</b><small class="${(a.v || 0) > 0 ? 'bien' : (a.v || 0) < 0 ? 'mal' : ''}">${varTxt(a)}</small></a>`; }).join('')}</div>`
        : '<p class="pc-nada">Tocá la estrella de cualquier serie para tenerla acá.</p>'}
      <div class="pc-pie"><a href="lista.html">Mi lista</a><a href="cuenta.html#favoritos">Todos los favoritos</a><a href="cuenta.html#historial">Historial</a></div>`;
    const e = estadoCuenta();
    pan.querySelector('.pc-cab').insertAdjacentHTML('afterend', e.admin
      ? `<a class="pc-msj" href="admin.html">Panel de administrador${e.sinLeer ? ` <b>${e.sinLeer} sin leer</b>` : ''} ›</a>`
      : `<a class="pc-msj" href="cuenta.html#mensajes">Mensajes y análisis${e.sinLeer ? ` <b>${e.sinLeer} nuevo${e.sinLeer > 1 ? 's' : ''}</b>` : ''} ›</a>`);
  };
  const abrir = v => {
    pan.hidden = !v; btn.setAttribute('aria-expanded', String(v));
    if (v) { const r = btn.getBoundingClientRect(); pan.style.top = (r.bottom + window.scrollY + 8) + 'px'; pan.style.right = Math.max(12, innerWidth - r.right) + 'px'; pintar();
      if (!carteraLocal() || Date.now() - carteraLocal().t > 6e5) refrescarCartera(); refrescarEstadoCuenta(); }
  };
  btn.addEventListener('click', ev => {
    if (document.documentElement.classList.contains('es-app') && innerWidth <= 760) return;   // en la app va directo a Mi cuenta
    ev.preventDefault(); abrir(pan.hidden);
  });
  document.addEventListener('click', ev => { if (!pan.hidden && !pan.contains(ev.target) && !btn.contains(ev.target)) abrir(false); });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !pan.hidden) { abrir(false); btn.focus(); } });
  document.addEventListener('cartera', () => { if (!pan.hidden) pintar(); });
  const punto = () => { btn.classList.toggle('aviso', estadoCuenta().sinLeer > 0); if (!pan.hidden) pintar(); };
  punto(); document.addEventListener('estado-cuenta', punto);
}

// ---------- Versión app (celular): barra de navegación abajo y buscador a pantalla completa
const APP_ICONOS = {
  inicio: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
  economia: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  finanzas: '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
  buscar: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  favoritos: '<path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z"/>',
  cartera: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/>'};
const appIcono = (k, t = 22) => `<svg width="${t}" height="${t}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${APP_ICONOS[k]}</svg>`;
function armarApp() {
  if (document.getElementById('app-nav')) return;
  const pag = location.pathname.split('/').pop() || 'index.html';
  const sec = M_PAG => ({'index.html': 'inicio', 'economia.html': 'economia', 'finanzas.html': 'finanzas', 'cuenta.html': 'cartera'})[M_PAG] ||
    (M_PAG === 'serie.html' ? ((document.querySelector('.subnav a.on') || {}).getAttribute?.('href') === 'finanzas.html' ? 'finanzas' : 'economia') : '');
  const activo = sec(pag);
  const it = (k, l, href) => `<a href="${href}" data-k="${k}" class="${k === activo ? 'on' : ''}" ${k === activo ? 'aria-current="page"' : ''}>${appIcono(k)}<span>${l}</span></a>`;
  document.body.insertAdjacentHTML('beforeend', `<nav class="app-nav" id="app-nav" aria-label="Navegación principal">
    ${it('inicio', 'Inicio', 'index.html')}${it('economia', 'Economía', 'economia.html')}${it('finanzas', 'Finanzas', 'finanzas.html')}
    <button type="button" data-k="buscar" id="app-abrir-buscar">${appIcono('buscar')}<span>Buscar</span></button>${it('cartera', sesionLocal() ? 'Portfolio' : 'Ingresar', 'cuenta.html')}</nav>
    <div class="app-buscar" id="app-buscar" role="dialog" aria-modal="true" aria-labelledby="app-bus-tit" hidden>
      <div class="app-bus-cab"><h2 id="app-bus-tit">Buscar</h2><button type="button" id="app-cerrar" class="app-cerrar">Cerrar</button></div>
      <label class="app-bus-campo">${appIcono('buscar', 18)}<input id="app-q" type="search" placeholder="Serie, acción o bono" aria-label="Buscar una serie, acción o bono" autocomplete="off"></label>
      <div id="app-bus-cuerpo"></div></div>`);
  const caja = document.getElementById('app-buscar'), q = document.getElementById('app-q'), cuerpo = document.getElementById('app-bus-cuerpo');
  const norm = t => (t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const recientes = () => { try { return JSON.parse(localStorage.getItem('colter_busquedas') || '[]'); } catch (e) { return []; } };
  const guardar = t => { try { localStorage.setItem('colter_busquedas', JSON.stringify([t, ...recientes().filter(x => x !== t)].slice(0, 6))); } catch (e) { /* nada */ } };
  const ACCESOS = [['Dólares', 'Mayorista, MEP, CCL y blue', 'economia.html#tipo-de-cambio', 1], ['Inflación', 'Mensual, interanual y esperada', 'economia.html#precios', 2],
    ['Bonos', 'Bonares, Globales y CER', 'finanzas.html#soberanos', 2], ['Acciones', 'Merval y CEDEARs', 'finanzas.html#acciones', 1],
    ['Provincias', 'Empleo y exportaciones', 'economia.html#provincias', 1], ['Calculadoras', 'Plazo fijo, cuotas, alquiler', 'laboratorio.html#herramientas', 2],
    ['Mi lista', 'Tus activos en vivo', 'lista.html', 2], ['Internacional', 'Fed, Wall Street, monedas', 'internacional.html', 1]];
  const pintar = () => {
    const t = q.value.trim();
    if (!t) {
      const R = recientes();
      cuerpo.innerHTML = (R.length ? `<h3>Buscaste hace poco</h3><div class="app-chips">${R.map(r => `<button type="button" data-r="${esc(r)}">${esc(r)}</button>`).join('')}</div>` : '') +
        `<h3>Accesos rápidos</h3><div class="app-accesos">${ACCESOS.map(([a, d, h, c]) => `<a href="${h}" class="c${c}"><b>${a}</b><span>${d}</span></a>`).join('')}</div>`;
      return;
    }
    const n = norm(t), res = Object.entries(S).filter(([, m]) => !m.alt && norm(m.nombre + ' ' + (m.seccion || '')).includes(n))
      .map(([id, m]) => [id, m, (norm(m.nombre).startsWith(n) ? 0 : 2) + (/REM|Expectativas|Provincias/.test(m.seccion || '') ? 1 : 0) + m.nombre.length / 1000])
      .sort((a, b) => a[2] - b[2]).map(([id, m]) => [id, m]).slice(0, 40);
    cuerpo.innerHTML = `<h3>${res.length ? res.length + (res.length === 40 ? ' o más' : '') + ' resultados' : 'Sin resultados'}</h3>` +
      (res.length ? `<div class="app-lista">${res.map(([id, m]) => `<a href="${urlSerie(id)}" data-q="${esc(t)}"><span><b>${esc(m.nombre)}</b><small>${esc(m.seccion || '')}</small></span><em>${m.ultimo == null ? '' : valor(id).join(' ')}</em></a>`).join('')}</div>` : '');
  };
  const abrir = () => { caja.hidden = false; document.documentElement.classList.add('app-bloq'); pintar(); setTimeout(() => q.focus(), 50); };
  const cerrar = () => { caja.hidden = true; document.documentElement.classList.remove('app-bloq'); };
  document.getElementById('app-abrir-buscar').addEventListener('click', abrir);
  document.getElementById('app-cerrar').addEventListener('click', cerrar);
  caja.addEventListener('keydown', ev => { if (ev.key === 'Escape') cerrar(); });
  q.addEventListener('input', pintar);
  cuerpo.addEventListener('click', ev => {
    const r = ev.target.closest('[data-r]'); if (r) { q.value = r.dataset.r; pintar(); return; }
    const a = ev.target.closest('[data-q]'); if (a) { guardar(a.dataset.q); registrarHistorial('busqueda', a.dataset.q); }
  });
}

// ================================================================ ACTIVOS: lista de seguimiento, favoritos y portfolio
// Todo lo que cotiza en un mercado se puede seguir: series de Finanzas e Internacional, dólares, riesgo país y
// cualquier especie de BYMA vía IOL (mk_SIMBOLO: acciones, CEDEARs, bonos, ONs y letras).
const TICK_CORTO = {tc_mayorista: 'MAYORISTA', dolar_mep: 'MEP', dolar_ccl: 'CCL', dolar_blue: 'BLUE', riesgo_pais: 'RIESGO PAÍS', int_sp500: 'S&P 500', int_nasdaq: 'NASDAQ',
  int_dow: 'DOW', int_vix: 'VIX', int_dxy: 'DXY', int_btc: 'BTC', int_eurusd: 'EUR/USD', int_brl: 'USD/BRL', int_cny: 'USD/CNY', int_jpy: 'USD/JPY', int_mxn: 'USD/MXN',
  int_clp: 'USD/CLP', com_oro: 'ORO', com_plata: 'PLATA', com_cobre: 'COBRE', com_gas_hh: 'GAS HH', com_wti: 'WTI', com_brent: 'BRENT', com_soja_cbot: 'SOJA CBOT',
  com_maiz_cbot: 'MAÍZ CBOT', com_trigo_cbot: 'TRIGO CBOT', com_soja_ros: 'SOJA ROS', idx_msci_merval: 'MERVAL', idx_merval_usd: 'MERVAL US$', br_ibovespa: 'IBOV',
  us_t10a: 'UST 10A', us_t2a: 'UST 2A', us_t30a: 'UST 30A', us_effr: 'FED', us_fed_techo: 'FED', int_eurostoxx: 'STOXX 50', int_nikkei: 'NIKKEI', int_emergentes: 'EEM'};
function tickDe(id) {
  if (esMk(id)) return id.slice(3);
  const m = S[id]; if (!m) return id;
  if (TICK_CORTO[id]) return TICK_CORTO[id];
  const t = m.ticker || (m.nombre.match(/\(([A-Z0-9][A-Z0-9.\-]*)\)\s*$/) || [])[1];
  return t ? t + (/_usd$/.test(id) ? ' US$' : /_ars$/.test(id) ? ' $' : '') : m.nombre.split(/[ (]/)[0].toUpperCase().slice(0, 12);
}
const esCotizable = id => esMk(id) || (!!S[id] && (['Mercados', 'Internacional'].includes(S[id].seccion) || /^(dolar_|tc_)/.test(id) || id === 'riesgo_pais'));
function claseTxt(id) {
  if (esMk(id)) return (KMK[kMk(id)] || [, 'Activo'])[1];
  const m = S[id] || {}, sub = m.subtema || '';
  if (/^us_acc_/.test(id)) return 'Acción EE.UU.';
  if (/^com_/.test(id)) return 'Materia prima';
  if (id === 'int_btc') return 'Cripto';
  if (/^(dolar_|tc_)/.test(id)) return 'Dólar';
  const c = CLASES[Object.keys(CLASES).find(p => id.startsWith(p))]; if (c) return c[1];
  return {monedas: 'Moneda', bolsas: 'Índice', us_tasas: 'Tasa', us_curva: 'Tasa', brasil: 'Brasil'}[sub] || m.seccion || '';
}
// Datos de un activo para mostrar: ticker, nombre, precio, variación del día, moneda
function activo(id) {
  if (esMk(id)) {
    const x = UNIV[id.slice(3)];
    return {id, tick: id.slice(3), nombre: nombreLimpio(x?.n) || 'Sin cotización ahora', clase: claseTxt(id), mon: 'ARS', p: x ? x.p : null, v: x ? x.v : null, hist: true, fuente: 'IOL'};
  }
  const m = S[id]; if (!m) return null;
  return {id, tick: tickDe(id), nombre: m.nombre.replace(/\s*\([^)]*\)\s*$/, ''), clase: claseTxt(id), mon: monedaDe(id), p: m.ultimo,
    // tasas y puntos básicos: la variación es en puntos (var_ant); el resto, en % del día
    v: esTasa(m) || /puntos básicos/i.test(m.unidad || '') ? m.var_ant : m.var && m.var.dia != null ? m.var.dia : m.var_ant, hist: true, m, fuente: m.vivo || m.fuente};
}
const decPrecio = p => Math.abs(p) >= 1000 ? 2 : Math.abs(p) >= 1 ? 2 : 4;
function precioTxt(a) {
  if (a.p == null) return ['–', ''];
  if (a.m) { const [v, u] = valor(a.id); return [v, u]; }
  return [fmtN(a.p, decPrecio(a.p)), a.mon === 'USD' ? 'US$' : '$'];
}
const varTxt = a => a.v == null ? '–' : a.m ? variacion(a.v, a.m) : fmtPct(a.v);
const varCls = a => a.v == null || Math.abs(a.v) < 1e-9 ? '' : a.v > 0 ? 'alza' : 'cae';
// Todos los activos que se pueden buscar para agregar (catálogo + universo de IOL sin repetir lo que ya está en el catálogo)
function todosLosActivos() {
  const cat = Object.keys(S).filter(id => esCotizable(id));
  const ya = new Set(cat.filter(esByma).map(id => raizDe(id).toUpperCase()));
  const mk = Object.entries(UNIV).filter(([sym, x]) => x.m === 'ARS' && x.n && !ya.has(x.k === 'obligaciones_negociables' ? sym.replace(/O$/, '') : sym)).map(([sym]) => 'mk_' + sym);
  return [...cat, ...mk];
}
// Búsqueda por texto libre (sin acentos): primero los que empiezan con lo escrito, después los que lo contienen
const normT = t => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
function buscarTexto(t, ids) { const n = normT(t); if (n.length < 2) return [];
  return ids.map(id => { const e = normT(etqActivo(id)), nm = normT(activo(id).nombre); return [id, e.startsWith(n) ? 0 : nm.startsWith(n) ? 1 : e.includes(' ' + n) ? 2 : e.includes(n) ? 3 : 9]; })
    .filter(x => x[1] < 9).sort((a, b) => a[1] - b[1] || etqActivo(a[0]).length - etqActivo(b[0]).length).map(x => x[0]); }
const etqActivo = id => { const a = activo(id); return a ? `${a.tick} · ${a.nombre} · ${a.clase}` : id; };

// ---------- lista de seguimiento (en el navegador y en la cuenta: preferencias.datos.lista)
const LISTA_SUGERIDA = ['dolar_mep', 'dolar_ccl', 'riesgo_pais', 'acc_GGAL', 'acc_YPFD', 'sob_AL30', 'sob_GD30', 'int_sp500', 'us_acc_nvda', 'us_acc_aapl', 'int_btc', 'com_oro', 'com_soja_cbot'];
function estadoLista() { try { const x = JSON.parse(localStorage.getItem('colter_lista') || 'null'); if (x && Array.isArray(x.ids)) return x; } catch (e) { /* nada */ } return {ids: [], inicio: 'resumen', t: 0}; }
function lista() { return estadoLista().ids.filter(id => S[id] || esMk(id)); }
const inicioConLista = () => estadoLista().inicio === 'lista';
function guardarLista(cambios, subir = true) {
  const x = {...estadoLista(), ...cambios, t: Date.now()};
  x.ids = [...new Set(x.ids)].slice(0, 150);
  try { localStorage.setItem('colter_lista', JSON.stringify(x)); } catch (e) { /* nada */ }
  document.dispatchEvent(new CustomEvent('lista'));
  const ses = sesionLocal();
  if (subir && ses) { clearTimeout(guardarLista.t); guardarLista.t = setTimeout(() => subirLista(x), 800); }
}
async function subirLista(x) {
  const ses = sesionLocal(); if (!ses) return;
  try { const sb = await supa(), uid = ses.user.id;
    const {data} = await sb.from('preferencias').select('datos').eq('user_id', uid).maybeSingle();
    await sb.from('preferencias').upsert({user_id: uid, datos: {...(data?.datos || {}), lista: x.ids, inicio: x.inicio, lista_t: x.t}, actualizado: new Date().toISOString()});
  } catch (e) { /* sin conexión: queda en el navegador */ }
}
// Al entrar: gana la versión más nueva (la del navegador o la de la cuenta)
async function sincronizarLista() {
  const ses = sesionLocal(); if (!ses) return;
  try { const sb = await supa();
    const {data, error} = await sb.from('preferencias').select('datos').eq('user_id', ses.user.id).maybeSingle(); if (error) return;
    const d = data?.datos || {}, loc = estadoLista();
    if (Array.isArray(d.lista) && (d.lista_t || 0) > (loc.t || 0)) {
      try { localStorage.setItem('colter_lista', JSON.stringify({ids: d.lista, inicio: d.inicio || 'resumen', t: d.lista_t})); } catch (e) { /* nada */ }
      document.dispatchEvent(new CustomEvent('lista'));
    } else if (loc.t && (loc.t > (d.lista_t || 0))) subirLista(loc);
  } catch (e) { /* nada */ }
}
const enLista = id => lista().includes(id);
function alternarLista(id) { const L = lista(), k = L.indexOf(id); if (k >= 0) L.splice(k, 1); else L.push(id); guardarLista({ids: L}); return k < 0; }

// ---------- botón "+" de cada activo: lista, favoritos y portfolio
// Activo que se carga en el portfolio: la serie misma o, si es la versión en otra moneda (GGAL en US$), la original
const invDe = id => esInvertible(id) ? id : esInvertible(baseInvertible(id)) && S[baseInvertible(id)] ? baseInvertible(id) : null;
const btnActivo = id => (esCotizable(id) || invDe(id)) ? `<button type="button" class="b-act${enLista(id) ? ' on' : ''}" data-act="${esc(id)}" title="Agregar a mi lista, a favoritos o al portfolio" aria-label="Opciones de ${esc(tickDe(id))}">${enLista(id) ? '✓' : '+'}</button>` : '';
function cerrarMenuActivo() { document.querySelectorAll('.act-menu').forEach(x => x.remove()); }
function abrirMenuActivo(b) {
  cerrarMenuActivo();
  const id = b.dataset.act, a = activo(id); if (!a) return;
  const L = enLista(id), F = favoritos().includes(id), ses = sesionLocal(), inv = invDe(id);
  const m = document.createElement('div'); m.className = 'act-menu'; m.setAttribute('role', 'menu');
  m.innerHTML = `<div class="am-cab"><b>${esc(a.tick)}</b><span>${esc(a.nombre)}</span></div>
    <button type="button" role="menuitem" data-am="lista">${L ? '✓ En mi lista · quitar' : '＋ Agregar a mi lista'}</button>
    <button type="button" role="menuitem" data-am="fav">${F ? '★ En favoritos · quitar' : '☆ Agregar a favoritos'}</button>
    ${inv ? `<a role="menuitem" href="${ses ? `cuenta.html?activo=${encodeURIComponent(inv)}${/_usd$/.test(id) ? '&mon=USD' : ''}#cargar` : 'cuenta.html'}">${ses ? 'Cargar en el portfolio' : 'Ingresá para cargarlo en tu portfolio'}</a>` : ''}
    ${puedeAlerta(id) ? `<button type="button" role="menuitem" data-am="alerta">Crear una alerta de precio</button>` : ''}
    ${S[id] ? `<a role="menuitem" href="${urlSerie(id)}">Ver la serie y su historia</a>` : ''}
    <a role="menuitem" href="lista.html${L ? '#' + encodeURIComponent(id) : ''}">Ir a mi lista</a>`;
  document.body.appendChild(m);
  const r = b.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
  if (innerWidth > 640) {
    m.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.right - w)) + 'px';
    m.style.top = (r.bottom + h + 8 > innerHeight ? Math.max(8, r.top - h - 6) : r.bottom + 6) + 'px';
  }
  m.addEventListener('click', ev => {
    const o = ev.target.closest('[data-am]'); if (!o) return;
    if (o.dataset.am === 'alerta') { abrirAlerta(id); return; }
    if (o.dataset.am === 'lista') alternarLista(id); else alternarFavorito(id);
    document.querySelectorAll(`[data-act="${CSS.escape(id)}"]`).forEach(x => { const on = enLista(id); x.classList.toggle('on', on); x.textContent = on ? '✓' : '+'; });
    cerrarMenuActivo();
  });
  setTimeout(() => m.querySelector('button')?.focus(), 0);
}
document.addEventListener('click', ev => {
  const b = ev.target.closest('[data-act]');
  if (b) { ev.preventDefault(); ev.stopPropagation(); if (document.querySelector('.act-menu') && abrirMenuActivo.ult === b) { cerrarMenuActivo(); abrirMenuActivo.ult = null; } else { abrirMenuActivo.ult = b; abrirMenuActivo(b); } return; }
  if (!ev.target.closest('.act-menu')) { cerrarMenuActivo(); abrirMenuActivo.ult = null; }
}, true);
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') cerrarMenuActivo(); });
addEventListener('scroll', () => { if (innerWidth > 640) cerrarMenuActivo(); }, {passive: true});

// ---------- panel de seguimiento al estilo de una terminal: lista a la izquierda, gráfico del elegido a la derecha
const PER_LISTA = {'1M': 31, '3M': 92, '6M': 183, '1A': 366, '5A': 1827, 'Todo': 1e5};
function armarLista(cont, {inicio = false} = {}) {
  let sel = decodeURIComponent(location.hash.slice(1)) || null, per = '6M', arr = null;
  const st = {abierto: null};
  const pintarFila = (id, k) => { const a = activo(id); if (!a) return '';
    const [v, u] = precioTxt(a);
    return `<div class="sg-fila${id === sel ? ' on' : ''}" data-sg="${esc(id)}" draggable="true" role="button" tabindex="0" aria-label="${esc(a.tick + ', ' + a.nombre)}">
      <span class="sg-tk"><b>${esc(a.tick)}</b><small>${esc(a.nombre)}</small></span>
      <span class="sg-p n">${v}<small> ${esc(u)}</small></span>
      <span class="sg-v n ${varCls(a)}">${varTxt(a)}</span></div>`; };
  const detalle = id => { const a = activo(id); if (!a) return '';
    const [v, u] = precioTxt(a), m = a.m, V = m && m.var ? m.var : {}, F = favoritos().includes(id), ses = sesionLocal();
    const st2 = (l, x) => x == null ? '' : `<span><small>${l}</small><b class="${x > 0 ? 'alza' : x < 0 ? 'cae' : ''}">${m ? variacion(x, m) : fmtPct(x)}</b></span>`;
    return `<div class="sg-det-cab"><div><div class="sg-det-tk">${esc(a.tick)} <span class="sg-clase">${esc(a.clase)}${a.mon === 'USD' ? ' · US$' : ''}</span></div><div class="sg-det-nom">${esc(a.nombre)}</div></div>
        <div class="sg-det-p"><span class="n">${v}<small> ${esc(u)}</small></span><b class="n ${varCls(a)}">${varTxt(a)}</b></div></div>
      <div class="sg-stats">${st2('Semana', V.semana)}${st2('Mes', V.mes)}${st2('En el año', V.ytd)}${st2('12 meses', V.anio)}
        <span class="sg-fu"><small>Fuente</small>${esc(m ? (m.vivo || m.fuente || '').split(',')[0] : 'IOL · ' + (UNIV[id.slice(3)] ? 'precio de la última consulta' : 'sin cotización'))}${m ? ' · ' + fechaTxt(m.fecha, m.frecuencia) : ''}</span></div>
      ${a.hist ? `<div class="sg-per">${Object.keys(PER_LISTA).map(p => `<button type="button" data-per="${p}" class="${p === per ? 'on' : ''}">${p}</button>`).join('')}</div>
        <div class="sg-graf" id="sg-graf"><div class="sg-cargando">Cargando…</div></div>`
        : `<div class="sg-sinhist">Este activo cotiza en BYMA pero todavía no tiene historia diaria en el portal: se muestra el precio y la variación de la última consulta a IOL.</div>`}
      <div class="sg-acc">
        <button type="button" class="boton-sec" data-sgfav="${esc(id)}">${F ? '★ En favoritos' : '☆ Favorito'}</button>
        ${invDe(id) ? `<a class="boton-sec" href="${ses ? `cuenta.html?activo=${encodeURIComponent(invDe(id))}#cargar` : 'cuenta.html'}">${ses ? 'Cargar en el portfolio' : 'Ingresá para el portfolio'}</a>` : ''}
        ${m ? `<a class="boton-sec" href="${urlSerie(id)}">Ver la serie ›</a>` : ''}
        ${puedeAlerta(id) ? `<button type="button" class="boton-sec" data-sgal="${esc(id)}">Alerta</button>` : ''}
        <button type="button" class="lnk sg-quitar" data-sgquitar="${esc(id)}">Quitar de la lista</button></div>`; };
  async function grafico(id) {
    const el = cont.querySelector('#sg-graf'), ac = activo(id); if (!el || !ac) return;
    let pts; try { pts = await cargarSerie(id); } catch (e) { delete cacheSeries[id]; el.innerHTML = `<div class="sg-cargando">${esMk(id) ? 'IOL no tiene historia diaria para esta especie: se muestra el precio y la variación de la última consulta.' : 'No se pudo cargar la historia.'}</div>`; return; }
    if (sel !== id || !cont.contains(el)) return;
    const m = S[id] || {nombre: ac.nombre, ultimo: ac.p, unidad: '$', frecuencia: 'D', fecha: new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10), vivo: 'IOL'}, desde = Date.now() - PER_LISTA[per] * 864e5;
    let a = pts.filter(p => p.x >= desde && p.y != null);
    const hoy = Date.parse((m.fecha || '') + 'T12:00:00');
    if (a.length && m.ultimo != null && hoy > a[a.length - 1].x) a = [...a, {x: hoy, f: m.fecha, y: m.ultimo}];
    else if (a.length && m.vivo && m.ultimo != null) a = [...a.slice(0, -1), {...a[a.length - 1], y: m.ultimo}];
    if (a.length < 2) { el.innerHTML = '<div class="sg-cargando">Sin datos para este período.</div>'; return; }
    const W = 640, H = 240, ys = a.map(p => p.y), mn = Math.min(...ys), mx = Math.max(...ys), pad = (mx - mn) * .08 || Math.abs(mx) * .01 || 1;
    const y0 = mn - pad, y1 = mx + pad, x0 = a[0].x, x1 = a[a.length - 1].x;
    const X = x => (x - x0) / ((x1 - x0) || 1) * W, Y = y => H - (y - y0) / (y1 - y0) * H;
    const tasa = esTasa(m), cambio = tasa ? a[a.length - 1].y - a[0].y : (a[a.length - 1].y / a[0].y - 1) * 100;
    const col = cambio >= 0 ? 'var(--sube, #1E9E5A)' : 'var(--baja, #D64545)';
    const lin = a.map((p, i) => `${i ? 'L' : 'M'}${X(p.x).toFixed(1)} ${Y(p.y).toFixed(1)}`).join(' ');
    const marcas = [0, .5, 1].map(t => y0 + (y1 - y0) * t);
    const fmt = y => tasa ? fmtN(y, 2) : fmtN(y, Math.abs(y) >= 1000 ? 0 : Math.abs(y) >= 10 ? 2 : 4);
    el.innerHTML = `<div class="sg-cambio">${per === 'Todo' ? 'Desde el inicio' : 'Últimos ' + {'1M': 'treinta días', '3M': 'tres meses', '6M': 'seis meses', '1A': 'doce meses', '5A': 'cinco años'}[per]}: <b class="${cambio >= 0 ? 'alza' : 'cae'}">${cambio >= 0 ? '+' : '−'}${fmtN(Math.abs(cambio), tasa ? 2 : 1)}${tasa ? ' pp' : '%'}</b></div>
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" class="sg-svg" role="img" aria-label="Evolución de ${esc(m.nombre)}">
        <defs><linearGradient id="sg-gr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".22"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
        ${marcas.map(y => `<line x1="0" x2="${W}" y1="${Y(y).toFixed(1)}" y2="${Y(y).toFixed(1)}" class="sg-grid"/>`).join('')}
        <path d="${lin} L${W} ${H} L0 ${H} Z" fill="url(#sg-gr)"/><path d="${lin}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke"/>
        <line class="sg-cruz" x1="0" x2="0" y1="0" y2="${H}" visibility="hidden"/></svg>
      <div class="sg-ejes">${marcas.slice().reverse().map(y => `<span>${fmt(y)}</span>`).join('')}</div>
      <div class="sg-fechas"><span>${fechaTxt(a[0].f, 'D')}</span><span>${fechaTxt(a[a.length - 1].f, 'D')}</span></div>
      <div class="sg-tip" hidden></div>`;
    const svg = el.querySelector('svg'), cruz = el.querySelector('.sg-cruz'), tip = el.querySelector('.sg-tip');
    const mover = ev => { const r = svg.getBoundingClientRect(), cx = ((ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left) / r.width;
      const xv = x0 + cx * (x1 - x0); let k = 0; for (let i = 0; i < a.length; i++) if (Math.abs(a[i].x - xv) < Math.abs(a[k].x - xv)) k = i;
      const p = a[k]; cruz.setAttribute('x1', X(p.x)); cruz.setAttribute('x2', X(p.x)); cruz.setAttribute('visibility', 'visible');
      tip.hidden = false; tip.innerHTML = `<b>${fmt(p.y)}</b> ${fechaTxt(p.f, 'D')}`; tip.style.left = Math.min(Math.max(X(p.x) / W * r.width, 50), r.width - 50) + 'px'; };
    svg.addEventListener('mousemove', mover); svg.addEventListener('touchmove', mover, {passive: true});
    svg.addEventListener('mouseleave', () => { cruz.setAttribute('visibility', 'hidden'); tip.hidden = true; });
  }
  const datalist = () => { if (cont.querySelector('#sg-opc').childElementCount) return;
    cont.querySelector('#sg-opc').innerHTML = todosLosActivos().map(id => `<option value="${esc(etqActivo(id))}">`).join(''); };
  const resolver = t => { t = t.trim(); if (!t) return null; const T = t.toUpperCase(), ids = todosLosActivos();
    return ids.find(id => etqActivo(id) === t) || ids.filter(id => tickDe(id).toUpperCase() === T).sort((a, b) => /^us_acc_/.test(a) - /^us_acc_/.test(b))[0]
      || ids.find(id => esByma(id) && [especie(raizDe(id), 'MEP', esOnId(id)), especie(raizDe(id), 'CCL', esOnId(id)), especie(raizDe(id), 'ARS', esOnId(id))].includes(T))
      || buscarTexto(t, ids)[0] || null; };
  function pintar() {
    const L = lista(), ancho = innerWidth > 860;
    if (sel && !L.includes(sel)) sel = null;
    if (!sel && ancho) sel = L[0] || null;   // en el celular la lista arranca cerrada: se toca una fila para ver el gráfico
    cont.innerHTML = `<div class="sg">
      <div class="sg-cab"><div><h2>Mi lista</h2><span>${L.length ? `${L.length} activo${L.length > 1 ? 's' : ''} · ${sesionLocal() ? 'guardada en tu cuenta' : 'guardada en este navegador'} · precios en vivo cada minuto` : 'Seguí acciones, bonos, CEDEARs, dólares, commodities y bitcoin en un solo lugar'}</span></div>
        <label class="sg-inicio"><input type="checkbox" id="sg-ini" ${inicioConLista() ? 'checked' : ''}> Usar como inicio</label></div>
      <label class="sg-buscar"><span aria-hidden="true">＋</span><input id="sg-add" list="sg-opc" placeholder="Agregar: ticker o nombre (GGAL, AL30, AAPL, bitcoin…)" autocomplete="off" aria-label="Agregar un activo a la lista"><datalist id="sg-opc"></datalist></label>
      ${L.length ? `<div class="sg-cuerpo">
        <div class="sg-lista" role="list"><div class="sg-tit"><span>Activo</span><span>Último</span><span>Día</span></div>
          ${L.map((id, k) => pintarFila(id, k) + (!ancho && id === sel ? `<div class="sg-det sg-det-movil">${detalle(id)}</div>` : '')).join('')}</div>
        ${ancho && sel ? `<div class="sg-det">${detalle(sel)}</div>` : ''}</div>`
      : `<div class="sg-vacia"><p>Tu lista está vacía. Agregá activos con el buscador de arriba o con el botón <b class="b-act-demo">+</b> de cada tabla.</p>
          <button type="button" class="boton" id="sg-sugerir">Empezar con una lista sugerida</button>
          <span>${LISTA_SUGERIDA.filter(id => S[id]).map(tickDe).join(' · ')}</span></div>`}
      </div>`;
    if (sel && (ancho || cont.querySelector('.sg-det-movil'))) grafico(sel);
  }
  // valores en vivo: se actualizan las filas y la cabecera del detalle sin redibujar el gráfico
  function refrescar() {
    if (cont.querySelector('.sg-add-foco') || document.activeElement === cont.querySelector('#sg-add')) return;
    cont.querySelectorAll('.sg-fila').forEach(f => { const h = pintarFila(f.dataset.sg); if (h) f.outerHTML = h; });
    const d = cont.querySelector('.sg-det-p'), a = sel && activo(sel);
    if (d && a) { const [v, u] = precioTxt(a); d.innerHTML = `<span class="n">${v}<small> ${esc(u)}</small></span><b class="n ${varCls(a)}">${varTxt(a)}</b>`; }
  }
  cont.addEventListener('click', ev => {
    const f = ev.target.closest('.sg-fila');
    if (f) { sel = (innerWidth <= 860 && sel === f.dataset.sg) ? null : f.dataset.sg; history.replaceState(null, '', sel && !inicio ? '#' + encodeURIComponent(sel) : location.pathname + location.search); pintar(); return; }
    const p = ev.target.closest('[data-per]'); if (p) { per = p.dataset.per; cont.querySelectorAll('.sg-per button').forEach(b => b.classList.toggle('on', b === p)); grafico(sel); return; }
    const q = ev.target.closest('[data-sgquitar]'); if (q) { alternarLista(q.dataset.sgquitar); return; }
    const al = ev.target.closest('[data-sgal]'); if (al) { abrirAlerta(al.dataset.sgal); return; }
    const fv = ev.target.closest('[data-sgfav]'); if (fv) { alternarFavorito(fv.dataset.sgfav); pintar(); return; }
    if (ev.target.id === 'sg-sugerir') guardarLista({ids: LISTA_SUGERIDA.filter(id => S[id])});
  });
  cont.addEventListener('keydown', ev => { const f = ev.target.closest('.sg-fila'); if (f && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); f.click(); } });
  cont.addEventListener('change', ev => {
    if (ev.target.id === 'sg-ini') { guardarLista({inicio: ev.target.checked ? 'lista' : 'resumen'}); return; }
    if (ev.target.id === 'sg-add') { const id = resolver(ev.target.value); if (!id) { ev.target.setCustomValidity('No encontré ese activo'); ev.target.reportValidity(); return; }
      // se redibuja después del evento: el campo todavía tiene el foco y no se puede reemplazar en medio del cambio
      ev.target.setCustomValidity(''); sel = id; setTimeout(() => { if (!enLista(id)) guardarLista({ids: [...lista(), id]}); else pintar(); }, 0); }
  });
  cont.addEventListener('focusin', ev => { if (ev.target.id === 'sg-add') { if (!Object.keys(UNIV).length) cargarUniverso().then(() => { cont.querySelector('#sg-opc').innerHTML = ''; datalist(); }); datalist(); } });
  // ordenar arrastrando
  cont.addEventListener('dragstart', ev => { const f = ev.target.closest('.sg-fila'); if (!f) return; arr = f.dataset.sg; f.classList.add('arr'); ev.dataTransfer.effectAllowed = 'move'; });
  cont.addEventListener('dragover', ev => { if (!arr) return; const f = ev.target.closest('.sg-fila'); if (f) { ev.preventDefault(); cont.querySelectorAll('.sg-fila').forEach(x => x.classList.toggle('sobre', x === f)); } });
  cont.addEventListener('drop', ev => { const f = ev.target.closest('.sg-fila'); if (!f || !arr) return; ev.preventDefault();
    const L = lista().filter(x => x !== arr); L.splice(L.indexOf(f.dataset.sg) + (ev.offsetY > f.offsetHeight / 2 ? 1 : 0), 0, arr); arr = null; guardarLista({ids: L}); });
  cont.addEventListener('dragend', () => { arr = null; cont.querySelectorAll('.sobre,.arr').forEach(x => x.classList.remove('sobre', 'arr')); });
  ['vivo', 'mundo', 'cartera'].forEach(e => document.addEventListener(e, refrescar));
  document.addEventListener('lista', pintar); document.addEventListener('favoritos', () => { if (cont.querySelector('[data-sgfav]')) pintar(); });
  let w0 = innerWidth > 860; addEventListener('resize', () => { if ((innerWidth > 860) !== w0) { w0 = !w0; pintar(); } });
  pintar();
  if (lista().some(esMk)) cargarUniverso().then(refrescar);
  return {pintar};
}

// ================================================================ ALERTAS DE PRECIO
// Se guardan en Supabase (tabla alertas) y las revisa cada minuto la función "alertas", que manda un aviso Web Push.
const MUNDO_SIM = Object.fromEntries(Object.entries(MUNDO_IDS).map(([s, id]) => [id, s]));
// Dónde se mira el precio de cada activo: IOL (BYMA), Yahoo ("mundo") o dólares y riesgo país
function fuenteAlerta(id) {
  const DOL = {dolar_mep: 'mep', dolar_ccl: 'ccl', dolar_blue: 'blue', tc_mayorista: 'mayorista', riesgo_pais: 'riesgo'};
  if (DOL[id]) return {fuente: 'dolar', simbolo: DOL[id]};
  if (esMk(id)) return {fuente: 'iol', simbolo: id.slice(3)};
  if (MUNDO_SIM[id]) return {fuente: 'mundo', simbolo: MUNDO_SIM[id]};
  if (/^us_acc_/.test(id) && S[id]?.ticker) return {fuente: 'mundo', simbolo: S[id].ticker};
  const base = /_(usd|ars)$/.test(id) ? baseInvertible(id) : id;
  if (S[base] && esByma(base)) {
    const mon = /_usd$/.test(id) ? 'MEP' : /_ars$/.test(id) ? 'ARS' : monedaDe(base) === 'USD' ? 'MEP' : 'ARS';
    const s = especie(raizDe(base), mon, esOnId(base)) || (mon === 'ARS' ? raizDe(base) : null);
    return s ? {fuente: 'iol', simbolo: s} : null;
  }
  return null;
}
const puedeAlerta = id => !!fuenteAlerta(id);
const COND_TXT = {mayor: 'suba a', menor: 'baje a', sube: 'suba en el día más de', baja: 'caiga en el día más de'};
function numLibre(t) {
  t = String(t || '').trim().replace(/[^\d.,-]/g, '');
  if (t.includes(',')) return parseFloat(t.replace(/\./g, '').replace(',', '.'));
  if (/^-?\d{1,3}(\.\d{3})+$/.test(t)) return parseFloat(t.replace(/\./g, ''));
  return parseFloat(t);
}
const alertaTxt = a => `${a.etiqueta.split(' · ')[0]} ${COND_TXT[a.condicion]} ${a.condicion === 'sube' || a.condicion === 'baja' ? fmtN(Math.abs(a.valor), 2) + '%' : (a.unidad === 'US$' ? 'US$ ' : a.unidad === '$' ? '$ ' : '') + fmtN(+a.valor, +a.valor >= 100 ? 2 : 4) + (a.unidad && !['US$', '$'].includes(a.unidad) ? ' ' + a.unidad : '')}`;

// Avisos en este dispositivo (Web Push). En iPhone solo funcionan con Colter agregado a la pantalla de inicio.
const pushPosible = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const esIOS = () => /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const enPantallaInicio = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
function estadoAvisos() {
  if (!pushPosible()) return esIOS() && !enPantallaInicio() ? 'ios' : 'no';
  return Notification.permission === 'granted' ? 'si' : Notification.permission === 'denied' ? 'bloqueado' : 'preguntar';
}
const b64aBytes = s => { const p = '='.repeat((4 - s.length % 4) % 4), b = atob((s + p).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from([...b].map(c => c.charCodeAt(0))); };
async function activarAvisos(permiso) {
  const ses = sesionLocal(); if (!ses || !pushPosible()) return false;
  const p = permiso || await Notification.requestPermission(); if (p !== 'granted') return false;
  try {
    const reg = await navigator.serviceWorker.register('sw.js'); await navigator.serviceWorker.ready;
    const {clave} = await fetch(SUPA_URL + '/functions/v1/alertas?vapid=1').then(r => r.json());
    let sub = await reg.pushManager.getSubscription();
    if (sub && sub.options?.applicationServerKey && btoa(String.fromCharCode(...new Uint8Array(sub.options.applicationServerKey))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '') !== clave) { await sub.unsubscribe(); sub = null; }
    sub ??= await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: b64aBytes(clave)});
    const j = sub.toJSON(), sb = await supa();
    await sb.from('push_subs').upsert({user_id: ses.user.id, endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth,
      dispositivo: (esIOS() ? 'iPhone' : /Android/.test(navigator.userAgent) ? 'Android' : 'Compu') + (enPantallaInicio() ? ' (app)' : '')}, {onConflict: 'endpoint'});
    return true;
  } catch (e) { console.warn('avisos', e); return false; }
}
function textoAvisos() {
  return {si: 'Los avisos están activados en este dispositivo.', preguntar: 'Al crear la alerta te vamos a pedir permiso para avisarte en este dispositivo.',
    bloqueado: 'Los avisos están bloqueados en este navegador: habilitalos en la configuración del sitio para recibirlos. La alerta igual queda guardada en Mi cuenta.',
    ios: 'En iPhone los avisos llegan solo si Colter está en la pantalla de inicio: abrí el sitio en Safari, tocá Compartir → "Agregar a pantalla de inicio" y entrá desde ese ícono. La alerta igual queda guardada.',
    no: 'Este navegador no recibe avisos. La alerta igual queda guardada en Mi cuenta y se marca cuando se cumple.'}[estadoAvisos()];
}

// Formulario para crear una alerta sobre un activo
function abrirAlerta(id) {
  cerrarMenuActivo();
  const a = activo(id), fa = fuenteAlerta(id); if (!a || !fa) return;
  const ses = sesionLocal(), [pv, uni] = precioTxt(a);
  document.querySelector('.al-fondo')?.remove();
  const d = document.createElement('div'); d.className = 'al-fondo';
  const unidad = /pb|puntos básicos/i.test(uni) ? 'pb' : uni;
  d.innerHTML = `<form class="al-modal" role="dialog" aria-modal="true" aria-labelledby="al-tit" novalidate>
    <div class="al-cab"><h3 id="al-tit">Alerta para ${esc(a.tick)}</h3><button type="button" class="al-x" aria-label="Cerrar">×</button></div>
    <p class="al-ahora">${esc(a.nombre)} · cotiza <b>${pv} ${esc(uni)}</b> <span class="${varCls(a)}">${varTxt(a)}</span></p>
    ${ses ? `<label class="al-lbl">Avisame cuando
        <select name="condicion"><option value="mayor">el precio suba a</option><option value="menor">el precio baje a</option>
          <option value="sube">suba en el día más de</option><option value="baja">caiga en el día más de</option></select></label>
      <div class="al-valor"><input name="valor" inputmode="decimal" autocomplete="off" required aria-label="Valor de la alerta"><span class="al-uni">${esc(unidad)}</span></div>
      <div class="al-rapidos" aria-label="Valores rápidos"></div>
      <p class="al-av">${textoAvisos()}</p>
      <p class="al-err" role="alert" hidden></p>
      <div class="al-pie"><button type="button" class="boton-sec al-x">Cancelar</button><button class="boton" type="submit">Crear alerta</button></div>`
    : `<p>Para recibir alertas tenés que ingresar con tu cuenta: así te avisamos aunque no tengas la página abierta.</p>
      <div class="al-pie"><button type="button" class="boton-sec al-x">Cancelar</button><a class="boton" href="cuenta.html">Ingresar o crear cuenta</a></div>`}
  </form>`;
  document.body.appendChild(d);
  const f = d.querySelector('form'), cerrar = () => d.remove();
  d.addEventListener('click', ev => { if (ev.target === d || ev.target.closest('.al-x')) cerrar(); });
  d.addEventListener('keydown', ev => { if (ev.key === 'Escape') cerrar(); });
  if (!ses) { d.querySelector('a.boton').focus(); return; }
  const tasa = a.m && esTasa(a.m), dec = a.p != null && Math.abs(a.p) < 10 ? 4 : 2;
  const rapidos = () => {
    const c = f.condicion.value, box = d.querySelector('.al-rapidos');
    if (c === 'sube' || c === 'baja') { box.innerHTML = [2, 3, 5, 10].map(x => `<button type="button" data-r="${x}">${x}%</button>`).join(''); f.valor.value = 3; d.querySelector('.al-uni').textContent = '%'; return; }
    d.querySelector('.al-uni').textContent = unidad;
    const pasos = tasa ? [0.25, 0.5, 1] : [2, 5, 10], sg = c === 'mayor' ? 1 : -1;
    box.innerHTML = a.p == null ? '' : pasos.map(x => { const v = tasa ? a.p + sg * x : a.p * (1 + sg * x / 100); return `<button type="button" data-r="${v}">${sg > 0 ? '+' : '−'}${fmtN(x, tasa ? 2 : 0)}${tasa ? ' pp' : '%'}</button>`; }).join('');
    if (a.p != null) f.valor.value = fmtN(tasa ? a.p + sg * pasos[0] : a.p * (1 + sg * pasos[1] / 100), dec);
  };
  f.condicion.onchange = rapidos; rapidos();
  d.querySelector('.al-rapidos').onclick = ev => { const b = ev.target.closest('[data-r]'); if (!b) return;
    f.valor.value = ['sube', 'baja'].includes(f.condicion.value) ? b.dataset.r : fmtN(+b.dataset.r, dec); f.valor.focus(); };
  setTimeout(() => f.valor.select(), 0);
  f.onsubmit = async ev => {
    ev.preventDefault();
    const err = d.querySelector('.al-err'), v = numLibre(f.valor.value), c = f.condicion.value;
    if (!(isFinite(v)) || (['sube', 'baja'].includes(c) ? v <= 0 : v < 0)) { err.hidden = false; err.textContent = 'Escribí un número válido.'; return; }
    const permiso = estadoAvisos() === 'preguntar' ? Notification.requestPermission() : null;   // se pide dentro del clic
    f.querySelector('[type=submit]').disabled = true; err.hidden = true;
    try {
      const sb = await supa();
      const {error} = await sb.from('alertas').insert({activo: id, etiqueta: `${a.tick} · ${a.nombre}`, fuente: fa.fuente, simbolo: fa.simbolo, condicion: c,
        valor: ['sube', 'baja'].includes(c) ? Math.abs(v) : v, unidad: ['sube', 'baja'].includes(c) ? '%' : unidad, url: S[id] ? urlSerie(id) : 'lista.html#' + encodeURIComponent(id)});
      if (error) throw error;
      const ok = permiso ? await activarAvisos(await permiso) : estadoAvisos() === 'si' ? await activarAvisos('granted') : false;
      const ya = (c === 'mayor' && a.p != null && a.p >= v) || (c === 'menor' && a.p != null && a.p <= v);
      f.innerHTML = `<div class="al-cab"><h3>Alerta creada</h3><button type="button" class="al-x" aria-label="Cerrar">×</button></div>
        <p>${esc(alertaTxt({etiqueta: a.tick, condicion: c, valor: v, unidad: ['sube', 'baja'].includes(c) ? '%' : unidad}))}.</p>
        ${ya ? '<p class="al-av">Ojo: el precio de ahora ya cumple la condición, así que el aviso va a llegar en el próximo minuto.</p>' : ''}
        <p class="al-av">${ok || estadoAvisos() === 'si' ? 'Te avisamos en este dispositivo. Cada alerta suena una vez y después queda desactivada.' : textoAvisos()}</p>
        <div class="al-pie"><a class="boton-sec" href="cuenta.html#alertas">Ver mis alertas</a><button type="button" class="boton al-x">Listo</button></div>`;
      document.dispatchEvent(new CustomEvent('alertas'));
    } catch (e) { err.hidden = false; err.textContent = 'No se pudo guardar la alerta. Probá de nuevo en un rato.'; f.querySelector('[type=submit]').disabled = false; }
  };
}

// ================================================================ ESTILO EDITORIAL
// Rótulos y encabezados de tabla en minúscula normal (no en MAYÚSCULAS ESPACIADAS), respetando siglas. Muchas tablas
// se arman con código, así que se normalizan al aparecer en la página.
const SIGLAS = new Set(['TIR', 'CER', 'MEP', 'CCL', 'ON', 'ONS', 'US$', 'U$S', 'VN', 'IPC', 'REM', 'BCRA', 'INDEC', 'EE.UU.', 'CEDEAR', 'CEDEARS', 'TNA', 'TEA', 'TEM',
  'PBI', 'EMAE', 'YTD', 'BADLAR', 'TAMAR', 'UVA', 'CABA', 'GBA', 'NY', 'BYMA', 'IOL', 'A3', 'DM', 'AL30', 'GD30', 'S&P', 'FCI', 'CNV', 'AFIP', 'ARCA', 'II', 'III', 'IV']);
const PALABRA_ESP = {FED: 'Fed'};
function aOracion(t) {
  let primera = true;
  return t.replace(/[^\s·]+/g, w => {
    const nucleo = w.replace(/^[(¿¡"']+|[)?!:,.;"']+$/g, ''), up = nucleo.toUpperCase();
    let r = SIGLAS.has(up) || /\d/.test(nucleo) && /[A-Z]/.test(nucleo) ? w : PALABRA_ESP[up] ? w.replace(nucleo, PALABRA_ESP[up]) : w.toLowerCase();
    if (primera && /[a-záéíóúñ]/i.test(r)) { r = r.replace(/[a-záéíóúñ]/, c => c.toUpperCase()); primera = false; }
    return r;
  });
}
function normalizarRotulos(raiz = document) {
  raiz.querySelectorAll?.('thead th, .rotulo, .sg-tit span').forEach(el => {
    if (el.dataset.norm) return;
    for (const n of el.childNodes) if (n.nodeType === 3) { const t = n.textContent; if (/[A-ZÁÉÍÓÚÑ]{3,}/.test(t) && t === t.toUpperCase()) n.textContent = aOracion(t); }
    el.dataset.norm = 1;
  });
}
if (typeof MutationObserver !== 'undefined') {
  let pend = false;
  const obs = new MutationObserver(() => { if (pend) return; pend = true; requestAnimationFrame(() => { pend = false; normalizarRotulos(); }); });
  const iniciar = () => { normalizarRotulos(); obs.observe(document.body, {childList: true, subtree: true}); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar); else iniciar();
}
// Gráficos: la misma letra que el resto del sitio, grilla tenue y barras finas
if (window.Chart) {
  Chart.defaults.font.family = "'Schibsted Grotesk', system-ui, sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = '#7A8496';
  Chart.defaults.borderColor = 'rgba(30,36,48,.07)';
  Chart.defaults.datasets.bar.maxBarThickness = 16;
  Chart.defaults.plugins.legend.labels.boxWidth = 12;
  Chart.defaults.plugins.legend.labels.boxHeight = 3;
}

// ================================================================ ÍNDICE RÁPIDO
// Barra fija con la sección actual y, al tocarla, un panel con todas las secciones y sus elementos en miniatura
// (valor y variación), con buscador. Se salta a cualquier lado sin bajar a mano.
// o.grupos: array o función que devuelve [{id, nombre, desc?, ir(), items: [{nombre, sub?, valor?, unidad?, varTxt?, varCls?, ir() | href | alternar()}]}]
// Opcionales: donde (contenedor), etiqueta() (texto de la barra), flechas, planos (cada grupo es una tarjeta), marcado(it), pie() (html al pie del panel)
function armarIndiceRapido(o) {
  const {titulo, actual} = o, flechas = o.flechas !== false;
  const G = () => typeof o.grupos === 'function' ? o.grupos() : o.grupos;
  const cont = o.donde || document.querySelector('main'); if (!cont || !G().length) return;
  document.body.classList.add('con-ir');
  const ajustarAlto = () => { const h = document.querySelector('header.top'); document.documentElement.style.setProperty('--alto-cab', (h ? h.offsetHeight : 0) + 'px'); };
  ajustarAlto(); addEventListener('resize', ajustarAlto);
  const bar = document.createElement('div'); bar.className = 'ir-barra' + (flechas ? '' : ' sin-flechas');
  bar.innerHTML = `<div class="ir-in"><button type="button" class="ir-ant" aria-label="Anterior">‹</button>
    <button type="button" class="ir-abrir" aria-haspopup="dialog" aria-expanded="false"><svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1" y="1" width="6" height="6" rx="1"/><rect x="9" y="1" width="6" height="6" rx="1"/><rect x="1" y="9" width="6" height="6" rx="1"/><rect x="9" y="9" width="6" height="6" rx="1"/></svg>
      <span class="ir-tit">${esc(titulo)}</span><span class="ir-sep">/</span><b class="ir-act"></b><span class="ir-flecha" aria-hidden="true">▾</span></button>
    <button type="button" class="ir-sig" aria-label="Siguiente">›</button><span class="ir-cuenta"></span></div>`;
  cont.insertBefore(bar, cont.firstChild);
  const panel = document.createElement('div'); panel.className = 'ir-panel'; panel.hidden = true; panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Índice de ' + titulo);
  document.body.appendChild(panel);
  const cuenta = () => { const g = G(), n = g.reduce((k, x) => k + x.items.length, 0);
    return o.planos ? `${g.length} ${o.unidadPlano || 'secciones'}` : n ? `${g.length} secciones · ${n} series` : `${g.length} secciones`; };
  const tile = (it, gi, ii) => `<button type="button" class="ir-tile${o.marcado && o.marcado(it) ? ' marcado' : ''}" data-g="${gi}" data-i="${ii}">
      <span class="ir-n">${esc(it.nombre)}</span>${it.sub ? `<span class="ir-s">${esc(it.sub)}</span>` : ''}
      ${it.valor != null ? `<span class="ir-v n">${it.valor}${it.unidad ? `<small> ${esc(it.unidad)}</small>` : ''}${it.varTxt ? ` <i class="${it.varCls || ''}">${it.varTxt}</i>` : ''}</span>` : ''}</button>`;
  let filtro = '', grupoSel = null, cache = null;
  function pintar() {
    const grupos = cache = G(), q = normT(filtro), act = actual ? actual() : null;
    let cuerpo;
    if (o.planos) {
      const gs = grupos.map((g, gi) => [g, gi]).filter(([g]) => !q || normT(g.nombre + ' ' + (g.desc || '')).includes(q));
      cuerpo = gs.length ? `<div class="ir-planos">${gs.map(([g, gi]) => `<button type="button" class="ir-plano${g.id === act ? ' on' : ''}" data-g="${gi}">
        <b>${esc(g.nombre)}</b>${g.desc ? `<span>${esc(g.desc)}</span>` : ''}${g.res ? `<span class="ir-res">${esc(g.res)}</span>` : ''}<em>${g.id === act ? 'Estás acá' : 'Abrir →'}</em></button>`).join('')}</div>` : '';
    } else {
      cuerpo = grupos.map((g, gi) => {
        if (grupoSel != null && grupoSel !== gi) return '';
        const its = g.items.map((it, ii) => [it, ii]).filter(([it]) => !q || normT(it.nombre + ' ' + (it.sub || '') + ' ' + g.nombre).includes(q));
        if (q && !its.length && !normT(g.nombre).includes(q)) return '';
        return `<section class="ir-g${g.id === act ? ' on' : ''}"><button type="button" class="ir-gcab" data-g="${gi}"${g.ir ? '' : ' disabled'}><b>${esc(g.nombre)}</b>${g.desc ? `<span>${esc(g.desc)}</span>` : ''}${g.ir ? '<em>Ir a la sección →</em>' : ''}</button>
          ${its.length ? `<div class="ir-tiles">${its.map(([it, ii]) => tile(it, gi, ii)).join('')}</div>` : ''}</section>`;
      }).join('');
    }
    const sc = panel.querySelector('.ir-cuerpo'), top = sc ? sc.scrollTop : 0;
    panel.innerHTML = `<div class="ir-caja"><div class="ir-cab"><label class="ir-buscar"><svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5"/><path d="M11 11l4 4"/></svg>
        <input type="search" placeholder="Buscar en ${esc(titulo)}…" value="${esc(filtro)}" aria-label="Buscar en ${esc(titulo)}"></label><button type="button" class="ir-cerrar" aria-label="Cerrar">×</button></div>
      ${o.planos ? '' : `<div class="ir-secs" role="tablist"><button type="button" data-sel="" class="${grupoSel == null ? 'on' : ''}">Todo</button>${grupos.map((g, gi) => `<button type="button" data-sel="${gi}" class="${grupoSel === gi ? 'on' : ''}">${esc(g.nombre)}</button>`).join('')}</div>`}
      <div class="ir-cuerpo">${cuerpo || '<p class="ir-nada">No encontré nada con ese nombre.</p>'}</div>${o.pie ? `<div class="ir-pie">${o.pie()}</div>` : ''}</div>`;
    if (sc) panel.querySelector('.ir-cuerpo').scrollTop = top;
  }
  function abrir() { filtro = ''; pintar(); panel.querySelector('.ir-cuerpo').scrollTop = 0; panel.hidden = false; document.body.classList.add('ir-abierto'); bar.querySelector('.ir-abrir').setAttribute('aria-expanded', 'true');
    const s = panel.querySelector(`.ir-secs [data-sel="${grupoSel ?? ''}"]`); s && s.scrollIntoView({inline: 'center', block: 'nearest'});
    if (innerWidth > 760) setTimeout(() => panel.querySelector('input').focus(), 0); }
  function cerrar() { if (panel.hidden) return; panel.hidden = true; document.body.classList.remove('ir-abierto'); bar.querySelector('.ir-abrir').setAttribute('aria-expanded', 'false'); refrescar(); }
  bar.querySelector('.ir-abrir').onclick = () => panel.hidden ? abrir() : cerrar();
  const mover = d => { const g = G(), k = g.findIndex(x => x.id === actual()), j = Math.min(g.length - 1, Math.max(0, k + d)); if (j !== k && g[j].ir) g[j].ir(); };
  bar.querySelector('.ir-ant').onclick = () => mover(-1); bar.querySelector('.ir-sig').onclick = () => mover(1);
  panel.addEventListener('click', ev => {
    if (ev.target === panel || ev.target.closest('.ir-cerrar') || ev.target.closest('[data-ir-cerrar]')) return cerrar();
    const s = ev.target.closest('[data-sel]'); if (s) { grupoSel = s.dataset.sel === '' ? null : +s.dataset.sel; pintar(); return; }
    const gc = ev.target.closest('.ir-gcab, .ir-plano'); if (gc) { const g = cache[+gc.dataset.g]; if (g.ir) { cerrar(); g.ir(); } return; }
    const t = ev.target.closest('.ir-tile'); if (t) { const it = cache[+t.dataset.g].items[+t.dataset.i];
      if (it.alternar) { it.alternar(); pintar(); refrescar(); return; }
      cerrar(); if (it.ir) it.ir(); else if (it.href) location.href = it.href; }
  });
  panel.addEventListener('input', ev => { if (ev.target.type === 'search') { filtro = ev.target.value; const pos = ev.target.selectionStart; pintar(); const i = panel.querySelector('input'); i.focus(); i.setSelectionRange(pos, pos); } });
  document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !panel.hidden) cerrar(); });
  function refrescar() {
    const g = G(), cur = actual ? g.find(x => x.id === actual()) : null;
    bar.querySelector('.ir-act').textContent = o.etiqueta ? o.etiqueta() : cur ? cur.nombre : '';
    bar.querySelector('.ir-cuenta').textContent = cuenta();
    const k = g.indexOf(cur); bar.querySelector('.ir-ant').disabled = k <= 0; bar.querySelector('.ir-sig').disabled = k < 0 || k >= g.length - 1;
  }
  addEventListener('hashchange', () => setTimeout(refrescar, 0)); refrescar();
  ['vivo', 'mundo'].forEach(e => document.addEventListener(e, () => { if (!panel.hidden) pintar(); }));
  return {refrescar, abrir, cerrar, barra: bar};
}
function indiceDeSecciones(titulo, extra = {}) {
  const secs = [...document.querySelectorAll('main section#hoy, main section.tema')];
  const nombreSec = s => s.id === 'hoy' ? 'Resumen' : (s.querySelector('.tema-cab h2, h2')?.textContent || s.id).trim();
  const descSec = s => (s.querySelector('.tema-cab .intro')?.textContent || '').trim();
  const grupos = secs.map(s => {
    const ids = [...new Set([...(extra[s.id] || []), ...[...s.querySelectorAll('[data-id]')].map(e => e.dataset.id), ...[...s.querySelectorAll('a[href*="serie.html?id="]')].map(a => new URL(a.href).searchParams.get('id'))])].filter(id => S[id] && S[id].ultimo != null);
    return {id: s.id, nombre: nombreSec(s), desc: descSec(s), ir: () => { location.hash = s.id; },
      items: ids.map(id => { const a = activo(id), m = S[id], [v, u] = valor(id);
        return {id, nombre: m.nombre.replace(/\s*\(([A-Z0-9.\-]+)\)\s*$/, ''), sub: m.ticker || '', valor: v, unidad: u,
          varTxt: a && a.v != null ? varTxt(a) : '', varCls: a ? varCls(a) : '', href: urlSerie(id)}; })};
  });
  return armarIndiceRapido({titulo, grupos, actual: () => { const s = secs.find(x => !x.hidden); return s ? s.id : grupos[0].id; }});
}
