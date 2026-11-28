// Registro de AG Grid y tema de la aplicación, compartidos por todas las grillas
// (edición de productos y hoja del almacén).
import { AllCommunityModule, ModuleRegistry, themeQuartz } from 'ag-grid-community'

ModuleRegistry.registerModules([AllCommunityModule])

export const temaGrid = themeQuartz.withParams({
  backgroundColor: 'var(--color-surface)',
  foregroundColor: 'var(--color-text)',
  borderColor: 'var(--color-border)',
  chromeBackgroundColor: 'var(--color-bg)',
  headerBackgroundColor: 'var(--color-bg)',
  headerTextColor: 'var(--color-text)',
  headerFontWeight: 600,
  oddRowBackgroundColor: 'var(--color-bg)',
  rowHoverColor: 'var(--color-neutral-bg)',
  selectedRowBackgroundColor: 'var(--color-info-bg)',
  accentColor: 'var(--color-info)',
  fontFamily: 'inherit',
  fontSize: 13,
  spacing: 6,
})
