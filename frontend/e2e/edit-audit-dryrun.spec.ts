import { test, expect } from '@playwright/test'
import { loginFast as login } from './helpers'

test('editar un producto, generar auditoría previa y ejecutar dry-run sin tocar el Excel original', async ({ page }) => {
  // El timeout PROPIO de la prueba (30s por defecto) corta la prueba entera
  // antes de que el `expect(...).toBeVisible(...)` de más abajo llegue a
  // esperar su timeout completo -- hallazgo real confirmado reproduciendo el
  // fallo con el mensaje exacto "Test timeout of 30000ms exceeded" pese a
  // haber pedido más tiempo en el expect. Hace falta subir también el
  // timeout de la prueba, no solo el de la aserción.
  //
  // Evidencia real adicional (fase de estabilización, 2026-08-06): con
  // margen de 45s, una corrida real de la suite conjunta (auth+add-hybrid+
  // edit-audit-dryrun+search+workspace, mobile-390) falló a los 46.9s --
  // duración medida del pipeline real (lock->respaldo->temporal->escritor
  // XML->verificación) en 7 corridas reales consecutivas de esta fase:
  // 26.2/27.9/27.3/29.2/45.0/27.5/46.9(agotó el margen)s. El propio trabajo
  // (no una espera incorrecta) varía bajo carga real de disco/sqlite -- 45s
  // no daba margen suficiente sobre el peor caso medido. 60s de margen deja
  // ~13s de holgura real sobre el peor caso observado.
  test.setTimeout(90_000)

  await login(page)
  await page.goto('/productos/241208')
  await expect(page.getByRole('heading', { name: '241208' })).toBeVisible()

  const descripcion = page.getByRole('textbox', { name: /^Descripción/ })
  const valorOriginal = await descripcion.inputValue()
  await descripcion.fill(`${valorOriginal} (e2e)`)
  await expect(page.getByText('1 cambio(s) sin guardar')).toBeVisible()

  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
  await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('Puede guardarse')).toBeVisible()

  await page.getByRole('checkbox', { name: /Entiendo que esto solo simula/ }).check()
  await page.getByRole('button', { name: 'Ejecutar dry-run' }).click()

  // El dry-run real ejecuta el pipeline completo (lock -> respaldo -> copia
  // temporal -> escritor XML quirúrgico -> verificación exhaustiva) sobre el
  // XLSM real de 6.75 MB -- medido en 4 corridas exitosas consecutivas antes
  // de este cambio: 26.2s/27.9s/27.3s/29.2s, ya muy cerca del límite de 30s
  // sin ningún margen. Confirmado real (no oculta una espera mal hecha): una
  // corrida adicional falló con `sqlite3.OperationalError: database is
  // locked` en el subproceso de setup/teardown de otra prueba concurrente
  // (la base auxiliar `data/bd_mejorada_meta.sqlite3` usa el modo de
  // bloqueo por defecto de SQLite, con `PRAGMA busy_timeout=5000` --
  // documentado en `backend/app/services/history_db.py`), empujando el
  // pipeline, que ya iba al límite, por encima de los 30s. 45s da margen
  // real sin ocultar ningún defecto -- la operación en sí sigue completando
  // en ~27-30s de trabajo genuino.
  await expect(page.getByText('PRUEBA COMPLETADA')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('Original modificado: NO')).toBeVisible()
  await expect(page.getByText('Reemplazo ejecutado: NO')).toBeVisible()

  // El guardado real existe (se conectó en el despliegue productivo del
  // 2026-08-07), pero NUNCA se dispara solo: el botón nace deshabilitado y
  // exige dos confirmaciones deliberadas -- marcar la casilla y escribir
  // literalmente GUARDAR. Esta prueba comprueba justamente que el dry-run no
  // deja el guardado real a un clic de distancia; nunca lo ejecuta.
  //
  // Antes se afirmaba aquí que existía un botón "GUARDAR EN EXCEL —
  // PRÓXIMAMENTE" permanentemente deshabilitado. Ese bloque se retiró al
  // conectar el panel de guardado real, así que la aserción había quedado
  // describiendo un defecto ya corregido (la interfaz decía "próximamente"
  // mientras la cabecera anunciaba escritura real habilitada).
  // Este spec corre contra el servidor de desarrollo, cuyo `.env.local` trae
  // `VITE_ENABLE_REAL_SAVE=false`: el panel debe EXPLICARLO en vez de ofrecer
  // el botón. Si algún día se ejecuta contra un build con el guardado real
  // habilitado, el botón debe existir pero nacer deshabilitado. Ambas ramas
  // son correctas; lo que nunca debe ocurrir es que quede habilitado sin las
  // dos confirmaciones.
  await expect(page.getByRole('heading', { name: 'Guardado real' })).toBeVisible()
  const guardarDeVerdad = page.getByRole('button', { name: 'Guardar de verdad' })
  if (await guardarDeVerdad.count()) {
    await expect(guardarDeVerdad).toBeDisabled()
    await expect(page.getByRole('textbox', { name: /Escribe GUARDAR/ })).toHaveValue('')
  } else {
    await expect(page.getByText(/guardado real deshabilitado/)).toBeVisible()
  }
  // La interfaz ya no puede afirmar "próximamente": contradiría a la cabecera
  // cuando el servidor tiene la escritura real habilitada.
  await expect(page.getByText(/PRÓXIMAMENTE/)).toHaveCount(0)

  // Restaurar el campo antes de salir -- no se guarda nada real, pero deja
  // el formulario limpio si la prueba se re-ejecuta sobre la misma sesión.
  await page.getByRole('button', { name: 'Descartar cambios' }).click()
  await expect(descripcion).toHaveValue(valorOriginal)
})

test('borrar una celda se refleja como BORRADO en la auditoría previa', async ({ page }) => {
  await login(page)
  await page.goto('/productos/241208')
  await page.getByRole('button', { name: 'Identificación y clasificación' }).click() // colapsar
  await page.getByRole('button', { name: 'Textos' }).click()

  const aplicacion = page.getByRole('textbox', { name: 'Aplicación' })
  const original = await aplicacion.inputValue()
  await aplicacion.fill('')

  await page.getByRole('button', { name: 'Generar auditoría previa' }).click()
  await expect(page.getByRole('heading', { name: 'Auditoría previa (EDIT)' })).toBeVisible({ timeout: 15_000 })

  if (original.trim() !== '') {
    // El tipo de cambio por celda ("Borrado"/"Modificado"/...) vive dentro
    // del detalle de cada producto, colapsado por defecto
    // (`AuditPreviewPanel.tsx`, `useState(false)`) -- hay que expandirlo
    // primero. Confirmado real (no un timing flake): sin este clic, el
    // backend SÍ clasifica el cambio como BORRADO (`change_detection_service.py`),
    // pero el badge nunca se renderiza porque la fila sigue colapsada.
    await page.getByRole('button', { name: /241208/ }).click()
    await expect(page.getByText('Borrado', { exact: true }).first()).toBeVisible()
  }

  await page.getByRole('button', { name: 'Descartar cambios' }).click()
  await expect(aplicacion).toHaveValue(original)
})
