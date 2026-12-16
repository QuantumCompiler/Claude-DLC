import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

const app = fileURLToPath(new URL('.', import.meta.url))

export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
  },
  resolve: {
    alias: [
      { find: /^@ink\/react$/, replacement: `${app}vendor/ink/react/index.ts` },
      { find: /^@ink\/tokens$/, replacement: `${app}vendor/ink/tokens/tokens.ts` },
      { find: /^@ink\//, replacement: `${app}vendor/ink/` },
    ],
  },
})
