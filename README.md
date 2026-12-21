# sargeliai.org

Prototype of the new website for Sargelių bendruomenės centras: a static
[Astro](https://astro.build) site with [Sveltia CMS](https://sveltiacms.app) for
editing. It replaces the old PmWiki site, whose news posts and pages, with their
photos and files, were all imported from the live site.

## Run locally

Requires Node 24, pnpm 12 and (for the importer) uv.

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

Online, at <https://naujas.sargeliai.org/admin/index.html>, the CMS saves to the
GitHub repository `sargeliai-org/sargeliai.org`, and each save is published within a
few minutes (see Publishing). Editors need a GitHub account with write access to the
repository and sign in with **Sign In Using Access Token**: a fine-grained personal
access token for this repository with read and write access to *Contents*.

Uploaded photos are resized to at most 1600 px and converted to WebP in the
browser, which also removes EXIF data such as GPS positions.

## Structure

| What | Where |
|---|---|
| News posts (one folder per post, photos and files next to it) | `src/content/naujienos/<date>-<slug>/` |
| Pages (one folder per page) | `src/content/puslapiai/<slug>/` |
| Old address (wiki page, upload) → new URL | `src/data/pmwiki-urls.json` |
| Contact details, 1.2 % block, memberships | `src/data/settings.json` |
| Menu sections, news topics | `src/lib/taxonomy.ts` (keep in sync with `public/admin/config.yml`) |
| Content schema | `src/content.config.ts` |
| CMS configuration | `public/admin/config.yml` |

The menu has three sections, each with its pages: **Veikla** (both centres,
services, projects), **Kraštas** (nature, sights, guest house) and **Apie mus**
(about, documents and reports, newspaper, publications). **Kontaktai** and
**Paremkite** are top-level pages. A page's `section` field decides where it appears.
A page with a `parent` (e.g. the bird page under Gamta) is a subpage: it is listed
on its parent page instead of in the menu, at `/krastas/gamta/pauksciai/`.

Files added to a post or page in the CMS, like `[Ataskaita](./ataskaita.pdf)`, are
stored next to its `index.md` and served at its URL; the file types are listed in
`src/lib/attachments.ts`. Files imported from the old site are in `public/uploads/`.

## Publishing

`.github/workflows/pages.yml` builds the site on every push to `main` (including CMS
saves) and publishes it on GitHub Pages at <https://naujas.sargeliai.org>, a test
copy that search engines are asked not to index (`NOINDEX`). It needs, once:

- Repository settings → Pages → Source: **GitHub Actions**, custom domain
  `naujas.sargeliai.org`, then **Enforce HTTPS** once the certificate is issued.
- At the DNS provider (Interneto vizija): `naujas` CNAME `sargeliai-org.github.io.`

The repository and the resized photos are cached between builds, so a CMS save
downloads only its own changes and resizes only new photos. After a week without
builds the caches are gone and the next build takes a few minutes.

## Old addresses

Links to the old site keep working; the importer writes every old address and its
new URL to `src/data/pmwiki-urls.json`:

- Pages (`/Dokumentai/Dokumentai`, `/Naujienos/2026-06-10`, `/Gamta`) forward to their
  new URL (Astro `redirects` in `astro.config.mjs`, a small HTML page on any host).
- Files (`/uploads/Dokumentai/….pdf`) keep their old address: the importer stores
  them in `public/uploads/`, under their old names.
- Photos (`/uploads/Naujienos/….jpg`) map to the post or page that shows them. A
  static site cannot redirect those itself: this needs a rule on the web server,
  to be set up with the hosting.

## Importing from the old site

```bash
scripts/import_pmwiki.py
```

Finds every page of the old wiki (change log, sitemap, news archives and the links
between pages), converts them to Markdown, the photos to WebP without metadata and
copies the linked files. The first run downloads a few GB into `.cache/pmwiki/`;
re-runs are offline (delete the cache to fetch the current state of the old site).
It overwrites only the entries it imports and prints what it skipped and what to
check. Which wiki page becomes which page or subpage is set in `PAGES` and
`SUBPAGES` in the script. Stop the dev server first: replacing whole folders while
it runs confuses its file watcher.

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
