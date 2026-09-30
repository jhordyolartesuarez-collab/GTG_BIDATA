const $ = (id) => document.getElementById(id)

function pintar(e) {
  if (!e) return
  $('iniciar').disabled = e.corriendo
  $('parar').disabled = !e.corriendo
  $('progreso').textContent = e.total
    ? `${e.hechos} de ${e.total}${e.corriendo && e.actual ? ` — ${e.actual}` : ''}${e.corriendo ? '' : ' — terminado'}`
    : ''
  $('filas').value = (e.filas || []).join('\n')
  $('copiar').disabled = !(e.filas || []).length
  const lista = (id, items) => {
    const ul = $(id)
    ul.replaceChildren(...(items || []).map((x) => { const li = document.createElement('li'); li.textContent = `${x.modelo}: ${x.motivo}`; return li }))
  }
  lista('fallos', e.fallos)
  lista('avisos', e.avisos)
}

chrome.storage.local.get('estado').then(({ estado }) => pintar(estado))
// Despierta al service worker (si el navegador lo durmió) y trae su estado vivo.
chrome.runtime.sendMessage({ tipo: 'estado' }).then((r) => pintar(r?.estado)).catch(() => {})
chrome.runtime.onMessage.addListener((m) => { if (m?.tipo === 'estado') pintar(m.estado) })

$('iniciar').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ tipo: 'iniciar', texto: $('modelos').value })
  if (!r?.ok) $('progreso').textContent = r?.motivo || 'No se pudo iniciar.'
  else if (r.rechazados?.length) $('progreso').textContent = `Se omitieron ${r.rechazados.length} línea(s) con =, +, - o @.`
})
$('parar').addEventListener('click', () => chrome.runtime.sendMessage({ tipo: 'parar' }))
$('copiar').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText($('filas').value); $('copiar').textContent = 'Copiado' } catch { $('copiar').textContent = 'No se pudo copiar' }
  setTimeout(() => { $('copiar').textContent = 'Copiar filas' }, 2000)
})
$('diag').addEventListener('click', async () => {
  const r = await chrome.runtime.sendMessage({ tipo: 'diagnostico' })
  const caja = $('diagSalida')
  caja.hidden = false
  caja.value = JSON.stringify(r?.diagnostico ?? {}, null, 1)
  caja.select()
})
