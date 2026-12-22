import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Use the same validation and overrides for npm run dev and the dashboard launcher.
const config = JSON.parse(execFileSync('python3', ['-m', 'config', 'frontend'], {
  cwd: fileURLToPath(new URL('../', import.meta.url)),
  encoding: 'utf8',
}))

export default defineConfig({
  devtools: false,
  plugins: [react()],
  define: {
    __DASHBOARD__: JSON.stringify(config.dashboard),
  },
  server: {
    host: config.host,
    port: config.port,
    strictPort: true,
    proxy: {
      '/ws': {
        target: config.api.replace(/^http/, 'ws'),
        ws: true,
      },
      '/api': {
        target: config.api,
        rewrite: path => path.replace(/^\/api/, ''),
      },
    },
  },
})
