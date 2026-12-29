import '@ink/tokens/tokens.css'
import '@ink/react/base.css'
import './shell.css'
import { createRoot } from 'react-dom/client'
import { Banner } from '@ink/react'
import { App } from './App'
import { LOCAL, TOKEN } from './api'

/** Shown when this browser holds no key: how to open the app, and nothing of its data. */
function NoKey() {
  return (
    <div style={{ padding: 'var(--ink-space-4)' }}>
      <Banner tone="warn">
        {LOCAL ? 'To open Orchestra in this browser, run /orchestra:info open in Claude Code. After that, this address works here.'
          : <>Sign in again: <a href="signin">type the code shown on your Mac</a>.</>}
      </Banner>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(TOKEN ? <App /> : <NoKey />)
