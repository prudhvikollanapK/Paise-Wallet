import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { apiOrigin } from './local-api.js';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '^/api/': {
        target: apiOrigin,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
});
