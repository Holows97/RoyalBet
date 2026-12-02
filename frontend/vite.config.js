import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // 🔥 RENDIMIENTO (P2-13): división de chunks junto con React.lazy en App.jsx.
    // Cada página pesada (Wallet, AdminPanel, Tienda, torneos...) se descarga
    // solo cuando se visita; el bundle inicial baja de ~674 kB.
    rolldownOptions: {
      output: {
        codeSplitting: true,
      },
    },
  },
})
