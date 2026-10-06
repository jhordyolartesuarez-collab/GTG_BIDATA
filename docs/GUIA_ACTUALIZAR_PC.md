# Guía paso a paso: llevar las Fases 1-4 a la PC servidora (2026-10-06)

Para alguien que no usa Git todos los días. Cada paso dice **en qué carpeta**
se corre cada comando. Todo es en **Símbolo del sistema (CMD)** de Windows:
tecla Windows, escribir `cmd`, Enter. Relacionado: [[INDEX]],
[[ENTREGA_FASES_1_A_4]], [[CASOS_FOTOS_FUENTES]], [[USUARIO_EVENTURA]].

Nada de esta guía toca el XLSM ni el ZK productivos. Ningún paso usa
`git reset --hard` ni `git clean` (prohibidos en este proyecto).

Datos que se usan:

| | |
|---|---|
| Repositorio en GitHub | `https://github.com/jhordyolartesuarez-collab/GTG_BIDATA` |
| Rama con el trabajo nuevo | `claude/vibrant-thompson-tbsyw7` |
| Punto de restauración (como estaba antes de las Fases 1-4) | commit `3583079` (= lo que hoy tiene `master` en GitHub) |

## Forma corta (desde 2026-10-07): `ACTUALIZAR_DESDE_GITHUB.cmd`

"Pasar los archivos" a la PC **no es copiarlos a mano**: Git los baja de
GitHub a la carpeta del proyecto. El archivo `ACTUALIZAR_DESDE_GITHUB.cmd`
hace todo el despliegue de un doble clic:

1. revisa que no haya archivos modificados a mano (si los hay, se detiene sin
   tocar nada y los muestra);
2. muestra qué hay de nuevo y pide escribir `SI`;
3. detiene el sistema, deja una rama de respaldo `respaldo-<commit>` y copia
   la base auxiliar a `%USERPROFILE%\respaldo_gtg`;
4. trae lo nuevo solo si avanza en línea recta (`git merge --ff-only`: nunca
   mezcla, reescribe ni borra);
5. instala dependencias solo si cambiaron, construye el frontend y arranca;
6. si el build falla, vuelve sola a la versión anterior y la arranca.

**La primera vez** el archivo todavía no está en la PC: hay que bajarlo con
un único comando, desde la carpeta del proyecto (con el sistema detenido):

```cmd
cd /d "CARPETA_PROYECTO"
DETENER_GTG_BIDATA_REMOTO.cmd
git switch master
git pull origin master
```

Desde ahí, cada actualización es doble clic en `ACTUALIZAR_DESDE_GITHUB.cmd`.
Lo que sigue (Pasos 0-16) es el mismo proceso explicado a mano, por si algo
se detiene y hay que mirar de cerca.

## Paso 0. Encontrar las rutas de TU PC (no adivinarlas)

Hacen falta dos rutas: la **carpeta del proyecto** (la que tiene
`INICIAR_GTG_BIDATA_REMOTO.cmd`) y la **base auxiliar** (`META_DB_PATH`).

1. Buscar la carpeta del proyecto (desde cualquier carpeta; puede tardar
   unos minutos):

   ```cmd
   where /r "%USERPROFILE%" INICIAR_GTG_BIDATA_REMOTO.cmd
   ```

   Si no aparece, probar en el disco entero: `where /r C:\ INICIAR_GTG_BIDATA_REMOTO.cmd`
   (y `D:\` si hay otro disco). El archivo `.env.example` del repo menciona
   `C:\Users\Intel\Documents\BD_MEJORADA` como ejemplo: **compruébalo**, no
   lo des por hecho.

   La carpeta que aparezca (sin el nombre del archivo) es la **carpeta del
   proyecto**. En esta guía la llamamos `CARPETA_PROYECTO`.

2. Entrar y confirmar que es un repositorio Git:

   ```cmd
   cd /d "CARPETA_PROYECTO"
   git rev-parse --show-toplevel
   ```

   Debe repetir la misma carpeta. Si dice que `git` no se reconoce, ir al
   Paso 2 y volver.

3. Ver dónde está la base auxiliar (desde `CARPETA_PROYECTO`):

   ```cmd
   findstr /b /c:"META_DB_PATH" .env
   ```

   Si no imprime nada, la base está en `CARPETA_PROYECTO\data\bd_mejorada_meta.sqlite3`
   (el valor por defecto). Anota la ruta: la llamamos `RUTA_BASE_AUXILIAR`.

> **No copies ni compartas el contenido de `.env`**: tiene secretos. Este
> comando solo muestra la línea de la base auxiliar.

## Paso 1. Ver el trabajo nuevo en GitHub

1. Abrir `https://github.com/jhordyolartesuarez-collab/GTG_BIDATA` (con tu
   cuenta).
2. Arriba a la izquierda, el selector de ramas (dice `master`): elegir
   `claude/vibrant-thompson-tbsyw7`.
3. "Commits": los commits nuevos son desde `1aa9983` (Fase 2) hasta el
   último de documentación de esta entrega. La lista completa está en
   [[ENTREGA_FASES_1_A_4]].

## Paso 2. Tener Git instalado

En CMD (cualquier carpeta):

```cmd
git --version
```

Si responde algo como `git version 2.x`, ya está. Si dice que no se
reconoce: instalar desde `https://git-scm.com/download/win` con las opciones
por defecto (o `winget install --id Git.Git -e`), **cerrar y abrir** de
nuevo CMD y repetir `git --version`.

## Paso 3. ¿Clonar? Solo si NO existe la carpeta del proyecto

La PC servidora **ya tiene** la carpeta del proyecto con `.env`,
`backend\.venv`, `frontend\node_modules` y la base auxiliar: **no clones
encima de ella**. Clonar solo sirve para tener una copia aparte (por
ejemplo, en otra PC):

```cmd
cd /d "%USERPROFILE%\Documents"
git clone https://github.com/jhordyolartesuarez-collab/GTG_BIDATA.git GTG_BIDATA_copia
```

El resto de la guía es sobre la carpeta del proyecto que ya existe.

## Paso 4. Ver en qué rama y estado estás

Desde `CARPETA_PROYECTO`:

```cmd
cd /d "CARPETA_PROYECTO"
git branch --show-current
git remote -v
git status
git log --oneline -5
```

- La rama normalmente es `master`.
- `git remote -v` debe mostrar el repo de GitHub de arriba como `origin`.
- `git status` dice si hay cambios locales sin commitear.

## Paso 5. Respaldar antes de tocar nada

Desde `CARPETA_PROYECTO`:

1. Detener el sistema: `DETENER_GTG_BIDATA_REMOTO.cmd` (doble clic o
   escribirlo en CMD estando en la carpeta).
2. Marcar el punto actual con una rama de respaldo (no cambia nada, solo
   recuerda dónde estabas):

   ```cmd
   git branch respaldo-antes-fases-1-4
   ```

3. Si `git status` mostró cambios locales, guardarlos aparte (no se borran):

   ```cmd
   mkdir "%USERPROFILE%\respaldo_gtg"
   git diff > "%USERPROFILE%\respaldo_gtg\cambios_locales.diff"
   git stash push -u -m "respaldo antes de fases 1-4"
   git stash list
   ```

   `git stash list` debe mostrar el respaldo. Si `git status` estaba
   limpio, saltar este punto.

4. Copiar la base auxiliar (con el sistema detenido):

   ```cmd
   mkdir "%USERPROFILE%\respaldo_gtg"
   copy "RUTA_BASE_AUXILIAR" "%USERPROFILE%\respaldo_gtg\meta_antes_fases_1_4.sqlite3"
   ```

   (Si `mkdir` dice que ya existe, no pasa nada.)

## Paso 6. Traer los commits nuevos

**Opción A (recomendada, igual que las veces anteriores):** en GitHub,
crear el Pull Request de `claude/vibrant-thompson-tbsyw7` hacia `master` y
presionar **Merge pull request** (GitHub verifica que no hay conflictos; hoy
no los hay). Luego, desde `CARPETA_PROYECTO`:

```cmd
git switch master
git pull origin master
```

**Opción B (sin pasar por la web):** desde `CARPETA_PROYECTO`:

```cmd
git switch master
git fetch origin
git merge --no-ff origin/claude/vibrant-thompson-tbsyw7 -m "Fases 1-4: rendimiento, EVENTURA y casos de Fotos de fuentes"
```

Si guardaste cambios locales en el Paso 5.3, recuperarlos ahora:

```cmd
git stash pop
```

## Paso 7. Si aparece un conflicto (sin perder archivos)

Git avisa `CONFLICT (content): Merge conflict in <archivo>`.

1. **No borres nada.** Mirar qué pasó: `git status`.
2. Para volver a como estaba antes del intento (todo intacto):
   - si fue en el `merge`/`pull`: `git merge --abort`
   - si fue en el `stash pop`: tu respaldo **no** se borra cuando hay
     conflicto (sigue en `git stash list` y en `cambios_locales.diff`); no
     corras otros comandos y pasa al punto 3.
3. Mandar la salida de `git status` (y el nombre del archivo) para
   resolverlo juntos. En el archivo en conflicto Git marca las dos versiones
   entre `<<<<<<<`, `=======` y `>>>>>>>`; se deja la que corresponde, se
   borran las marcas, y luego `git add <archivo>` y `git commit`.

## Paso 8. Instalar dependencias

Estas fases **no agregan dependencias nuevas**, pero correrlo no hace daño
y deja todo igual a lo probado. Desde `CARPETA_PROYECTO`:

```cmd
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm ci
cd ..
```

(Si `npm ci` falla por permisos de archivos abiertos, cerrar el sistema y
VS Code y repetir; como alternativa `npm install`.)

## Paso 9. Variables de entorno (`.env`)

- **No hay variables nuevas obligatorias.** Opcional: `REQUEST_TIMING_LOG`
  (por defecto `true`, deja el registro de tiempos en `logs\tiempos_peticiones.log`).
- `.env` **no** está en Git (`.gitignore`) y nunca debe subirse. Para
  comprobar que Git lo ignora, desde `CARPETA_PROYECTO`:

  ```cmd
  git check-ignore -v .env
  ```

  Debe responder `.gitignore:...:.env`. Si `git status` llegara a mostrar
  `.env`, **no** hagas `git add` de ese archivo.

## Paso 10. Migraciones de la base auxiliar

Son **automáticas**: al arrancar, el backend agrega lo nuevo (tablas
`casos`, `caso_eventos`, `caso_evidencias`, `permisos_funcionales`, columnas
`users.debe_cambiar_password` y `notifications.destinatario`). No se
corre ningún comando aparte y no se edita SQLite a mano. El respaldo del
Paso 5.4 es la red de seguridad.

## Paso 11. Construir el frontend y arrancar

Desde `CARPETA_PROYECTO`:

```cmd
CONSTRUIR_FRONTEND.cmd
INICIAR_GTG_BIDATA_REMOTO.cmd
ESTADO_GTG_BIDATA_REMOTO.cmd
```

`CONSTRUIR_FRONTEND.cmd` debe terminar con `OK: frontend\dist\index.html`.
`ESTADO_GTG_BIDATA_REMOTO.cmd` debe mostrar `Estado:  ACTIVO` en el backend y la salud local correcta.

## Paso 12. Aplicar al entorno operativo (usuarios y permisos)

Desde `CARPETA_PROYECTO`, con el backend ya actualizado:

```cmd
CREAR_USUARIO_EVENTURA.cmd
OTORGAR_PERMISOS_CASOS.cmd
```

- `CREAR_USUARIO_EVENTURA.cmd` muestra **una sola vez** la contraseña
  temporal de EVENTURA: anotarla y entregarla en persona. Si EVENTURA ya
  existe, lo dice y no crea otro.
- `OTORGAR_PERMISOS_CASOS.cmd` da `INFORMES_OT` a JSERNA y
  `AUTORIDAD_CASOS` a EVENTURA (si ya los tienen, no cambia nada).

## Paso 13. Verificar que la PC tiene exactamente lo último

Desde `CARPETA_PROYECTO`:

```cmd
git fetch origin
git status
git log --oneline -1
git log --oneline -1 origin/claude/vibrant-thompson-tbsyw7
dir frontend\dist\index.html
```

- `git status`: "nothing to commit, working tree clean" (o solo tus cambios
  recuperados del Paso 6).
- Con la Opción A, el último commit es el merge del Pull Request; con la B,
  el merge local. En ambos casos
  `git merge-base --is-ancestor origin/claude/vibrant-thompson-tbsyw7 HEAD && echo AL DIA`
  debe imprimir `AL DIA`.
- La fecha de `frontend\dist\index.html` debe ser la de hoy (build nuevo).
- En la app: el menú tiene **Casos** y la Ayuda tiene "¿Cómo abro un caso
  de una observación?".

## Paso 14. Verificar el ingreso de EVENTURA

1. En el celular o PC de EVENTURA: entrar a la app con `EVENTURA` y la
   contraseña temporal → "Dispositivo pendiente de autorización".
2. JOLARTE, desde su celular principal: **Avanzado → Dispositivos** →
   aprobar el de EVENTURA.
3. EVENTURA vuelve a tocar "Ingresar" → la app la lleva directo a
   **Cambiar contraseña** (mínimo 8 caracteres). Tras cambiarla entra a
   Fotos de fuentes con el menú: Buscar productos, Fotos de fuentes, Casos,
   Cuenta y tema, Ayuda (sin Dashboard ni herramientas de administración).

## Paso 15. Validar Fotos de fuentes con dos personas

Con dos dispositivos **a través de Funnel** (por ejemplo MLUIS en su
celular con datos móviles y EVENTURA en la PC):

1. MLUIS: Fotos de fuentes → packing → ventana propia → en un modelo,
   **⚠ Observación** → motivo → Guardar → **📋 Abrir caso**. Se abre el
   caso en su ventana.
2. EVENTURA: la campana 🔔 muestra "Caso #N … por revisar"; tocarla abre el
   caso. **Tomar en revisión** → en la pantalla de MLUIS el estado cambia
   solo, sin recargar (en pruebas locales tardó ~1-3 s).
3. MLUIS escribe un comentario con `@EVENTURA` → EVENTURA ve "MLUIS está
   escribiendo…" y luego el comentario; le llega la mención en la campana.
4. MLUIS activa modo avión 10 s y lo quita → aparece el aviso amarillo y
   luego se va solo; nada aparece duplicado.
5. Seguir el flujo hasta **Dar visto bueno final** y **Cerrar caso** con
   JSERNA registrando la solución y la OT (o "no lleva OT").

Si el cambio de estado **no** llega solo a través de Funnel (pero sí al
recargar), anotarlo: sería el punto a revisar del stream SSE por Funnel.

## Paso 16. Si algo falla: volver atrás

Desde `CARPETA_PROYECTO`:

1. `DETENER_GTG_BIDATA_REMOTO.cmd`
2. Volver el código al punto de respaldo (no borra nada; la versión nueva
   sigue en `master` y en GitHub):

   ```cmd
   git switch respaldo-antes-fases-1-4
   CONSTRUIR_FRONTEND.cmd
   INICIAR_GTG_BIDATA_REMOTO.cmd
   ```

3. **La base auxiliar no hace falta restaurarla**: lo agregado es
   compatible con la versión anterior (tablas y columnas extra que esa
   versión ignora). Restaurar la copia del Paso 5.4 solo si se lo pide
   soporte, siempre con el sistema detenido, sabiendo que se pierden los
   casos y avisos creados después:

   ```cmd
   copy "%USERPROFILE%\respaldo_gtg\meta_antes_fases_1_4.sqlite3" "RUTA_BASE_AUXILIAR"
   ```

4. Para volver a la versión nueva más tarde: `git switch master`,
   `CONSTRUIR_FRONTEND.cmd`, `INICIAR_GTG_BIDATA_REMOTO.cmd`.

Alternativa sin cambiar de rama (deja constancia en el historial): con la
Opción A, en GitHub el Pull Request tiene el botón **Revert**, que crea otro
Pull Request que deshace todo; luego `git pull origin master` en la PC y
los pasos 11 en adelante.
