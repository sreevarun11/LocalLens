import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

const headers = { 'Cross-Origin-Opener-Policy': 'same-origin-allow-popups' };

export default defineConfig(({ mode }) => {
  // Only expose the public web client ID from the shared root configuration.
  const key = 'VITE_GOOGLE_CLIENT_ID';
  const clientId = loadEnv(mode, __dirname, key)[key] ?? loadEnv(mode, `${__dirname}/..`, key)[key] ?? '';
  return {
    define: { 'import.meta.env.VITE_GOOGLE_CLIENT_ID': JSON.stringify(clientId.trim()) },
    preview: { headers },
    plugins: [react()],
    worker: {
      format: 'es'
    },
    server: {
      headers,
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true
        }
      }
    }
  };
});
