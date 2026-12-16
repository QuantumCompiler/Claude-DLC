import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@ink/tokens/tokens.css'
import '@ink/react/base.css'
import { Gallery } from './Gallery'

createRoot(document.getElementById('root')!).render(<StrictMode><Gallery /></StrictMode>)
