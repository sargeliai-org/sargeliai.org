// @ts-check
import { defineConfig } from 'astro/config';

export default defineConfig({
  site: 'https://sargeliai.org',
  trailingSlash: 'always',
  server: { host: '0.0.0.0', port: 4321 },
  // Keeps the preview uncluttered while testing the design.
  devToolbar: { enabled: false },
  vite: {
    // pnpm keeps its store inside the project when it lives on another filesystem.
    server: { watch: { ignored: ['**/.pnpm-store/**'] } },
  },
  build: {
    // External stylesheets only, so production can run a strict CSP
    // (style-src 'self') without 'unsafe-inline'.
    inlineStylesheets: 'never',
  },
});
