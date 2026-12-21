-- Operaciones con la PC apagada (docs/OPERACIONES.md, «Sin PC»). La PC (service_role) deja aqui una copia de lo que
-- muestran las pantallas de Operaciones; quien registra una descarga sin PC la deja en el buzon (tipo DESCARGA) y la
-- PC, al encender, la aplica en su base y borra la fila.
-- (1) lectores_operaciones: quienes entran a Operaciones hoy. La escribe la PC: quitar el rol o el acceso corta aqui
--     tambien, sin esperar a que venza su sesion.
-- (2) operaciones_copia: 'tablero' y, por packing de la agenda, sus cajas pesadas y su contenido.
-- (3) buzon: tipo DESCARGA. Solo lo envian y lo ven quienes entran a Operaciones (se ven entre ellos: uno empieza la
--     descarga y otro la termina).
-- (4) Calidad ya no registra con la PC apagada (2026-12-21, no se iba a usar): se cierran el envio de VEREDICTO y FOTO, la
--     subida al bucket fotos-transito y la lista packing_modelos. No borra nada: las filas viejas se purgan solas.
begin;

create table public.lectores_operaciones (usuario text primary key);
alter table public.lectores_operaciones enable row level security;
revoke all on public.lectores_operaciones from anon, authenticated;
grant all on public.lectores_operaciones to service_role;
grant select on public.lectores_operaciones to authenticated;
create policy el_propio on public.lectores_operaciones for select to authenticated
  using (coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false)
         and usuario = split_part(auth.jwt() ->> 'email', '@', 1));

create table public.operaciones_copia (
  clave text primary key,
  datos jsonb not null,
  actualizado_at timestamptz not null default now()
);
alter table public.operaciones_copia enable row level security;
revoke all on public.operaciones_copia from anon, authenticated;
grant all on public.operaciones_copia to service_role;
grant select on public.operaciones_copia to authenticated;
-- La politica de lectores_operaciones ya deja ver solo la fila propia: si hay una, entra a Operaciones.
create policy operaciones on public.operaciones_copia for select to authenticated
  using (exists (select 1 from public.lectores_operaciones l where l.usuario = split_part(auth.jwt() ->> 'email', '@', 1)));

alter table public.buzon drop constraint buzon_tipo_check;
alter table public.buzon add constraint buzon_tipo_check check (tipo in ('VEREDICTO', 'FOTO', 'DESCARGA'));
-- Una observacion de 1.500 letras viaja dos veces (lo nuevo y lo que habia).
alter table public.buzon drop constraint buzon_payload_check;
alter table public.buzon add constraint buzon_payload_check check (octet_length(payload::text) <= 16000);
create policy buzon_descargas_ver on public.buzon for select to authenticated
  using (tipo = 'DESCARGA' and exists (
    select 1 from public.lectores_operaciones l where l.usuario = split_part(auth.jwt() ->> 'email', '@', 1)));
-- Restrictiva: se suma a buzon_enviar (0004), que sigue exigiendo la cuenta y el usuario del token.
create policy buzon_solo_descargas on public.buzon as restrictive for insert to authenticated
  with check (tipo = 'DESCARGA' and exists (
    select 1 from public.lectores_operaciones l where l.usuario = split_part(auth.jwt() ->> 'email', '@', 1)));

drop policy fotos_transito_subir on storage.objects;
drop policy fotos_transito_ver_propias on storage.objects;
drop policy lectura_web on public.packing_modelos;

commit;
