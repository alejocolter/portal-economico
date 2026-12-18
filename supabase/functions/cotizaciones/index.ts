// Cotizaciones en vivo desde la API de IOL (solo lectura: esta función no tiene ninguna llamada para operar).
// Secretos que se cargan en Supabase (Edge Functions → Secrets): IOL_USUARIO, IOL_CLAVE.
// Respuesta: {t, fuente, precios: {SIMBOLO: {p, v, f}}} con p = último precio, v = variación % del día, f = fecha y hora.
// Se guarda 60 segundos en memoria y en la tabla cotizaciones_cache, así IOL recibe a lo sumo una consulta por minuto.
import {createClient} from 'https://esm.sh/@supabase/supabase-js@2';

const IOL = 'https://api.invertironline.com';
const PANELES: [string, string][] = [   // [instrumento, panel] del mercado argentino
  ['acciones', 'Merval'], ['acciones', 'Panel General'], ['cedears', 'Todos'],
  ['titulosPublicos', 'Todos'], ['letras', 'Todas'], ['obligacionesNegociables', 'Todas']];
const CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'authorization, apikey, content-type'};
const sb = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!);
let token = '', vence = 0, memoria: {t: number, cuerpo: string} | null = null;

async function entrar() {
  if (token && Date.now() < vence) return token;
  const r = await fetch(`${IOL}/token`, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams({grant_type: 'password', username: Deno.env.get('IOL_USUARIO') ?? '', password: Deno.env.get('IOL_CLAVE') ?? ''})});
  if (!r.ok) throw new Error(`IOL no aceptó el ingreso (${r.status})`);
  const j = await r.json(); token = j.access_token; vence = Date.now() + Math.max(60, (j.expires_in ?? 900) - 60) * 1000;
  return token;
}
async function panel(instr: string, pan: string, tk: string) {
  const r = await fetch(`${IOL}/api/v2/Cotizaciones/${instr}/${encodeURIComponent(pan)}/argentina`, {headers: {Authorization: `Bearer ${tk}`}});
  if (!r.ok) return [];
  const j = await r.json(); return j.titulos ?? j ?? [];
}
async function consultar() {
  const tk = await entrar(), precios: Record<string, {p: number, v: number, f: string}> = {};
  const res = await Promise.allSettled(PANELES.map(([i, p]) => panel(i, p, tk)));
  for (const x of res) if (x.status === 'fulfilled') for (const t of x.value) {
    const s = (t.simbolo ?? '').toUpperCase(), p = +(t.ultimoPrecio ?? 0);
    if (s && p > 0) precios[s] = {p, v: +(t.variacionPorcentual ?? 0), f: t.fecha ?? ''};
  }
  return {t: new Date().toISOString(), fuente: 'IOL', precios, n: Object.keys(precios).length};
}

Deno.serve(async req => {
  if (req.method === 'OPTIONS') return new Response('ok', {headers: CORS});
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
