// Copies the pinned Sveltia CMS build from node_modules into public/admin/vendor,
// so the admin UI is self-hosted (no CDN, version fixed by the lockfile).
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const pkg = fileURLToPath(new URL('../node_modules/@sveltia/cms/package.json', import.meta.url));
const from = fileURLToPath(new URL('../node_modules/@sveltia/cms/dist/', import.meta.url));
const to = fileURLToPath(new URL('../public/admin/vendor/', import.meta.url));
const stamp = `${to}VERSION`;

// Copy only when the installed version changed: replacing the files while `astro dev`
// runs (e.g. during a `pnpm build`) leaves the dev server answering 404 for them.
const version = JSON.parse(readFileSync(pkg, 'utf8')).version;
if (!existsSync(stamp) || readFileSync(stamp, 'utf8') !== version) {
  rmSync(to, { recursive: true, force: true });
  cpSync(from, to, { recursive: true, filter: (src) => !src.endsWith('.map') });
  writeFileSync(stamp, version);
}
