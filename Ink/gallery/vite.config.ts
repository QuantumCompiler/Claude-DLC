import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The gallery, and later every plugin's app page, builds to plain files with no inline script, so a page server
// can send `script-src 'self'`.
export default defineConfig({
  plugins: [react()],
  base: './',
  server: { port: 5199, strictPort: true },
  build: { outDir: 'dist', emptyOutDir: true, assetsInlineLimit: 0 },
})
