-- Etapa 2 de docs/PLAN_BUZON_SUPABASE.md: buzon de cambios. Con la PC apagada, el navegador deja aqui una
-- solicitud; la PC (backend, service_role) la toma, la aplica por el pipeline de siempre y escribe el resultado.
-- Por ahora solo VEREDICTO de calidad de Fotos de fuentes (app/services/supabase_buzon.py).
-- El usuario sale del token (default), nunca del cliente: authenticated solo puede insertar tipo, payload y
-- cliente_id (privilegio por columna), asi que tampoco puede fijar estado, motivo ni fechas.
create table public.buzon (
  id bigint generated always as identity primary key,
  usuario text not null default split_part(auth.jwt() ->> 'email', '@', 1),
  tipo text not null check (tipo in ('VEREDICTO')),
  payload jsonb not null check (octet_length(payload::text) <= 8000),
  estado text not null default 'PENDIENTE' check (estado in ('PENDIENTE', 'APLICADO', 'RECHAZADO')),
  motivo text,
  creado_at timestamptz not null default now(),
  procesado_at timestamptz,
  cliente_id uuid not null unique
);
create index buzon_pendientes on public.buzon (estado, id);
alter table public.buzon enable row level security;
revoke all on public.buzon from anon, authenticated;
grant select on public.buzon to authenticated;
grant insert (tipo, payload, cliente_id) on public.buzon to authenticated;
create policy buzon_propias on public.buzon for select to authenticated
  using (coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false)
         and usuario = split_part(auth.jwt() ->> 'email', '@', 1));
create policy buzon_enviar on public.buzon for insert to authenticated
  with check (coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false)
              and usuario = split_part(auth.jwt() ->> 'email', '@', 1));
