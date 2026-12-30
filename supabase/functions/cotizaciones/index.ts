// Cotizaciones en vivo desde la API de IOL Inversiones (api.iolinversiones.com).
// Solo lectura: esta función no tiene ninguna llamada para operar, ver saldos ni posiciones.
// Secretos que se cargan en Supabase (Edge Functions → Secrets): IOL_USUARIO, IOL_CLAVE.
// Respuesta: {t, fuente, precios: {SIMBOLO: {p, v}}} con p = último precio y v = variación % del día (plazo 24 h).
// Se guarda 60 segundos en memoria y en la tabla cotizaciones_cache: IOL recibe a lo sumo una ronda de consultas por minuto.
import {createClient} from 'https://esm.sh/@supabase/supabase-js@2';

const API = 'https://api.iolinversiones.com';
const TIPOS = /accion|cedear|bono|letra|obligac|titulo/i;   // tipos de activo que usa el portal
const CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'authorization, apikey, content-type'};
const sb = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!);
let token = '', refresco = '', vence = 0, memoria: {t: number, cuerpo: string} | null = null;
let paneles: {tipo: string, panel: string}[] = [], panelesT = 0;

// Todas las respuestas vienen como {meta, data, error}
async function pedir(ruta: string, init: RequestInit = {}) {
  const r = await fetch(API + ruta, {...init, headers: {'Content-Type': 'application/json', ...(token ? {Authorization: `Bearer ${token}`} : {}), ...(init.headers ?? {})}});
  const j = await r.json().catch(() => null);
  if (!r.ok || !j || j.error) throw new Error(`${ruta}: ${r.status} ${j?.error?.message ?? ''}`.trim());
  return j.data;
}
async function entrar() {
  if (token && Date.now() < vence) return;
  const cuerpo = refresco ? {grant_type: 'refresh_token', refresh_token: refresco}
    : {grant_type: 'password', username: Deno.env.get('IOL_USUARIO') ?? '', password: Deno.env.get('IOL_CLAVE') ?? ''};
  token = '';
  let d;
  try { d = await pedir('/auth/token', {method: 'POST', body: JSON.stringify(cuerpo)}); }
  catch (e) { if (!refresco) throw new Error('IOL no aceptó el ingreso: ' + (e as Error).message); refresco = ''; return entrar(); }
  token = d.access_token; refresco = d.refresh_token ?? ''; vence = Date.now() + Math.max(60, (d.expires_in ?? 900) - 60) * 1000;
}
// Tipos de activo y paneles del mercado argentino (se buscan una vez por día)
async function buscarPaneles() {
  if (paneles.length && Date.now() - panelesT < 864e5) return paneles;
  const tipos = (await pedir('/broker/assets/types?country=AR')).filter((t: any) => TIPOS.test(t.id + ' ' + t.name));
  const lista: {tipo: string, panel: string}[] = [];
  for (const t of tipos) for (const p of await pedir(`/broker/assets/panels?country=AR&asset_type=${encodeURIComponent(t.id)}`))
    lista.push({tipo: t.id, panel: p.id});
  paneles = lista; panelesT = Date.now(); return lista;
}
async function consultar() {
  await entrar();
  const lista = await buscarPaneles(), precios: Record<string, {p: number, v: number, n?: string, m?: string, k?: string}> = {};
  const res = await Promise.allSettled(lista.map(x => pedir(`/broker/market-data/screener?country=AR&asset_type=${encodeURIComponent(x.tipo)}&panel=${encodeURIComponent(x.panel)}&term=T1`)));
  // n = nombre, m = moneda de cotización, k = tipo de activo (acciones, cedears, bonos…)
  res.forEach((x, i) => { if (x.status === 'fulfilled') for (const a of x.value ?? []) {
    const s = String(a.instrument?.symbol ?? '').toUpperCase(), p = +(a.quotes?.last ?? 0);
    if (s && p > 0 && !precios[s]) precios[s] = {p, v: +(a.quotes?.change_percent ?? 0), n: a.instrument?.name ?? '', m: a.instrument?.currency ?? '', k: lista[i].tipo};
  } });
  return {t: new Date().toISOString(), fuente: 'IOL', precios, n: Object.keys(precios).length, paneles: lista.length};
}

// Historia diaria de una especie de BYMA (?historia=SIMBOLO): cierres de los últimos 10 años, {f: [fechas], v: [cierres]}.
// Se guarda 6 horas en cotizaciones_cache (clave "hist:SIMBOLO"): para graficar cualquier activo de IOL en el portal.
async function historia(sim: string) {
  const clave = 'hist:' + sim;
  const {data} = await sb.from('cotizaciones_cache').select('datos, t').eq('clave', clave).maybeSingle();
  if (data && Date.now() - Date.parse(data.t) < 6 * 3600e3) return data.datos;
  await entrar();
  const fin = new Date(), ini = new Date(Date.now() - 3653 * 864e5), f = (d: Date) => d.toISOString().slice(0, 10);
  const d = await pedir(`/broker/market-data/${encodeURIComponent(sim)}/bars?market=BCBA&from=${encodeURIComponent(f(ini) + ' 00:00:00')}&to=${encodeURIComponent(f(fin) + ' 23:59:59')}`);
  const barras = (d?.bars ?? []).filter((b: any) => b.close > 0).sort((a: any, b: any) => String(a.datetime).localeCompare(String(b.datetime)));
  const dia = new Map<string, number>(); for (const b of barras) dia.set(String(b.datetime).slice(0, 10), +b.close);   // una barra por día
  const datos = {s: sim, f: [...dia.keys()], v: [...dia.values()]};
  if (datos.f.length) await sb.from('cotizaciones_cache').upsert({clave, datos, t: new Date().toISOString()});
  return datos;
}

Deno.serve(async req => {
  if (req.method === 'OPTIONS') return new Response('ok', {headers: CORS});
  const hs = new URL(req.url).searchParams.get('historia');
  if (hs) {
    if (!/^[A-Z0-9.]{1,12}$/.test(hs)) return new Response(JSON.stringify({error: 'símbolo inválido'}), {status: 400, headers: {...CORS, 'Content-Type': 'application/json'}});
    try { return new Response(JSON.stringify(await historia(hs)), {headers: {...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=3600'}}); }
    catch (e) { return new Response(JSON.stringify({error: String((e as Error).message ?? e)}), {status: 502, headers: {...CORS, 'Content-Type': 'application/json'}}); }
  }
  const responder = (cuerpo: string, edad = 0) => new Response(cuerpo, {headers: {...CORS, 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${Math.max(5, 60 - edad)}`}});
  try {
    if (memoria && Date.now() - memoria.t < 60_000) return responder(memoria.cuerpo, (Date.now() - memoria.t) / 1000 | 0);
    const {data} = await sb.from('cotizaciones_cache').select('datos, t').eq('clave', 'iol').maybeSingle();
    if (data && Date.now() - Date.parse(data.t) < 60_000) { memoria = {t: Date.parse(data.t), cuerpo: JSON.stringify(data.datos)}; return responder(memoria.cuerpo); }
    const datos = await consultar();
    if (!datos.n) throw new Error('IOL no devolvió precios');
    memoria = {t: Date.now(), cuerpo: JSON.stringify(datos)};
    await sb.from('cotizaciones_cache').upsert({clave: 'iol', datos, t: new Date().toISOString()});
    return responder(memoria.cuerpo);
  } catch (e) {
    if (memoria) return responder(memoria.cuerpo);   // si IOL falla, el último dato que haya
    return new Response(JSON.stringify({error: String((e as Error).message ?? e)}), {status: 502, headers: {...CORS, 'Content-Type': 'application/json'}});
  }
});
