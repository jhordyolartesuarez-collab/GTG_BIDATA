import { test } from 'node:test'
import assert from 'node:assert/strict'
import { construirFilaTsv, dividirModelos, elegirEquipo, interpretarCamposAms, limpiarCelda, modalAPipes, parsearPeso, validarModal } from '../lib/parse.js'

const MODAL = 'Número de parte\nNúmero de repuesto\nCódigo\nAA048S00050\nTWLC1256-SP-55\nTG11512526-SP-33\nTG11515026-SP-33\nTWLC1256\nTG11512526\nTG11515026\n'
const AMS = { numeroParte: 'AA048S00050', unidad: 'pcs', peso: '0.81', facilDanar: 'Yes', equipo: { codigo: 'TWLC1256', nombre: 'Cortadora De Cerámica' } }

test('dividirModelos: quita vacíos y repetidos, rechaza fórmulas', () => {
  const r = dividirModelos('a-1\n\n A-1 \nb-2\n=cmd()\n-x')
  assert.deepEqual(r.modelos, ['a-1', 'b-2'])
  assert.equal(r.rechazados.length, 2)
  const dos = dividirModelos('ab\tdescripcion\nok-1')
  assert.deepEqual(dos.modelos, ['ok-1'])
  assert.equal(dos.rechazados.length, 1)
})

test('parsearPeso', () => {
  assert.equal(parsearPeso('0.81'), '0.81')
  assert.equal(parsearPeso('0,81 kg'), '0.81')
  assert.equal(parsearPeso('0'), '0')
  assert.equal(parsearPeso(''), null)
  assert.equal(parsearPeso('n/a'), null)
  assert.equal(parsearPeso('250 g'), null) // otra unidad: no se adivina
  assert.equal(parsearPeso('1,234.5'), null)
  assert.equal(parsearPeso('-0.5'), null)
})

test('modalAPipes da el formato que entiende el backend', () => {
  assert.equal(modalAPipes(MODAL), 'Número de parte|Número de repuesto|Código|AA048S00050|TWLC1256-SP-55|TG11512526-SP-33|TG11515026-SP-33|TWLC1256|TG11512526|TG11515026')
})

test('modalAPipes separa también por tabulaciones (modal como tabla)', () => {
  assert.equal(modalAPipes('Número de parte\tNúmero de repuesto\tCódigo\nAA1\tB2\tC3'), 'Número de parte|Número de repuesto|Código|AA1|B2|C3')
})

test('validarModal: acepta el del repuesto, rechaza otro o uno descuadrado', () => {
  const pipes = modalAPipes(MODAL)
  assert.equal(validarModal(pipes, 'AA048S00050').ok, true)
  assert.match(validarModal(pipes, 'OTRO').motivo, /no de OTRO/)
  assert.equal(validarModal('AA048S00050|R1|C1|C2', 'AA048S00050').ok, false)
  assert.equal(validarModal('', 'X').ok, false)
  assert.equal(validarModal('AA|R1', 'AA').ok, false)
})

test('elegirEquipo: ignora un índice numérico inicial', () => {
  assert.deepEqual(elegirEquipo([['1', 'TWLC1256', 'Cortadora De Cerámica']]), { codigo: 'TWLC1256', nombre: 'Cortadora De Cerámica' })
  assert.deepEqual(elegirEquipo([[], ['TT5006-2', 'Pistola']]), { codigo: 'TT5006-2', nombre: 'Pistola' })
  assert.equal(elegirEquipo([]), null)
  assert.equal(elegirEquipo(undefined), null)
})

test('interpretarCamposAms', () => {
  const ok = interpretarCamposAms(['AA048S00050', 'Stator', 'pcs', '0.81', 'Yes'])
  assert.equal(ok.ok, true)
  assert.deepEqual(ok.ams, { numeroParte: 'AA048S00050', nombre: 'Stator', unidad: 'pcs', peso: '0.81', pesoOriginal: '0.81', facilDanar: 'Yes' })
  assert.equal(interpretarCamposAms(['', 'x', 'y', '1', 'No']).ok, false)
  assert.equal(interpretarCamposAms(['a', 'b']).ok, false)
  assert.match(interpretarCamposAms(['AA', 'x', 'pcs', '250 g', 'No']).motivo, /Peso de AMS no reconocido/)
  assert.equal(interpretarCamposAms(['AA', 'x', 'pcs', '', 'No']).ams.peso, null) // peso ausente: vacío, no inventado
})

test('construirFilaTsv: 8 columnas, descripción vacía, compat con |', () => {
  const fila = construirFilaTsv({ modelo: 'TWLC1256-SP-55', ams: AMS, compat: modalAPipes(MODAL) })
  const c = fila.split('\t')
  assert.equal(c.length, 8)
  assert.deepEqual(c.slice(0, 7), ['TWLC1256-SP-55', '', 'AA048S00050', 'pcs', '0.81', 'Yes', 'TWLC1256;Cortadora De Cerámica'])
  assert.ok(c[7].startsWith('Número de parte|'))
})

test('construirFilaTsv: repuesto fuera de togroup deja compat vacío; peso ausente queda vacío', () => {
  const c = construirFilaTsv({ modelo: 'M1', ams: { ...AMS, peso: null }, compat: '' }).split('\t')
  assert.equal(c[4], '')
  assert.equal(c[7], '')
})

test('construirFilaTsv rechaza en vez de inventar', () => {
  assert.throws(() => construirFilaTsv({ modelo: '', ams: AMS, compat: '' }), /modelo/)
  assert.throws(() => construirFilaTsv({ modelo: 'M', ams: { ...AMS, numeroParte: '' }, compat: '' }), /número de parte/)
  assert.throws(() => construirFilaTsv({ modelo: 'M', ams: { ...AMS, equipo: null }, compat: '' }), /equipo/)
  assert.throws(() => construirFilaTsv({ modelo: 'M', ams: { ...AMS, facilDanar: 'quizá' }, compat: '' }), /Yes\/No/)
  assert.throws(() => construirFilaTsv({ modelo: '=1+1', ams: AMS, compat: '' }), /fórmula/)
  assert.throws(() => construirFilaTsv({ modelo: 'M', ams: AMS, compat: 'AA048S00050|R1|-C1' }), /fórmula/) // subcelda del modal
  assert.throws(() => construirFilaTsv({ modelo: '"M', ams: AMS, compat: '' }), /comillas/)
})

test('limpiarCelda no deja tabulaciones ni saltos', () => {
  assert.equal(limpiarCelda('a\tb\n c  '), 'a b c')
})
