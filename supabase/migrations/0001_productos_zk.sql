-- Fase 1: modelo de BD_PRODUCTOS y ZK. Todas las columnas del Excel como text (fidelidad exacta con el
-- XLSM; la comparacion de la fase 2 normaliza). La clave de negocio es modelo_norm (Modelo normalizado).
create table public.productos (
  id bigint generated always as identity primary key,
  modelo_norm text not null unique,
  modelo text,
  sku text,
  descripcion_corta text,
  marca text,
  codigo_familia text,
  familia text,
  codigo_sub_familia text,
  sub_familia text,
  l_negocio text,
  orden text,
  aplicacion text,
  recomendaciones text,
  observaciones text,
  campo1 text,
  valor1 text,
  campo2 text,
  valor2 text,
  campo3 text,
  valor3 text,
  campo4 text,
  valor4 text,
  campo5 text,
  valor5 text,
  campo6 text,
  valor6 text,
  campo7 text,
  valor7 text,
  campo8 text,
  valor8 text,
  campo9 text,
  valor9 text,
  campo10 text,
  valor10 text,
  campo11 text,
  valor11 text,
  campo12 text,
  valor12 text,
  campo13 text,
  valor13 text,
  campo14 text,
  valor14 text,
  campo15 text,
  valor15 text,
  campo16 text,
  valor16 text,
  campo17 text,
  valor17 text,
  campo18 text,
  valor18 text,
  campo19 text,
  valor19 text,
  campo20 text,
  valor20 text,
  campo21 text,
  valor21 text,
  campo22 text,
  valor22 text,
  campo23 text,
  valor23 text,
  campo24 text,
  valor24 text,
  campo25 text,
  valor25 text,
  campo26 text,
  valor26 text,
  campo27 text,
  valor27 text,
  campo28 text,
  valor28 text,
  campo29 text,
  valor29 text,
  campo30 text,
  valor30 text,
  campo31 text,
  valor31 text,
  carac1 text,
  valor_p1 text,
  carac2 text,
  valor_p2 text,
  carac3 text,
  valor_p3 text,
  carac4 text,
  valor_p4 text,
  carac5 text,
  valor_p5 text,
  carac6 text,
  no_orden text,
  avance text,
  vigente text,
  ft_web text,
  version integer not null default 1,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  actualizado_por text
);
create index productos_sku_idx on public.productos (sku);

create table public.zk_filas (
  hoja text not null check (hoja in ('TOTAL_ZK','SISTEMAS')),
  fila integer not null,
  datos jsonb not null,
  importacion_id uuid not null,
  primary key (hoja, fila)
);

create table public.zk_importaciones (
  id uuid primary key default gen_random_uuid(),
  usuario text not null,
  archivo_hash text not null,
  filas_total_zk integer not null,
  filas_sistemas integer not null,
  creado_en timestamptz not null default now()
);

create table public.operaciones (
  id uuid primary key default gen_random_uuid(),
  tipo text not null,
  usuario text not null,
  resumen jsonb not null default '{}',
  creado_en timestamptz not null default now()
);

create table public.historial_cambios (
  id bigint generated always as identity primary key,
  operacion_id uuid references public.operaciones(id),
  modelo_norm text not null,
  campo text not null,
  antes text,
  despues text,
  creado_en timestamptz not null default now()
);
create index historial_modelo_idx on public.historial_cambios (modelo_norm, creado_en desc);

-- Solo el backend (service role) accede; ninguna politica = ningun acceso anonimo/autenticado directo.
alter table public.productos enable row level security;
alter table public.zk_filas enable row level security;
alter table public.zk_importaciones enable row level security;
alter table public.operaciones enable row level security;
alter table public.historial_cambios enable row level security;
