// 🔥 SOLO PREVIEW (no va al repo entregado): config de vite para el harness.
// Sustituye socket.io-client por el mock con partida scriptada.
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import path from 'path'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      'socket.io-client': path.resolve(__dirname, 'src/__preview__/socket-mock.js'),
    },
  },
})
