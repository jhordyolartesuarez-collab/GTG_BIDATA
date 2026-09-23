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
    } else {
      console.error(`FALLA (${rutaWorker}): ${resultado.motivo}`)
      process.exitCode = 1
      return
    }

    // Fase 6: caso sintético de punta a punta (detectar + corregir) -- lo
    // de arriba solo confirma que `cv.Mat` existe, nunca que el pipeline
    // real de Canny/findContours/warpPerspective funcione bajo la CSP real.
    // Cuadro blanco sobre fondo oscuro en un OffscreenCanvas 320x240 --
    // mismo tamaño que el frame de detección real (ver INTERVALO_DETECCION_MS
    // en CameraCapture.tsx) y con área > 20% del frame (mismo umbral que
    // `detectarContorno` en scannerWorker.ts), para que Canny+findContours
    // lo reconozca como un documento.
    const resultadoSintetico = await page.evaluate(async (ruta) => {
      function crearImageData() {
        const canvas = new OffscreenCanvas(320, 240)
        const ctx = canvas.getContext('2d')
        ctx.fillStyle = '#000000'
        ctx.fillRect(0, 0, 320, 240)
        ctx.fillStyle = '#ffffff'
        ctx.fillRect(60, 45, 200, 150)
        return ctx.getImageData(0, 0, 320, 240)
      }
      return await new Promise((resolve) => {
        let resuelto = false
        let etapa = 'cargando'
        const terminar = (valor) => {
          if (resuelto) return
          resuelto = true
          clearTimeout(limite)
          resolve(valor)
        }
        const worker = new Worker(ruta, { type: 'module' })
        const limite = setTimeout(
          () => terminar({ ok: false, motivo: `timeout (30s) en etapa "${etapa}"` }), 30000,
        )
        worker.onmessage = (e) => {
          const msg = e.data
          if (msg?.tipo === 'listo') {
            if (!msg.tieneMat) { terminar({ ok: false, motivo: 'cv.Mat no está definido' }); worker.terminate(); return }
            etapa = 'detectando'
            const imageData = crearImageData()
            worker.postMessage({ tipo: 'detectar', imageData }, [imageData.data.buffer])
            return
          }
          if (msg?.tipo === 'error-carga') {
            terminar({ ok: false, motivo: 'error-carga' }); worker.terminate(); return
          }
          if (msg?.tipo === 'contorno') {
            if (!msg.puntos || msg.puntos.length !== 4) {
              terminar({ ok: false, motivo: `detectar no encontró un cuadrilátero de 4 puntos (recibido: ${JSON.stringify(msg.puntos)})` })
              worker.terminate()
              return
            }
            etapa = 'corrigiendo'
            const imageData = crearImageData()
            worker.postMessage({ tipo: 'corregir', id: 'verificacion', imageData, esquinas: msg.puntos }, [imageData.data.buffer])
            return
          }
          if (msg?.tipo === 'corregida') {
            const ok = msg.imageData?.width > 0 && msg.imageData?.height > 0
            terminar({ ok, motivo: ok ? null : `corregida con tamaño inválido (${msg.imageData?.width}x${msg.imageData?.height})` })
            worker.terminate()
            return
          }
          if (msg?.tipo === 'error') {
            terminar({ ok: false, motivo: `corregir devolvió "error" para id=${msg.id}` })
            worker.terminate()
          }
        }
        worker.onerror = (e) => terminar({ ok: false, motivo: `worker.onerror en etapa "${etapa}": ${e.message}` })
      })
    }, rutaWorker)

    if (resultadoSintetico.ok) {
      console.log(`OK: ${rutaWorker} detectó y corrigió el cuadro sintético de punta a punta.`)
      process.exitCode = 0
    } else {
      console.error(`FALLA (caso sintético, ${rutaWorker}): ${resultadoSintetico.motivo}`)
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
