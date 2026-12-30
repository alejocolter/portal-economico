-- Alertas de precio: cada usuario ve y maneja solo las suyas. La función "alertas" las revisa cada minuto.
create table if not exists public.alertas (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  activo text not null,                 -- id del portal (acc_GGAL, mk_AE38, us_acc_nvda, dolar_mep…)
  etiqueta text not null,               -- cómo se muestra (GGAL · Grupo Galicia)
  fuente text not null check (fuente in ('iol', 'mundo', 'dolar')),
  simbolo text not null,                -- dónde se mira el precio (GGAL, AL30D, AAPL, BTC-USD, mep, blue, riesgo)
  condicion text not null check (condicion in ('mayor', 'menor', 'sube', 'baja')),
  valor numeric not null,
  unidad text not null default '',      -- $, US$, pts…
  url text,
  activa boolean not null default true,
  creada timestamptz not null default now(),
  disparada_en timestamptz,
  precio_disparo numeric
);
create index if not exists alertas_activas on public.alertas (activa) where activa;
alter table public.alertas enable row level security;
drop policy if exists "propias" on public.alertas;
create policy "propias" on public.alertas for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Dispositivos que aceptaron recibir avisos (Web Push)
create table if not exists public.push_subs (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users on delete cascade,
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  dispositivo text,
  creada timestamptz not null default now()
);
alter table public.push_subs enable row level security;
drop policy if exists "propias" on public.push_subs;
create policy "propias" on public.push_subs for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Configuración privada de las funciones (claves de Web Push): sin políticas, solo la clave de servicio
create table if not exists public.config_privada (clave text primary key, valor jsonb not null);
alter table public.config_privada enable row level security;

-- Revisión cada minuto
create extension if not exists pg_cron;
create extension if not exists pg_net;
select cron.unschedule('alertas-cada-minuto') where exists (select 1 from cron.job where jobname = 'alertas-cada-minuto');
select cron.schedule('alertas-cada-minuto', '* * * * *',
  $$ select net.http_post(url := 'https://mwweryeytekabnoomtht.supabase.co/functions/v1/alertas',
                          headers := '{"Content-Type": "application/json"}'::jsonb, body := '{}'::jsonb) $$);

-- Permisos explícitos (el proyecto no los da por defecto a las tablas nuevas)
grant select, insert, update, delete on public.config_privada to service_role;
grant select, insert, update, delete on public.alertas to service_role, authenticated;
grant select, insert, update, delete on public.push_subs to service_role, authenticated;
