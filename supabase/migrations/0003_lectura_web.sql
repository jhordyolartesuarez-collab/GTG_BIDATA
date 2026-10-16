-- Etapa 1 de docs/PLAN_BUZON_SUPABASE.md: con la PC apagada, la app lee productos directo desde el navegador.
-- Solo las cuentas que el backend marco con app_metadata.gtg_lector (app/services/supabase_lectura.py); un
-- usuario no puede escribir su propio app_metadata, asi que registrarse por su cuenta no da acceso.
-- anon y authenticated pierden todo privilegio de escritura (TRUNCATE no pasa por RLS); el backend usa service_role.
revoke all on public.productos, public.zk_filas, public.zk_importaciones, public.operaciones,
  public.historial_cambios from anon, authenticated;
grant select on public.productos to authenticated;
create policy lectura_web on public.productos for select to authenticated
  using (coalesce((auth.jwt() -> 'app_metadata' ->> 'gtg_lector')::boolean, false));
