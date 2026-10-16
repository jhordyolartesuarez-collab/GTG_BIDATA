-- Etapa 3 de docs/PLAN_BUZON_SUPABASE.md: fotos con la PC apagada.
-- (1) packing_modelos: copia de la lista de modelos de los ultimos packings (la escribe la PC, service_role).
-- (2) bucket privado fotos-transito: el celular sube a <usuario>/...; la PC descarga, verifica el hash, la guarda
--     en BIGDATA y recien entonces la borra. El usuario no puede leer, cambiar ni borrar fotos ajenas.
-- (3) buzon acepta el tipo FOTO (una fila por foto, apunta al archivo subido).
create table public.packing_modelos (
  prefijo text not null,
  numero int not null,
  modelo text not null,
  orden int not null,
  es_new boolean not null default false,
  sku text,
  descripcion text,
  actualizado_at timestamptz not null default now(),
  primary key (prefijo, numero, modelo)
);
alter table public.packing_modelos enable row level security;
revoke all on public.packing_modelos from anon, authenticated;
grant select on public.packing_modelos to authenticated;
create policy lectura_web on public.packing_modelos for select to authenticated
  using (coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false));

alter table public.buzon drop constraint buzon_tipo_check;
alter table public.buzon add constraint buzon_tipo_check check (tipo in ('VEREDICTO', 'FOTO'));

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fotos-transito', 'fotos-transito', false, 15728640, array['image/jpeg', 'image/png', 'image/webp']);

create policy fotos_transito_subir on storage.objects for insert to authenticated
  with check (bucket_id = 'fotos-transito'
              and coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false)
              and (storage.foldername(name))[1] = split_part(auth.jwt() ->> 'email', '@', 1));
create policy fotos_transito_ver_propias on storage.objects for select to authenticated
  using (bucket_id = 'fotos-transito'
         and coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false)
         and (storage.foldername(name))[1] = split_part(auth.jwt() ->> 'email', '@', 1));
