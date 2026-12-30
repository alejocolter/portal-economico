// Cotizaciones internacionales en vivo (Yahoo Finance): las 50 empresas más grandes del S&P 500, índices de Wall Street,
// rendimientos del Tesoro, bitcoin y futuros de fondos federales (la tasa de la Fed que espera el mercado mes a mes).
// No usa secretos de terceros. Respuesta: {t, fuente, estado, top: [símbolos por capitalización], precios: {SIM: {p, v, c, n, cap, pre, post}}}.
// Se guarda 60 segundos en memoria y en la tabla cotizaciones_cache (clave "mundo"): Yahoo recibe a lo sumo una ronda por minuto.
import {createClient} from 'https://esm.sh/@supabase/supabase-js@2';

const CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'authorization, apikey, content-type'};
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36';
const sb = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!);
// Candidatas: las más grandes del S&P 500. Se ordenan por capitalización en cada consulta y se toman las primeras 50.
const ACCIONES = ('NVDA MSFT AAPL GOOGL AMZN META AVGO TSLA BRK-B LLY JPM WMT V ORCL MA XOM NFLX COST JNJ PLTR HD ABBV BAC PG AMD UNH KO GE CVX ' +
  'CSCO WFC IBM TMUS PM MS CRM GS ABT AXP MCD LIN MRK INTU DIS RTX T CAT NOW PEP UBER VZ BX TMO BKNG ISRG C QCOM SCHW MU ANET GEV AMAT ' +
  'LRCX BA TXN SPGI ADBE PGR BLK NEE KLAC APH INTC APP').split(' ');
const OTROS = ['^GSPC', '^IXIC', '^DJI', '^VIX', 'DX-Y.NYB', '^IRX', '^FVX', '^TNX', '^TYX', 'BTC-USD', 'ETH-USD', 'GC=F', 'SI=F', 'CL=F', 'BZ=F'];
// Futuros de fondos federales de los próximos 13 meses (ZQ + letra del mes + año): tasa esperada = 100 − precio
function futurosFed() {
  const L = 'FGHJKMNQUVXZ', d = new Date(), out: string[] = [];
  for (let i = 0; i < 13; i++) { const m = (d.getUTCMonth() + i) % 12, a = d.getUTCFullYear() + Math.floor((d.getUTCMonth() + i) / 12);
    out.push(`ZQ${L[m]}${String(a).slice(2)}.CBT`); }
  return out;
}
let cookie = '', crumb = '', crumbT = 0, memoria: {t: number, cuerpo: string} | null = null;

let pidiendo: Promise<void> | null = null;   // una sola renovación a la vez: cookie y crumb tienen que ser del mismo par
function credencial(forzar = false): Promise<void> {
  if (crumb && !forzar && Date.now() - crumbT < 6 * 3600e3) return Promise.resolve();
  return pidiendo ??= renovar().finally(() => { pidiendo = null; });
}
async function renovar() {
  const r = await fetch('https://fc.yahoo.com/', {headers: {'User-Agent': UA}, redirect: 'manual'});
  cookie = r.headers.getSetCookie().map(c => c.split(';')[0]).join('; ');
  await r.body?.cancel();
  const c = await fetch('https://query1.finance.yahoo.com/v1/test/getcrumb', {headers: {'User-Agent': UA, Cookie: cookie}});
  crumb = (await c.text()).trim(); crumbT = Date.now();
  if (!crumb || crumb.length > 40 || crumb.includes('<')) throw new Error('Yahoo no entregó la credencial');
}
async function cotizar(simbolos: string[]) {
  const campos = 'symbol,shortName,regularMarketPrice,regularMarketChange,regularMarketChangePercent,marketCap,marketState,preMarketPrice,preMarketChangePercent,postMarketPrice,postMarketChangePercent,regularMarketTime';
  for (let intento = 0; intento < 2; intento++) {
    await credencial(intento > 0);
    const u = `https://query1.finance.yahoo.com/v7/finance/quote?symbols=${encodeURIComponent(simbolos.join(','))}&fields=${campos}&crumb=${encodeURIComponent(crumb)}`;
    const r = await fetch(u, {headers: {'User-Agent': UA, Cookie: cookie}});
    if (r.status === 401 || r.status === 403) { await r.body?.cancel(); continue; }
    if (!r.ok) throw new Error('Yahoo respondió ' + r.status);
    return (await r.json())?.quoteResponse?.result ?? [];
  }
  throw new Error('Yahoo rechazó la consulta');
}
async function consultar() {
  const lotes = [ACCIONES.slice(0, 40), ACCIONES.slice(40), [...OTROS, ...futurosFed()]];
  const res = (await Promise.all(lotes.map(cotizar))).flat();
  const precios: Record<string, Record<string, unknown>> = {};
  let estado = '';
  for (const q of res) {
    const s = String(q.symbol ?? ''), p = +(q.regularMarketPrice ?? 0);
    if (!s || !(p > 0)) continue;
    const x: Record<string, unknown> = {p, v: +(q.regularMarketChangePercent ?? 0), c: +(q.regularMarketChange ?? 0), n: q.shortName ?? '', ts: q.regularMarketTime ?? 0};
    if (q.marketCap) x.cap = q.marketCap;
    if (q.preMarketPrice) { x.pre = q.preMarketPrice; x.prev = q.preMarketChangePercent; }
    if (q.postMarketPrice) { x.post = q.postMarketPrice; x.postv = q.postMarketChangePercent; }
    precios[s] = x;
    if (s === 'AAPL') estado = q.marketState ?? '';
  }
  const top = ACCIONES.filter(s => precios[s]?.cap).sort((a, b) => (precios[b].cap as number) - (precios[a].cap as number)).slice(0, 50);
  return {t: new Date().toISOString(), fuente: 'Yahoo Finance', estado, top, futuros: futurosFed().filter(s => precios[s]), precios, n: Object.keys(precios).length};
}

Deno.serve(async req => {
  if (req.method === 'OPTIONS') return new Response('ok', {headers: CORS});
  const responder = (cuerpo: string, edad = 0) => new Response(cuerpo, {headers: {...CORS, 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${Math.max(5, 60 - edad)}`}});
  try {
    if (memoria && Date.now() - memoria.t < 60_000) return responder(memoria.cuerpo, (Date.now() - memoria.t) / 1000 | 0);
    const {data} = await sb.from('cotizaciones_cache').select('datos, t').eq('clave', 'mundo').maybeSingle();
    if (data && Date.now() - Date.parse(data.t) < 60_000) { memoria = {t: Date.parse(data.t), cuerpo: JSON.stringify(data.datos)}; return responder(memoria.cuerpo); }
    const datos = await consultar();
    if (datos.n < 20) throw new Error('Yahoo devolvió pocos precios');
    memoria = {t: Date.now(), cuerpo: JSON.stringify(datos)};
    await sb.from('cotizaciones_cache').upsert({clave: 'mundo', datos, t: new Date().toISOString()});
    return responder(memoria.cuerpo);
  } catch (e) {
    if (memoria) return responder(memoria.cuerpo);
    { const {data} = await sb.from('cotizaciones_cache').select('datos').eq('clave', 'mundo').maybeSingle(); if (data) return responder(JSON.stringify(data.datos)); }
    return new Response(JSON.stringify({error: String((e as Error).message ?? e)}), {status: 502, headers: {...CORS, 'Content-Type': 'application/json'}});
  }
});
