// Alertas de precio. La llama pg_cron cada minuto: revisa las alertas activas contra los precios en vivo y, si se
// cumple la condición, la desactiva y manda un aviso Web Push a los dispositivos del usuario.
// GET ?vapid=1 devuelve la clave pública para suscribirse. Las claves VAPID se generan acá la primera vez y se guardan
// en config_privada: no pasan por ningún chat ni archivo.
// Precios: las funciones "cotizaciones" (IOL) y "mundo" (Yahoo), DolarAPI (blue) y Ámbito (mayorista y riesgo país).
import {createClient} from 'https://esm.sh/@supabase/supabase-js@2';
import webpush from 'npm:web-push@3.6.7';

const CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'authorization, apikey, content-type'};
const URL_SB = Deno.env.get('SUPABASE_URL')!;
const sb = createClient(URL_SB, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!);
const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), {status, headers: {...CORS, 'Content-Type': 'application/json'}});

async function vapid() {
  const {data} = await sb.from('config_privada').select('valor').eq('clave', 'vapid').maybeSingle();
  if (data?.valor?.publicKey) return data.valor as {publicKey: string, privateKey: string};
  const k = webpush.generateVAPIDKeys();
  const {error} = await sb.from('config_privada').insert({clave: 'vapid', valor: {publicKey: k.publicKey, privateKey: k.privateKey}});
  const {data: d2, error: e2} = await sb.from('config_privada').select('valor').eq('clave', 'vapid').maybeSingle();   // por si otra llamada ganó
  if (!d2?.valor?.publicKey) throw new Error('no se pudieron guardar las claves de aviso: ' + (error?.message || e2?.message || 'sin detalle'));
  return d2.valor as {publicKey: string, privateKey: string};
}

const horaAR = () => { const d = new Date(Date.now() - 3 * 3600e3); return {dia: d.getUTCDay(), min: d.getUTCHours() * 60 + d.getUTCMinutes()}; };
const ruedaAR = () => { const h = horaAR(); return h.dia >= 1 && h.dia <= 5 && h.min >= 11 * 60 && h.min <= 17 * 60 + 5; };
const num = (x: unknown) => parseFloat(String(x).replace(/\./g, '').replace(',', '.'));
const getJ = (u: string) => fetch(u, {headers: {'User-Agent': 'Mozilla/5.0'}}).then(r => r.ok ? r.json() : null).catch(() => null);

async function precios(fuentes: Set<string>) {
  const out: {iol?: any, mundo?: any, dolar?: Record<string, {p: number, v: number | null, abierto: boolean}>} = {};
  const tareas: Promise<void>[] = [];
  if (fuentes.has('iol') || fuentes.has('dolar')) tareas.push(getJ(URL_SB + '/functions/v1/cotizaciones').then(d => { out.iol = d?.precios ?? null; }));
  if (fuentes.has('mundo')) tareas.push(getJ(URL_SB + '/functions/v1/mundo').then(d => { out.mundo = d ?? null; }));
  let blue: any = null, may: any = null, rp: any = null;
  if (fuentes.has('dolar')) tareas.push(
    getJ('https://dolarapi.com/v1/dolares/blue').then(d => { blue = d; }),
    getJ('https://mercados.ambito.com//dolar/mayorista/variacion').then(d => { may = d; }),
    getJ('https://mercados.ambito.com//riesgopais/variacion').then(d => { rp = d; }));
  await Promise.all(tareas);
  if (fuentes.has('dolar')) {
    const D: Record<string, {p: number, v: number | null, abierto: boolean}> = {}, I = out.iol || {}, r = ruedaAR();
    const par = (a: string, b: string) => I[a]?.p > 0 && I[b]?.p > 0 ? {p: I[a].p / I[b].p, v: ((1 + (I[a].v || 0) / 100) / (1 + (I[b].v || 0) / 100) - 1) * 100, abierto: r} : null;
    const mep = par('AL30', 'AL30D'), ccl = par('AL30', 'AL30C');
    if (mep) D.mep = mep; if (ccl) D.ccl = ccl;
    if (blue?.venta) D.blue = {p: +blue.venta, v: null, abierto: true};
    if (may?.venta) D.mayorista = {p: num(may.venta), v: num(may.variacion), abierto: r};
    if (rp?.ultimo) D.riesgo = {p: num(rp.ultimo), v: num(rp.variacion), abierto: r};
    out.dolar = D;
  }
  return out;
}

function precioDe(a: any, P: Awaited<ReturnType<typeof precios>>): {p: number, v: number | null, abierto: boolean} | null {
  if (a.fuente === 'iol') { const x = P.iol?.[a.simbolo]; return x?.p > 0 ? {p: x.p, v: x.v ?? null, abierto: ruedaAR()} : null; }
  if (a.fuente === 'mundo') { const x = P.mundo?.precios?.[a.simbolo]; if (!(x?.p > 0)) return null;
    const fresco = x.ts && Date.now() / 1000 - x.ts < 20 * 60; return {p: x.p, v: x.v ?? null, abierto: !!fresco}; }
  if (a.fuente === 'dolar') return P.dolar?.[a.simbolo] ?? null;
  return null;
}
const fmt = (v: number, u: string) => (u === 'US$' ? 'US$ ' : u === '$' ? '$ ' : '') + v.toLocaleString('es-AR', {maximumFractionDigits: Math.abs(v) >= 100 ? 2 : 4})
  + (u && !['US$', '$'].includes(u) ? ' ' + u : '');
function cumple(a: any, x: {p: number, v: number | null, abierto: boolean}) {
  const val = +a.valor;
  if (a.condicion === 'mayor') return x.p >= val;
  if (a.condicion === 'menor') return x.p <= val;
  if (x.v == null || !x.abierto) return false;   // las de variación del día solo con el mercado abierto
  return a.condicion === 'sube' ? x.v >= Math.abs(val) : x.v <= -Math.abs(val);
}
function mensaje(a: any, x: {p: number, v: number | null}) {
  const tk = String(a.etiqueta).split(' · ')[0], v = x.v == null ? '' : ` (${x.v >= 0 ? '+' : ''}${x.v.toFixed(2).replace('.', ',')}% en el día)`;
  const titulo = a.condicion === 'mayor' ? `${tk} llegó a ${fmt(+a.valor, a.unidad)}` : a.condicion === 'menor' ? `${tk} bajó a ${fmt(+a.valor, a.unidad)}`
    : a.condicion === 'sube' ? `${tk} sube más de ${a.valor}% hoy` : `${tk} cae más de ${Math.abs(a.valor)}% hoy`;
  return {title: titulo, body: `Cotiza ${fmt(x.p, a.unidad)}${v}. ${a.etiqueta}`, url: a.url || 'cuenta.html#alertas', tag: 'alerta-' + a.id};
}

async function revisar() {
  // a lo sumo una revisión cada 45 segundos, aunque llamen más seguido
  const {data: ult} = await sb.from('config_privada').select('valor').eq('clave', 'ultima_revision').maybeSingle();
  if (ult?.valor?.t && Date.now() - ult.valor.t < 45_000) return {omitida: true};
  await sb.from('config_privada').upsert({clave: 'ultima_revision', valor: {t: Date.now()}});
  const {data: alertas} = await sb.from('alertas').select('*').eq('activa', true).limit(5000);
  if (!alertas?.length) return {activas: 0};
  const P = await precios(new Set(alertas.map(a => a.fuente)));
  const disparadas = [];
  for (const a of alertas) { const x = precioDe(a, P); if (x && cumple(a, x)) disparadas.push({a, x}); }
  if (!disparadas.length) return {activas: alertas.length, disparadas: 0};
  const K = await vapid();
  webpush.setVapidDetails('mailto:alejocolter@gmail.com', K.publicKey, K.privateKey);
  const usuarios = [...new Set(disparadas.map(d => d.a.user_id))];
  const {data: subs} = await sb.from('push_subs').select('*').in('user_id', usuarios);
  let enviados = 0;
  for (const {a, x} of disparadas) {
    await sb.from('alertas').update({activa: false, disparada_en: new Date().toISOString(), precio_disparo: x.p}).eq('id', a.id);
    const msj = JSON.stringify(mensaje(a, x));
    for (const s of (subs || []).filter(s => s.user_id === a.user_id)) {
      try { await webpush.sendNotification({endpoint: s.endpoint, keys: {p256dh: s.p256dh, auth: s.auth}}, msj, {TTL: 3600}); enviados++; }
      catch (e) { const c = (e as {statusCode?: number}).statusCode; if (c === 404 || c === 410) await sb.from('push_subs').delete().eq('id', s.id); }
    }
  }
  return {activas: alertas.length, disparadas: disparadas.length, enviados};
}

Deno.serve(async req => {
  if (req.method === 'OPTIONS') return new Response('ok', {headers: CORS});
  try {
    const u = new URL(req.url);
    if (u.searchParams.get('vapid')) return json({clave: (await vapid()).publicKey});
    return json(await revisar());
  } catch (e) { return json({error: String((e as Error).message ?? e)}, 500); }
});
