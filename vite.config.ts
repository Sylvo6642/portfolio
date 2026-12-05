import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';

// In dev, Vite's SPA fallback answers /projects/<Name>/ with the main app (a 404 page).
// On Vercel the folder URL serves the prebuilt demo, so mirror that here.
function projectFolderIndex(): Plugin {
  return {
    name: 'project-folder-index',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const match = req.url?.match(/^\/projects\/([^/?#]+)\/(\?[^#]*)?$/);
        if (match && existsSync(join(server.config.publicDir, 'projects', match[1], 'index.html'))) {
          req.url = `/projects/${match[1]}/index.html${match[2] ?? ''}`;
        }
        next();
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), projectFolderIndex()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:3001',
    },
    // Project demos are prebuilt in public/projects. API routes run separately.
  },
});
