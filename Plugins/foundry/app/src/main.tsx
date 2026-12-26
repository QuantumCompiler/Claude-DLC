import '@ink/tokens/tokens.css'
import '@ink/react/base.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { PHONE, TOKEN } from './api'
import { App } from './App'

// No key kept here: a phone signs in again; this computer's browser needs a link once.
if (!TOKEN && PHONE) location.replace('signin')

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    {TOKEN ? <App /> : (
      <p style={{ padding: 'var(--ink-space-6)' }}>This browser hasn’t opened Foundry yet. Run <code>/foundry:info open</code> in
        Claude Code once: it opens the app here, and from then on this address works by itself in this browser.</p>
    )}
  </StrictMode>,
)
