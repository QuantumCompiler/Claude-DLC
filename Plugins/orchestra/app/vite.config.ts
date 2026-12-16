import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Builds to plain files with no inline script, so the page server can send `script-src 'self'`.
// Ink is the copy in vendor/ink (made by Ink/scripts/sync.mjs), reached only through the @ink aliases.
const app = fileURLToPath(new URL('.', import.meta.url))

export default defineConfig({
  plugins: [react()],
  base: './',
  resolve: {
    alias: [
      { find: /^@ink\/react$/, replacement: `${app}vendor/ink/react/index.ts` },
      { find: /^@ink\/tokens$/, replacement: `${app}vendor/ink/tokens/tokens.ts` },
      { find: /^@ink\//, replacement: `${app}vendor/ink/` },
    ],
  },
  build: { outDir: 'dist', emptyOutDir: true, assetsInlineLimit: 0, modulePreload: { polyfill: false } },
})
