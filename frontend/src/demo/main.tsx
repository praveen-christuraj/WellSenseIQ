import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ThemeModeProvider } from '../context/ThemeContext'
import '@fontsource-variable/inter'
import '../styles.css'
import '../styles/operationsV2.css'
import DemoBoard from './DemoBoard'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeModeProvider><DemoBoard/></ThemeModeProvider>
  </StrictMode>,
)
