const TRAZOS = {
  atras: 'M15 5l-7 7 7 7', cerrar: 'M6 6l12 12M18 6L6 18', enviar: 'M4 12l16-8-6 16-3-7z', bajar: 'M6 9l6 6 6-6',
  pincel: 'M14 4l6 6-8 6-4-4zM8 12c-4 1-2 5-5 7 4 1 8 0 8-4', abrir: 'M14 5h5v5M19 5l-8 8M11 6H5v13h13v-6',
  buscar: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4', mas: 'M12 5v14M5 12h14',
} as const

export function IconoChat({ nombre }: { nombre: keyof typeof TRAZOS }) {
  return <svg className="chat-i" viewBox="0 0 24 24" aria-hidden="true"><path d={TRAZOS[nombre]} /></svg>
}
