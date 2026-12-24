import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // Other devices may use the computer's name, such as http://my-laptop.local
    allowedHosts: ['.local'],
    proxy: {
      '/api': {
        // The end-to-end tests run their own backend on another port.
        target: process.env.BACKEND_URL ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
});
