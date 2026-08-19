import { useInstallPrompt } from './useInstallPrompt'

export function InstallPwaButton() {
  const { canInstall, promptInstall } = useInstallPrompt()
  if (!canInstall) return null

  return (
    <button
      type="button"
      onClick={() => void promptInstall()}
      className="hidden items-center gap-1.5 rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm font-medium hover:bg-[var(--color-neutral-bg)] sm:inline-flex"
      title="Instalar GTG.BIDATA como aplicación"
    >
      <span aria-hidden="true">⬇</span> Instalar
    </button>
  )
}
