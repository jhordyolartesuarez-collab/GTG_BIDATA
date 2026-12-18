const TRAZOS = {
  atras: 'M15 5l-7 7 7 7', cerrar: 'M6 6l12 12M18 6L6 18', enviar: 'M4 12l16-8-6 16-3-7z', bajar: 'M6 9l6 6 6-6',
  pincel: 'M14 4l6 6-8 6-4-4zM8 12c-4 1-2 5-5 7 4 1 8 0 8-4', abrir: 'M14 5h5v5M19 5l-8 8M11 6H5v13h13v-6',
  clip: 'M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.3 3.3 0 0 1 4.7 4.7L9.5 17a1.6 1.6 0 0 1-2.3-2.3L15 7',
  buscar: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4', mas: 'M12 5v14M5 12h14',
  responder: 'M10 8V5l-7 6 7 6v-3c4.5 0 7.6 1.3 10 4.5C19 13 16 9 10 8z',
  reenviar: 'M14 8V5l7 6-7 6v-3c-4.5 0-7.6 1.3-10 4.5C5 13 8 9 14 8z',
  estrella: 'M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.8L12 16.8l-5.2 2.8 1-5.8-4.3-4.1 5.9-.8z',
  basura: 'M4 7h16M9 7V4.5h6V7M6 7l1 13h10l1-13M10 11v5M14 11v5', copiar: 'M9 9h11v11H9zM5 15H4V4h11v1',
  puntos: 'M12 4a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6zM12 10.7a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6zM12 17.4a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6z', lapiz: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
  info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5M12 7.6v.4',
} as const

export function IconoChat({ nombre }: { nombre: keyof typeof TRAZOS }) {
  return <svg className="chat-i" viewBox="0 0 24 24" aria-hidden="true"><path d={TRAZOS[nombre]} /></svg>
}
