#!/usr/bin/env node
// Verificación repetible (Fase 5, docs/CAPTURA_FUENTES_EQUIPO.md): confirma
// que el Web Worker del escáner (scannerWorker.ts) carga OpenCV.js y deja
// `cv.Mat` definido bajo la CSP REAL que sirve el backend para
// /assets/scanner-worker-*.js -- no alcanza con que el build compile ni con
// que el typecheck pase (así se había dado por arreglado el escáner en la
// Fase 2 sin cargarlo nunca en un navegador real).
//
// Requiere:
//   1. `npm run build` ya corrido (frontend/dist/assets tiene el worker).
//   2. El backend real sirviendo ESE build (FRONTEND_DIST_DIR=frontend/dist)
//      en BASE_URL (por defecto http://127.0.0.1:8000).
//
// Uso: node frontend/scripts/verificar_escaner_worker.mjs
//      BASE_URL=http://otro-host:8000 node frontend/scripts/verificar_escaner_worker.mjs
//
// No forma parte de la suite e2e (frontend/e2e/*.spec.ts, playwright.config.ts):
// esa corre contra el servidor de desarrollo de Vite (puerto 5173), que
// nunca manda la CSP real del backend -- este script tiene que pegarle al
// backend de verdad sirviendo el build.
import { readdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const BASE_URL = process.env.BASE_URL || 'http://127.0.0.1:8000'
const ASSETS_DIR = path.join(__dirname, '..', 'dist', 'assets')

function rutaDelWorker() {
  let archivos
  try {
    archivos = readdirSync(ASSETS_DIR)
  } catch {
    throw new Error(`No existe ${ASSETS_DIR} -- corré "npm run build" en frontend/ primero.`)
  }
  const archivo = archivos.find((f) => /^scanner-worker-.*\.js$/.test(f))
  if (!archivo) {
    throw new Error(`No se encontró scanner-worker-*.js en ${ASSETS_DIR} -- corré "npm run build" primero.`)
  }
  return `/assets/${archivo}`
}

async function main() {
  const rutaWorker = rutaDelWorker()
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage()
    await page.goto(BASE_URL)

    const resultado = await page.evaluate(async (ruta) => {
      return await new Promise((resolve) => {
        let resuelto = false
        const terminar = (valor) => {
          if (resuelto) return
          resuelto = true
          clearTimeout(limite)
          resolve(valor)
        }
        const worker = new Worker(ruta, { type: 'module' })
        const limite = setTimeout(() => terminar({ ok: false, motivo: 'timeout (30s) esperando el mensaje "listo"' }), 30000)
        worker.onmessage = (e) => {
          if (e.data?.tipo === 'listo') {
            terminar({ ok: e.data.tieneMat === true, motivo: e.data.tieneMat ? null : 'cv.Mat no está definido' })
            worker.terminate()
          } else if (e.data?.tipo === 'error-carga') {
            terminar({ ok: false, motivo: 'el worker reportó error-carga (sin red, o CSP bloqueando el eval)' })
            worker.terminate()
          }
        }
        worker.onerror = (e) => terminar({ ok: false, motivo: `worker.onerror: ${e.message}` })
      })
    }, rutaWorker)

    if (resultado.ok) {
      console.log(`OK: ${rutaWorker} cargó OpenCV.js bajo la CSP real del backend y cv.Mat está definido.`)
      process.exitCode = 0
    } else {
      console.error(`FALLA (${rutaWorker}): ${resultado.motivo}`)
      process.exitCode = 1
    }
  } finally {
    await browser.close()
  }
}

main().catch((err) => {
  console.error(err.message)
  process.exitCode = 1
})
