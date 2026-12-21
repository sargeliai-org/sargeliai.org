// @ts-check
import { defineConfig } from 'astro/config';
import oldUrls from './src/data/pmwiki-urls.json' with { type: 'json' };

// Addresses of the old PmWiki site keep working: pages forward to their new URL. Files
// keep their old address (public/uploads/); old photo addresses need a redirect rule
// on the web server.
const redirects = Object.fromEntries(Object.entries(oldUrls).filter(([from]) => !from.startsWith('/uploads/')));

export default defineConfig({
  site: 'https://sargeliai.org',
  trailingSlash: 'always',
  redirects,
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
