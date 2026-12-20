-- =====================================================================
-- Colter Económico · base de datos de usuarios (Supabase / Postgres)
-- Se pega entero en Supabase › SQL Editor › New query › Run.
-- Cada usuario solo puede ver y cambiar lo suyo; el administrador ve todo.
-- =====================================================================

-- Perfil de cada usuario (se crea solo al registrarse)
create table if not exists public.perfiles (
  id uuid primary key references auth.users(id) on delete cascade,
  nombre text,
  email text,
  es_admin boolean not null default false,
  creado timestamptz not null default now()
);

-- ¿El usuario que hace la consulta es administrador?
create or replace function public.es_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select coalesce((select es_admin from public.perfiles where id = auth.uid()), false);
$$;

-- Al registrarse alguien (Google o mail), se le crea el perfil
create or replace function public.nuevo_usuario() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.perfiles (id, nombre, email)
  values (new.id, coalesce(new.raw_user_meta_data->>'full_name', new.raw_user_meta_data->>'name', split_part(new.email, '@', 1)), new.email)
  on conflict (id) do nothing;
  return new;
end $$;
drop trigger if exists al_registrarse on auth.users;
create trigger al_registrarse after insert on auth.users for each row execute function public.nuevo_usuario();

-- Nadie puede darse permisos de administrador a sí mismo
create or replace function public.proteger_admin() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  -- (desde el editor SQL de Supabase no hay usuario conectado, y ahí sí se permite)
  if new.es_admin is distinct from old.es_admin and auth.uid() is not null and not public.es_admin() then
    new.es_admin := old.es_admin;
  end if;
  return new;
end $$;
drop trigger if exists proteger_admin on public.perfiles;
create trigger proteger_admin before update on public.perfiles for each row execute function public.proteger_admin();

-- Favoritos (series del portal), sincronizados entre web y app
create table if not exists public.favoritos (
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  serie_id text not null,
  creado timestamptz not null default now(),
  primary key (user_id, serie_id)
);

-- Herramientas favoritas (calculadoras del laboratorio y de Finanzas)
create table if not exists public.herramientas_fav (
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  herramienta text not null,
  creado timestamptz not null default now(),
  primary key (user_id, herramienta)
);

-- Historial de búsquedas y de herramientas usadas
create table if not exists public.historial (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  tipo text not null check (tipo in ('busqueda', 'herramienta', 'serie')),
  valor text not null,
  creado timestamptz not null default now()
);
create index if not exists historial_usuario on public.historial (user_id, creado desc);

-- Preferencias (temas de noticias, estilo, etc.)
create table if not exists public.preferencias (
  user_id uuid primary key references auth.users(id) on delete cascade default auth.uid(),
  temas_noticias text[] not null default '{}',
  datos jsonb not null default '{}'::jsonb,
  actualizado timestamptz not null default now()
);

-- Portfolio: cada compra, venta, depósito o retiro. La tenencia se calcula sumando movimientos.
create table if not exists public.movimientos (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  fecha date not null,
  tipo text not null check (tipo in ('compra', 'venta', 'deposito', 'retiro', 'renta', 'amortizacion', 'dividendo')),
  clase text not null check (clase in ('accion', 'cedear', 'bono', 'on', 'letra', 'dolar', 'plazo_fijo', 'fci', 'efectivo', 'otro')),
  activo text not null,          -- ticker o id de la serie del portal (ej.: acc_GGAL, sob_GD30, dolar_mep)
  cantidad numeric not null,
  precio numeric,                -- por unidad (en bonos, cada 100 de valor nominal)
  moneda text not null default 'ARS' check (moneda in ('ARS', 'USD', 'CCL')),   -- CCL: precio en dólar cable (especie C)
  notas text,
  creado timestamptz not null default now()
);
create index if not exists movimientos_usuario on public.movimientos (user_id, fecha);

-- Análisis o notas que el administrador deja a un usuario sobre un activo
create table if not exists public.notas (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,   -- destinatario
  autor uuid not null references auth.users(id) default auth.uid(),
  activo text,
  titulo text not null,
  cuerpo text not null,
  leida boolean not null default false,
  creado timestamptz not null default now()
);

-- Chat privado entre cada usuario y el administrador (una conversación por usuario)
create table if not exists public.mensajes (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,   -- dueño de la conversación
  autor uuid not null references auth.users(id) default auth.uid(),
  cuerpo text not null check (length(cuerpo) between 1 and 4000),
  leido boolean not null default false,
  creado timestamptz not null default now()
);
create index if not exists mensajes_conv on public.mensajes (user_id, creado);

-- ---------- Seguridad: cada fila es visible solo para su dueño y para el administrador
alter table public.perfiles enable row level security;
alter table public.favoritos enable row level security;
alter table public.herramientas_fav enable row level security;
alter table public.historial enable row level security;
alter table public.preferencias enable row level security;
alter table public.movimientos enable row level security;
alter table public.notas enable row level security;
alter table public.mensajes enable row level security;

drop policy if exists "perfil propio" on public.perfiles;
create policy "perfil propio" on public.perfiles for select using (id = auth.uid() or public.es_admin());
drop policy if exists "editar perfil propio" on public.perfiles;
create policy "editar perfil propio" on public.perfiles for update using (id = auth.uid() or public.es_admin());

do $$ declare t text; begin
  foreach t in array array['favoritos', 'herramientas_fav', 'historial', 'preferencias', 'movimientos'] loop
    execute format('drop policy if exists "propio" on public.%I', t);
    execute format('create policy "propio" on public.%I for all using (user_id = auth.uid() or public.es_admin()) with check (user_id = auth.uid())', t);
  end loop;
end $$;

drop policy if exists "leer notas" on public.notas;
create policy "leer notas" on public.notas for select using (user_id = auth.uid() or public.es_admin());
drop policy if exists "escribir notas" on public.notas;
create policy "escribir notas" on public.notas for insert with check (public.es_admin());
drop policy if exists "marcar notas" on public.notas;
create policy "marcar notas" on public.notas for update using (user_id = auth.uid() or public.es_admin());
drop policy if exists "borrar notas" on public.notas;
create policy "borrar notas" on public.notas for delete using (public.es_admin());

drop policy if exists "leer mensajes" on public.mensajes;
create policy "leer mensajes" on public.mensajes for select using (user_id = auth.uid() or public.es_admin());
drop policy if exists "escribir mensajes" on public.mensajes;
create policy "escribir mensajes" on public.mensajes for insert
  with check (autor = auth.uid() and (user_id = auth.uid() or public.es_admin()));
drop policy if exists "marcar mensajes" on public.mensajes;
create policy "marcar mensajes" on public.mensajes for update using (user_id = auth.uid() or public.es_admin());

-- Permisos de la API (las reglas de arriba deciden qué filas ve cada uno)
grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on public.perfiles, public.favoritos, public.herramientas_fav, public.historial,
  public.preferencias, public.movimientos, public.notas, public.mensajes to authenticated;
grant usage, select on all sequences in schema public to authenticated;
grant execute on function public.es_admin() to authenticated;

-- Chat en tiempo real
do $$ begin
  alter publication supabase_realtime add table public.mensajes;
exception when duplicate_object then null; end $$;

-- ---------- Después de crear tu propia cuenta en el portal, convertila en administradora
-- (reemplazá el mail por el tuyo y corré solo esta línea):
-- update public.perfiles set es_admin = true where email = 'TU_MAIL@gmail.com';

-- Mensajes y análisis: lo único que se puede cambiar después de enviados es si se leyeron
-- (así nadie puede editar el texto de lo que escribió el otro). En perfiles, solo el nombre.
revoke update on public.mensajes, public.notas, public.perfiles from authenticated;
grant update (leido) on public.mensajes to authenticated;
grant update (leida) on public.notas to authenticated;
grant update (nombre) on public.perfiles to authenticated;
