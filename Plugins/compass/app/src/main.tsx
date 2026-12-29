import '@ink/tokens/tokens.css'
import '@ink/react/base.css'
import './app.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { EmptyState } from '@ink/react'
import { TOKEN } from './api'
import { App } from './App'

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    {TOKEN ? <App /> : (
      <EmptyState title="This page has no key">
        Run "/compass:info open" in Claude Code. After that, this address works in this browser.
      </EmptyState>
    )}
  </StrictMode>,
)
