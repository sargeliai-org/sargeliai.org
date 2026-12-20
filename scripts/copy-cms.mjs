// Copies the pinned Sveltia CMS build from node_modules into public/admin/vendor,
// so the admin UI is self-hosted (no CDN, version fixed by the lockfile).
import { cpSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const from = fileURLToPath(new URL('../node_modules/@sveltia/cms/dist/', import.meta.url));
const to = fileURLToPath(new URL('../public/admin/vendor/', import.meta.url));

rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true, filter: (src) => !src.endsWith('.map') });
