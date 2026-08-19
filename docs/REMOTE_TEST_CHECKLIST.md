# Checklist de prueba remota (Tailscale Funnel)

Fase 2026-08-06. Con `INICIAR_GTG_BIDATA_REMOTO.cmd` ya ejecutado y la URL
HTTPS pública en mano. Escritura real permanece deshabilitada durante toda
la prueba -- nada de esto puede modificar el Excel original.

## Desde el mismo equipo (navegador normal, URL pública)

- [ ] 1. Abrir la URL HTTPS -- certificado válido, sin advertencia del navegador.
- [ ] 2. `/login` carga correctamente.
- [ ] 3. Login con credenciales correctas -- entra al dashboard.
- [ ] 4. Login con credenciales incorrectas -- error, sin revelar si el usuario existe.
- [ ] 5. Repetir credenciales incorrectas hasta el bloqueo temporal -- confirma el mensaje de bloqueo.
- [ ] 6. Dashboard carga (resumen, por marca, por familia).
- [ ] 7. Búsqueda individual funciona.
- [ ] 8. Buscar Modelo `8100B-S/24` -- confirma que la barra "/" no rompe la ruta.
- [ ] 9. Confirmar SKU `24928` en la ficha del producto anterior.
- [ ] 10. Imagen del SKU `24928` carga.
- [ ] 11. Vista previa de ficha técnica se ve completa (sin "Cogito, ergo sum" ni logotipos dentro del documento comercial).
- [ ] 12. Grilla tipo Excel (AG Grid) carga y permite navegar/editar celdas EN MEMORIA.
- [ ] 13. Editar un producto en memoria -- auditoría previa se genera.
- [ ] 14. Agregar productos (TSV) en memoria -- auditoría previa se genera.
- [ ] 15. Modo híbrido -- clasificación EXISTENTE/NUEVO/CONFLICTIVO se ve.
- [ ] 16. Dry-run se ejecuta sobre la copia aislada, nunca el original.
- [ ] 17. Historial de operaciones carga.
- [ ] 18. Logout funciona -- vuelve a `/login`, cookie borrada.
- [ ] 19. Recarga directa de una URL interna (p. ej. `/productos-grilla`) no da 404 crudo -- cae al shell SPA.
- [ ] 20. `POST /api/save/commit` responde `503 WRITE_DISABLED` (probar desde `/docs` local, nunca público -- ver ítem 22).
- [ ] 21. `GET /<url>/docs`, `/redoc`, `/openapi.json` en la URL pública -- **nunca sirven Swagger real ni el JSON del esquema** (`API_DOCS_ENABLED=false` hace que FastAPI ni siquiera registre esas rutas). Responden `200` con el shell HTML de la SPA -- igual que cualquier ruta desconocida de React Router -- **no un 404 literal**; lo que se verifica es que el cuerpo no contenga `swagger-ui` ni `"openapi":`.

## PWA (mismo equipo)

- [ ] 22. Manifest carga (`name`/`short_name` = "GTG.BIDATA").
- [ ] 23. Ícono correcto en la pestaña/instalación (provisional, no el logotipo SAFARI -- documentado en `docs/PWA_IMPLEMENTATION.md`).
- [ ] 24. Botón "instalar" aparece y funciona.
- [ ] 25. App instalada abre en modo standalone.
- [ ] 26. Con el backend apagado, la PWA muestra la pantalla "servidor no disponible" (nunca datos cacheados de la API).
- [ ] 27. Actualización del service worker se detecta al volver a publicar.

## Integridad (antes/después de TODA la sesión de prueba)

- [ ] 28. Hash SHA-256 de `Información de datos técnicos.xlsm` idéntico antes/después.
- [ ] 29. Hash SHA-256 de `ZK_ORDENAMIENTO.xlsx` idéntico antes/después.
- [ ] 30. Ningún archivo bajo `\\192.168.2.30\...` (producción) fue accedido.

## Desde un celular por datos móviles (guía para el usuario -- ver sección siguiente)

- [ ] 31. Abrir la URL HTTPS con datos móviles (no Wi-Fi de la misma red/empresa -- para probar la ruta pública real, no la red local).
- [ ] 32. Login (sin capturar ni pedir la contraseña en ninguna captura de pantalla).
- [ ] 33. Dashboard se ve razonable en pantalla angosta.
- [ ] 34. Ficha técnica de un producto con imagen.
- [ ] 35. Instalar como PWA desde el navegador móvil.
- [ ] 36. Abrir la app instalada en modo standalone.
- [ ] 37. Logout.

**Nota sobre iOS**: si no se usó un iPhone/iPad real para las pruebas, este
documento debe decir explícitamente "iOS no probado con dispositivo real" --
nunca declarar la instalación en iOS como aprobada sin haberla ejecutado.

## Guía rápida para el usuario (celular, sin exponer la contraseña)

1. Desactiva Wi-Fi, usa datos móviles.
2. Abre la URL HTTPS que te dio `INICIAR_GTG_BIDATA_REMOTO.cmd`.
3. Inicia sesión normalmente (nadie más ve ni necesita ver tu contraseña).
4. Prueba el dashboard, una búsqueda, y abre la ficha de un producto con imagen.
5. En el menú del navegador, "Agregar a pantalla de inicio" / "Instalar app".
6. Abre el ícono instalado -- debe verse sin la barra de direcciones del navegador (modo standalone).
7. Cierra sesión desde el menú antes de terminar.

## Al terminar

- [ ] 38. `DETENER_GTG_BIDATA_REMOTO.cmd` ejecutado.
- [ ] 39. `tailscale funnel status` confirma que la URL ya no publica.
- [ ] 40. Backend remoto detenido, PID limpio.
