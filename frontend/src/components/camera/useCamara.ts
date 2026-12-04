// La cámara del celular dentro del sistema: abre el flujo de video y expone lo que el
// celular sepa hacer -- zoom, linterna, cambiar de lente -- sin salir de la app. Lo que
// el navegador no soporte (iOS casi no deja zoom ni linterna) simplemente no aparece:
// todo se detecta con `getCapabilities`, nada se da por hecho.
import { useCallback, useEffect, useRef, useState } from 'react'

export interface RangoZoom {
  min: number
  max: number
  step: number
}

export type EstadoCamara = 'abriendo' | 'lista' | 'error'

/** `MediaTrackCapabilities` en TypeScript todavía no trae zoom/linterna/enfoque. */
interface CapacidadesExtra {
  zoom?: { min: number; max: number; step?: number }
  torch?: boolean
  focusMode?: string[]
}

// 30 fps explícitos (2026-12-04): los videos medidos salían a 6-8 cuadros por segundo. `ideal`, no `min`:
// una cámara que no llega igual abre.
const RESTRICCIONES_VIDEO = { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } }

/** Con las restricciones más completas posibles y, si el navegador las rechaza, sin ellas. */
async function pedirFlujo(deviceId: string | undefined): Promise<MediaStream> {
  // Sin restricciones, getUserMedia suele entregar 640x480 -- por eso se pide alto. 1080p
  // alcanza: el servidor guarda como máximo 2000px por lado, así que un flujo 4K solo
  // gastaba batería (cámara, GPU, codificación y subida).
  const video = deviceId
    ? { deviceId: { exact: deviceId }, ...RESTRICCIONES_VIDEO }
    : { facingMode: 'environment', ...RESTRICCIONES_VIDEO }
  return navigator.mediaDevices.getUserMedia({ video, audio: false })
}

export function useCamara(alNoSoportado: () => void) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const flujoRef = useRef<MediaStream | null>(null)
  const alNoSoportadoRef = useRef(alNoSoportado)
  const [estado, setEstado] = useState<EstadoCamara>('abriendo')
  const [rangoZoom, setRangoZoom] = useState<RangoZoom | null>(null)
  const [zoom, setZoomEstado] = useState(1)
  const [tieneLinterna, setTieneLinterna] = useState(false)
  const [linterna, setLinterna] = useState(false)
  const [camaras, setCamaras] = useState<string[]>([])
  const [indiceCamara, setIndiceCamara] = useState(0)
  const [nombreCamara, setNombreCamara] = useState('')

  useEffect(() => { alNoSoportadoRef.current = alNoSoportado })

  const pista = () => flujoRef.current?.getVideoTracks?.()[0]

  const aplicar = useCallback(async (restriccion: Record<string, unknown>) => {
    try {
      await pista()?.applyConstraints({ advanced: [restriccion] } as MediaTrackConstraints)
      return true
    } catch {
      return false
    }
  }, [])

  const abrir = useCallback(async (deviceId?: string) => {
    flujoRef.current?.getTracks().forEach((t) => t.stop())
    flujoRef.current = null
    const flujo = await pedirFlujo(deviceId)
    flujoRef.current = flujo
    const video = videoRef.current
    if (video) {
      video.srcObject = flujo
      video.play().catch(() => undefined)
    }
    const track = flujo.getVideoTracks?.()[0]
    const capacidades = (track?.getCapabilities?.() ?? {}) as CapacidadesExtra
    setRangoZoom(capacidades.zoom && capacidades.zoom.max > capacidades.zoom.min
      ? { min: capacidades.zoom.min, max: capacidades.zoom.max, step: capacidades.zoom.step ?? 0.1 }
      : null)
    setZoomEstado(capacidades.zoom ? Number((track?.getSettings?.() as { zoom?: number } | undefined)?.zoom ?? capacidades.zoom.min) : 1)
    setTieneLinterna(Boolean(capacidades.torch))
    setLinterna(false)
    // Enfoque continuo donde el celular lo ofrezca: la hoja se enfoca sola al acercarla.
    if (capacidades.focusMode?.includes('continuous')) void aplicar({ focusMode: 'continuous' })
    setNombreCamara(track?.label ?? '')
    // Con el permiso ya dado, enumerateDevices trae las cámaras con nombre.
    try {
      const dispositivos = await navigator.mediaDevices.enumerateDevices?.()
      const lista = (dispositivos ?? []).filter((d) => d.kind === 'videoinput').map((d) => d.deviceId).filter(Boolean)
      setCamaras(lista)
      const actual = track?.getSettings?.().deviceId
      if (actual) setIndiceCamara(Math.max(0, lista.indexOf(actual)))
    } catch {
      setCamaras([])
    }
    setEstado('lista')
  }, [aplicar])

  useEffect(() => {
    let cancelado = false
    ;(async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        alNoSoportadoRef.current()
        return
      }
      try {
        await abrir()
        if (cancelado) {
          flujoRef.current?.getTracks().forEach((t) => t.stop())
          flujoRef.current = null
        }
      } catch {
        if (!cancelado) {
          setEstado('error')
          alNoSoportadoRef.current()
        }
      }
    })()
    return () => {
      cancelado = true
      flujoRef.current?.getTracks().forEach((t) => t.stop())
      flujoRef.current = null
    }
  }, [abrir])

  const setZoom = useCallback(async (valor: number) => {
    if (!rangoZoom) return
    const z = Math.min(rangoZoom.max, Math.max(rangoZoom.min, valor))
    setZoomEstado(z)
    await aplicar({ zoom: z })
  }, [aplicar, rangoZoom])

  const alternarLinterna = useCallback(async () => {
    const nueva = !linterna
    if (await aplicar({ torch: nueva })) setLinterna(nueva)
  }, [aplicar, linterna])

  const cambiarCamara = useCallback(async () => {
    if (camaras.length < 2) return
    const siguiente = (indiceCamara + 1) % camaras.length
    setIndiceCamara(siguiente)
    try {
      await abrir(camaras[siguiente])
    } catch {
      // Esa cámara no abrió: se vuelve a la anterior en vez de dejar la pantalla negra.
      await abrir(camaras[indiceCamara]).catch(() => setEstado('error'))
    }
  }, [abrir, camaras, indiceCamara])

  const obtenerFlujo = useCallback(() => flujoRef.current, [])

  return {
    videoRef, estado, obtenerFlujo,
    rangoZoom, zoom, setZoom,
    tieneLinterna, linterna, alternarLinterna,
    hayVariasCamaras: camaras.length > 1, cambiarCamara, nombreCamara,
  }
}
