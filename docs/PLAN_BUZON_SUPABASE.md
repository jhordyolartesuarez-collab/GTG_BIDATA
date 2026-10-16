# Plan: Supabase como buzon entre internet y la PC (sin Funnel)

Estado: PROPUESTA aprobada en principio por el usuario (2026-10-15), sin codigo. Reemplaza la fase 6 de
[[MIGRACION_SUPABASE_PLAN]] (backend en la nube): el backend sigue en la PC, pero ya no se expone a internet.

## Por que
2026-10-15: tras apagar la PC la noche anterior, el nombre publico del Funnel dio NXDOMAIN en 8.8.8.8, 1.1.1.1 y
9.9.9.9 durante ~10 min despues de encender; el backend respondia 200 por IP pero ningun celular llegaba
(evidencia: log de uvicorn sin peticiones externas hasta 08:36, cuando el celular paso de wifi a datos). La PC de
la empresa se apaga todas las noches, asi que el problema se repite cada manana. Con el buzon, la PC solo hace
conexiones de SALIDA: sin Funnel, sin DNS publico propio, sin exponer la PC.

## Arquitectura
```
Celular/PC -> Netlify (frontend estatico) -> Supabase (espejo de lectura + buzon de cambios + fotos en transito)
                                                ^
                         PC (backend actual) ---+ consulta hacia afuera, aplica al Excel/carpeta, vacia el buzon
```
- **Espejo de lectura** (ya existe: fases 1, 3 y 4 de [[MIGRACION_SUPABASE_PLAN]]): productos y ZK. NO se vacia;
  es lo que se consulta con la PC apagada. Chico (estimado: decenas de MB, sin medir).
- **Buzon de cambios** (nuevo): una fila por solicitud (`id`, `usuario`, `tipo`, `payload`, `version_base`,
  `estado` PENDIENTE/APLICADO/RECHAZADO, `motivo`, fechas). La PC la toma, la aplica por el pipeline de siempre
  (mismas validaciones, `write_plan`, `avance_service`/`vigente_service`/`ft_web_service`) y escribe el resultado.
  Se borra solo despues de APLICADO/RECHAZADO y visto por el usuario (o a los N dias).
- **Fotos en transito** (Supabase Storage): el celular sube, la PC descarga, verifica hash contra lo subido y
  RECIEN ENTONCES borra del Storage. Nunca borrar antes de verificar la copia local.
- **Lo que sigue solo en la PC**: Copilot, recolector de repuestos, Selenium, informes pesados. Llegan igual por
  el buzon como solicitudes.

## Reglas que no cambian
- Excel/XLSM sigue siendo la fuente de verdad (seccion 1 de CLAUDE.md y regla 15) hasta el corte de
  [[MIGRACION_SUPABASE_PLAN]] fase 5, que es una decision aparte.
- Ningun guardado depende de que Supabase este disponible para la PC local.
- `service_role` solo en el `.env` de la PC. El frontend usa la clave publica + RLS en TODAS las tablas.
- La PC nunca aplica un cambio en estado incierto ni reintenta en bucle (mismas reglas que Copilot/TG10911576).

## Lo dificil (decidir antes de la etapa 2)
1. **Conflictos.** Un cambio hecho sobre datos viejos puede chocar con uno nuevo. Cada solicitud lleva
   `version_base` por producto; si el producto cambio desde entonces, RECHAZADO con motivo, nunca se pisa.
2. **Experiencia asincronica.** Hoy se guarda y se ve el resultado. Con buzon: "pendiente" -> "aplicado" o
   "rechazado". Lo que necesita calculo de la PC (vista previa de alta, ACTUALIZAR DATA) solo funciona con la PC
   encendida; con la PC apagada se muestra "solo lectura, la PC esta apagada".
3. **Login y permisos.** Hoy: cookies + aprobacion de dispositivos (JOLARTE) + roles + permisos funcionales.
   Hay que llevarlo a Supabase Auth + RLS sin perder la aprobacion de dispositivos ni `debe_cambiar_password`.
   Es la parte mas delicada; se hace y se audita aparte.
4. **Fotos y tamano.** ~100 MB por packing. Tope de Storage con aviso; si la PC no recoge en X horas, avisar.
5. **Plan de Supabase.** El gratuito pausa proyectos inactivos y tiene limites de Storage; confirmar plan.

## Etapas (cada una reversible; el Funnel se apaga recien al final)
1. **Netlify + espejo de lectura.** Frontend en Netlify; con la PC apagada lee de Supabase en solo lectura.
   Con la PC encendida, sigue entrando por el Funnel como hoy. Salida: la app abre siempre, nunca la pantalla
   "servidor no disponible".
2. **Buzon con un caso de bajo riesgo.** Solo observaciones de Fotos de fuentes. Prueba sincronizacion,
   conflictos, vaciado y avisos. Salida: N dias sin perdidas ni duplicados, comparando con el log de la PC.
3. **Fotos por Storage.** Subida al Storage + recogida verificada por hash + vaciado. Salida: 0 fotos perdidas.
4. **Resto de escrituras** (edicion, alta, casos, TOGroup), una por una, con su prueba de conflicto.
5. **Login en Supabase Auth.** Con auditoria de seguridad propia.
6. **Corte del Funnel.** `tailscale funnel --https=443 off` (nunca `reset`) solo cuando 1-5 esten en verde y
   con autorizacion explicita. Reversible encendiendolo de nuevo.

## Mientras tanto
- Tarea programada de Windows que corre `INICIAR_GTG_BIDATA_REMOTO.cmd` al iniciar sesion (pendiente de
  autorizacion y de confirmar el usuario de Windows: `CALIDAD` o `Intel`). Adelanta la espera de DNS, no la quita.
- Si el wifi no entra por la manana: datos moviles o DNS privado `dns.google` en el celular.
