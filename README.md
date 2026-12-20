# sargeliai.org

Prototype of the new website for Sargelių bendruomenės centras: a static
[Astro](https://astro.build) site with [Sveltia CMS](https://sveltiacms.app) for
editing. It replaces the old PmWiki site. Contains the 10 newest posts and the
main pages, imported from the live site.

## Run locally

Requires Node 24, pnpm 10 and (for the importer) uv.

```bash
pnpm install
pnpm dev            # http://localhost:4321, bound to 0.0.0.0
pnpm astro dev stop # Astro 7 runs the dev server in the background
pnpm build          # astro check + static build into dist/
```

`pnpm dev` sets `NODE_ENV=development` itself, because with `NODE_ENV=production`
in the environment Astro refuses to serve images in dev mode.

## Editing with the CMS

Open <http://localhost:4321/admin/index.html> in Chrome, Edge or Brave (the local
mode needs the File System Access API, and the page must be on `localhost`), click
**Work with Local Repository** and select this folder. Saving writes Markdown
files and photos straight into `src/content/`, and the dev server reloads.

Uploaded photos are resized to at most 2048 px and converted to WebP in the
browser, which also removes EXIF data such as GPS positions.

## Structure

| What | Where |
|---|---|
| News posts (one folder per post, photos next to it) | `src/content/naujienos/<date>-<slug>/` |
| Pages (one folder per page) | `src/content/puslapiai/<slug>/` |
| Contact details, 1.2 % block, memberships | `src/data/settings.json` |
| Menu sections, news topics | `src/lib/taxonomy.ts` (keep in sync with `public/admin/config.yml`) |
| Content schema | `src/content.config.ts` |
| CMS configuration | `public/admin/config.yml` |

The menu has three sections, each with its pages: **Veikla** (both centres,
services, projects), **Kraštas** (nature, sights, guest house) and **Apie mus**
(about, documents and reports, newspaper, publications). **Kontaktai** and
**Paremkite** are top-level pages. A page's `section` field decides where it appears.

## Importing from the old site

```bash
scripts/import_pmwiki.py --news 10
```

Fetches into `.cache/pmwiki/` (re-runs are offline), converts the pages to
Markdown and the photos to WebP without metadata. It overwrites only the entries
it imports. Stop the dev server first: replacing whole folders while it runs
confuses its file watcher.

## Supply chain

- `pnpm-workspace.yaml` refuses package versions younger than three days and
  only lets `esbuild` and `sharp` run install scripts.
- The CMS is served from `node_modules` (copied by `scripts/copy-cms.mjs`), not
  from a CDN, so its version is pinned by the lockfile.

## Checks

```bash
prek install         # once
prek run --all-files
```
