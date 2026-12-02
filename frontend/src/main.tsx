import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProviders } from './app/providers'
import { AppRouter } from './app/router'
import { instalarRecargaPorVersion } from './app/recargaPorVersion'
import { olvidarRuta } from './app/ultimaRuta'
import './styles/index.css'

instalarRecargaPorVersion()

createRoot(document.getElementById('root')!, {
  onCaughtError: (error) => {
    console.error(error)
    olvidarRuta()
  },
}).render(
  <StrictMode>
    <AppProviders>
      <AppRouter />
    </AppProviders>
  </StrictMode>,
)
