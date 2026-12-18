-- Caché de cotizaciones en vivo (la escribe y la lee solo la función "cotizaciones", con la clave de servicio)
create table if not exists public.cotizaciones_cache (clave text primary key, datos jsonb not null, t timestamptz not null default now());
alter table public.cotizaciones_cache enable row level security;   -- sin políticas: nadie entra desde el navegador
