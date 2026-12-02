import { useEffect, useState } from 'react'

// Evento no estándar de Chromium (Chrome/Edge/Android) -- no tiene tipo en
// lib.dom.ts todavía, se declara mínimamente aquí en vez de agregar una
// dependencia solo por esto.
interface BeforeInstallPromptEvent extends Event {
  prompt(): Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export function isStandaloneNow(): boolean {
  if (typeof window === 'undefined') return false
  // iOS Safari expone `navigator.standalone`; el resto sigue la media query estándar.
  const iosStandalone = (window.navigator as { standalone?: boolean }).standalone === true
  return iosStandalone || window.matchMedia?.('(display-mode: standalone)').matches === true
}

/** Sección 14 del encargo: solo ofrece instalar cuando el navegador dispara
 * `beforeinstallprompt` (Chrome/Edge/Android) y la app todavía no corre en
 * modo standalone -- nunca se muestra el botón sin una condición real de
 * instalación disponible (Safari/iOS nunca dispara este evento; ver
 * docs/PWA_INSTALLATION_GUIDE.md para las instrucciones manuales de iOS). */
export function useInstallPrompt() {
  const [deferredEvent, setDeferredEvent] = useState<BeforeInstallPromptEvent | null>(null)
  const [isStandalone, setIsStandalone] = useState(isStandaloneNow)

  useEffect(() => {
    function onBeforeInstallPrompt(e: Event) {
      e.preventDefault()
      setDeferredEvent(e as BeforeInstallPromptEvent)
    }
    function onInstalled() {
      setDeferredEvent(null)
      setIsStandalone(true)
    }
    window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])

  const canInstall = deferredEvent !== null && !isStandalone

  async function promptInstall(): Promise<void> {
    if (!deferredEvent) return
    await deferredEvent.prompt()
    await deferredEvent.userChoice
    setDeferredEvent(null)
  }

  return { canInstall, isStandalone, promptInstall }
}
