# PWA_AND_NATIVE_APP_OPTIONS.md — Evaluación de PWA y app seminativa (Etapa 8, 2026-08-05)

**Documento de análisis y decisión propuesta. No implementado.** Clasificación: **CONFIRMADO** / **PROPUESTO** / **PENDIENTE DE DECISIÓN** / **DESCARTADO**.

## 1. Estado actual (CONFIRMADO, verificado por inspección directa el 2026-08-05)

No existe ningún avance de PWA: sin `manifest.json`, sin service worker, sin meta-tags de tema/apple-touch-icon en `frontend/index.html` (solo `charset`, `viewport`, `favicon.svg`, título). `frontend/package.json` no tiene `vite-plugin-pwa` ni ninguna dependencia relacionada. Cero trabajo previo — esto es un punto de partida limpio, no una migración.

## 2. Qué debe cachearse y qué nunca (sección 8 del encargo)

BD_MEJORADA es, por diseño, una aplicación de **datos vivos**: el Excel es la fuente oficial y puede cambiar en cualquier momento (otro proceso, edición futura real). Cachear datos de negocio localmente en el celular introduciría el mismo tipo de riesgo que el proyecto lleva ocho etapas evitando activamente en el propio backend (servir datos obsoletos como si fueran actuales). La estrategia debe ser deliberadamente conservadora:

| Se cachea (shell de la app) | Nunca se cachea (datos) |
|---|---|
| HTML/CSS/JS compilados (`dist/`) | Respuestas de `/api/dashboard/*` |
| Iconos, `manifest.json` | Respuestas de `/api/products/*` (búsqueda, listado, ficha) |
| Fuentes tipográficas propias | `/api/audit/preview-*` (auditoría previa) |
| — | `/api/save/dry-run` |
| — | `/api/history/*` |
| — | `/api/auth/*` (nunca cachear ni `/me` ni `/status`) |
| — | VIGENTE (siempre debe reflejar el estado real de ZK en el momento de la consulta) |

**Estrategia técnica propuesta:** `vite-plugin-pwa` (usa Workbox por debajo) con `injectManifest` o `generateSW` en modo **`NetworkOnly` para `/api/*`** (nunca `NetworkFirst` con fallback a caché para datos — un `NetworkFirst` con caché de respaldo mostraría datos viejos sin que el usuario lo note fácilmente, exactamente el riesgo a evitar) y **`CacheFirst`/`StaleWhileRevalidate` únicamente para el shell estático** (JS/CSS/iconos, que sí es seguro servir desde caché porque una nueva versión invalida el caché por hash de archivo, mecanismo ya nativo de Vite).

## 3. Qué NO debe operar offline (confirmado explícitamente por el encargo, y coherente con toda la arquitectura ya construida)

Guardado (real o dry-run), auditoría previa, consulta de VIGENTE, búsqueda de productos, historial — **todos** dependen de datos que solo el backend puede garantizar frescos (VIGENTE en particular: `docs/REGLAS_NEGOCIO.md` ya establece que si no puede determinarse, la operación se **bloquea**, nunca se inventa un valor — permitir una versión offline "aproximada" de esa regla violaría directamente esa decisión ya confirmada). **Consecuencia de diseño:** la PWA de BD_MEJORADA es, a propósito, una **PWA instalable pero no funcional offline para datos** — solo offline-tolerante para el cascarón (se abre, muestra una pantalla de "sin conexión con el servidor" en vez de una pantalla en blanco, pero no deja operar con datos viejos).

## 4. Qué nunca debe guardarse localmente (confirmado, coherente con `docs/FRONTEND_ARCHITECTURE.md` sección 9)

Contraseña (nunca se envía dos veces ni se guarda, ya así hoy), cookie de sesión legible por JavaScript (ya es `HttpOnly`, imposible de leer desde el service worker o cualquier script — esto ya está resuelto por diseño, no requiere trabajo nuevo), catálogo completo de productos, datos técnicos completos, previews de guardado de forma permanente, cargas tabulares completas pegadas por el usuario. Ninguno de estos existe hoy en `localStorage`/`sessionStorage` (confirmado en `docs/FRONTEND_ARCHITECTURE.md` sección 9); la PWA no debe introducir ninguno.

## 5. Manejo de versión y actualización (PROPUESTO)

`vite-plugin-pwa` con `registerType: 'prompt'` (no `autoUpdate` silencioso) — al publicar una nueva versión del frontend, el usuario ve un aviso ("Hay una versión nueva disponible — Actualizar") en vez de que la app cambie de comportamiento sin avisar en medio de una sesión de edición. Esto es coherente con el resto del proyecto, donde nunca se oculta información relevante al usuario silenciosamente (ver, por ejemplo, el aviso permanente "MODO DE PRUEBA" ya implementado).

## 6. Manejo cuando el servidor no está disponible (PROPUESTO)

El `AuthContext`/cliente HTTP ya distingue errores de red (`SIN_CONEXION`, ver `frontend/src/api/client.ts`) de errores de sesión — la PWA reutiliza exactamente ese mecanismo existente para mostrar un estado "sin conexión con BD_MEJORADA" en vez de una pantalla en blanco o un error críptico. No requiere lógica nueva de detección de red, solo una pantalla dedicada que ya tiene la señal necesaria disponible.

## 7. Compatibilidad Android/iPhone (PROPUESTO, con límites reales de iOS documentados)

- **Android (Chrome/Edge):** soporte completo de instalación (banner "Agregar a pantalla de inicio" o instalación explícita), modo `standalone`, splash screen generada automáticamente a partir del `manifest.json` (`background_color`, `theme_color`, ícono de mayor resolución).
- **iPhone (Safari):** soporte razonable pero limitado — instalación manual (Compartir → "Agregar a pantalla de inicio", sin banner automático), sin splash screen configurable de forma tan directa como Android (requiere `<link rel="apple-touch-startup-image">` por resolución de pantalla, tedioso pero factible), sin notificaciones push reales en iOS < 16.4 (no relevante aquí, BD_MEJORADA no necesita push). **Limitación real, no un defecto de esta implementación:** es una limitación conocida y documentada del propio iOS/Safari frente a PWAs, no algo que BD_MEJORADA pueda resolver por sí sola.

## 8. Cierre de sesión en PWA instalada (PROPUESTO)

Sin cambios respecto al comportamiento web actual — `logout` ya invalida la sesión server-side y borra la cookie (`docs/AUTHENTICATION.md` sección 5). Una PWA instalada es la misma aplicación web dentro de un contenedor sin barra de navegador; el botón "Cerrar sesión" ya existente sigue siendo la única vía, correcto por diseño.

## 9. Nivel de esfuerzo estimado para la PWA (ver también `docs/INFRASTRUCTURE_DECISION_RECORD.md` sección de complejidad)

Bajo-medio: `vite-plugin-pwa` es una dependencia ya popular y de bajo riesgo (no reinventa nada — cumple la regla de "usar una dependencia ya evaluada antes que construir a mano"), la configuración de caché de datos en `NetworkOnly` es la parte que exige más cuidado (revisar cada ruta `/api/*` explícitamente, no confiar en un patrón genérico), e íconos/splash son trabajo de diseño (ver `docs/VISUAL_IDENTITY_PROPOSAL.md`), no de ingeniería compleja.

---

# 9. App seminativa o nativa

## 9.1 Comparación de opciones

| Opción | Beneficio real sobre la PWA | Complejidad | Mantenimiento | Distribución | Actualizaciones | Firmas/certificados | Acceso a archivos | Compatible con la arquitectura actual | ¿Resuelve algo que la PWA no puede? |
|---|---|---|---|---|---|---|---|---|---|
| Solo PWA | — (es la base) | Baja-media | Baja | El propio enlace/dominio | Instantánea (recarga) | Ninguno | No necesita (la app no lee/escribe archivos locales — todo pasa por el backend) | Total, cero fricción | — |
| Capacitor (envolver el mismo React en Android/iOS) | Ícono en tiendas de apps, acceso a APIs nativas si algún día se necesitan (cámara, notificaciones push reales en iOS, biometría para login) | Media | Media (mantener dos plataformas de build, actualizar Capacitor con cada mayor de Android/iOS) | Google Play / App Store (requiere cuenta de desarrollador de pago en ambas, revisión de Apple) | Requiere publicar una nueva versión en cada tienda (o usar Live Updates de Capacitor, complejidad adicional) | Sí — certificado de firma Android (keystore propio) + certificado Apple Developer (US$99/año) | Mismo acceso que la PWA (todo vía backend HTTP) — Capacitor no cambia esto salvo que se use explícitamente un plugin nativo | Alta — es literalmente el mismo `frontend/` empaquetado, sin reescribir nada | Solo si se necesita biometría de verdad, notificaciones push nativas, o presencia en tienda de apps por requisito organizacional |
| App Android nativa (Kotlin/Java) | Rendimiento nativo, integración profunda con el SO | Alta | Alta (código separado del frontend web, dos bases que mantener en paralelo) | Google Play | Manual por versión | Keystore propio | Total, pero sin necesidad real aquí | **Ninguna** — obligaría a reescribir toda la UI ya construida | No — nada en los requisitos de BD_MEJORADA pide rendimiento nativo |
| App iOS nativa (Swift) | Igual que Android nativa, para iOS | Alta | Alta | App Store | Manual | Certificado Apple Developer | Total, sin necesidad real | **Ninguna** | No |
| App de escritorio (Tauri o equivalente) | Ícono de escritorio en Windows, acceso a filesystem local si se necesitara | Media | Media | Instalador `.exe`/`.msi` | Manual o auto-update de Tauri | Certificado de firma de código Windows (opcional pero recomendado para evitar advertencias de SmartScreen) | Podría, en teoría, leer el Excel directamente desde el cliente — **pero esto violaría el requisito explícito de que el navegador/cliente nunca acceda directamente al Excel** | Requiere un empaquetado nuevo separado del frontend web | Solo si algún día se quisiera un cliente de escritorio dedicado para el propio `DESKTOP-QSRKNNO` — no es el caso, ya que ahí corre el backend directamente |

## 9.2 Hipótesis del encargo: "Primero PWA. Capacitor solo si existe una necesidad nativa concreta."

**CONFIRMADA.** Ninguna de las funciones descritas en los requisitos (secciones 4, 8, 10 del prompt) necesita una API nativa que un navegador moderno no ofrezca ya: pegar texto/tablas (Clipboard API, ya funciona en navegador), notificación de nueva versión (Service Worker, cubierto en la sección 5), instalación en pantalla de inicio (PWA estándar). Capacitor añadiría dos pipelines de build (Android/iOS), dos procesos de firma, y la fricción de las tiendas de aplicaciones (revisión de Apple puede tardar días y rechazar la app por motivos ajenos al código) — todo esto sin resolver ningún problema real que hoy exista. **Recomendación: no evaluar Capacitor de nuevo hasta que aparezca una necesidad nativa concreta** (ejemplos hipotéticos, ninguno confirmado hoy: notificaciones push reales para avisar de productos pendientes, biometría obligatoria por política de seguridad, requisito organizacional de presencia en Google Play/App Store). App nativa completa y Tauri quedan **DESCARTADOS** para este proyecto — no hay ningún caso de uso que los justifique sobre PWA o, como mucho, Capacitor.
