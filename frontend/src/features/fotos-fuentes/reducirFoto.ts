// Una foto de la galería o de la cámara del sistema pesa 4-12 MB y el servidor igual la guarda a
// 2000 px como máximo (`_MAX_LADO` en foto_fuentes_service.py): reducirla en el celular antes de
// subirla manda varias veces menos por la red móvil (2026-10-19). La cámara de la app ya captura a
// 1080p y no pasa por acá. Si el navegador no puede (formato raro, sin createImageBitmap), se sube
// la original: nunca se pierde una foto por esto.
const MAX_LADO = 2000
const DESDE_BYTES = 1_500_000

export async function reducirFoto(file: File): Promise<File> {
  if (file.size < DESDE_BYTES || typeof createImageBitmap === 'undefined') return file
  try {
    // `from-image`: respeta la orientación EXIF; el lienzo sale sin EXIF, así el servidor no la vuelve a girar.
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' })
    const k = Math.min(1, MAX_LADO / Math.max(bmp.width, bmp.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bmp.width * k)
    canvas.height = Math.round(bmp.height * k)
    const ctx = canvas.getContext('2d')
    if (!ctx) return file
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height)
    bmp.close()
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9))
    return blob && blob.size < file.size
      ? new File([blob], `${file.name.replace(/\.[^.]*$/, '')}.jpg`, { type: 'image/jpeg' })
      : file
  } catch {
    return file
  }
}
