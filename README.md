# sargeliai.org

The new website of Sargelių bendruomenės centras: a static [Astro](https://astro.build)
site, edited with [Sveltia CMS](https://sveltiacms.app). All posts, pages, photos and
files were imported from the old PmWiki site.

## Run locally

Requires Node 24, pnpm 12 and (for the importer) uv.

```bash
pnpm install
pnpm dev     # http://localhost:4321
pnpm build   # type check + static build into dist/
prek install # once: checks before each commit
```

## Editing

- **Online:** <https://naujas.sargeliai.org/admin/index.html>. Sign in with
  **Sign In Using Access Token**: a fine-grained GitHub token for this repository
  with read and write access to *Contents*. Each save is live a few minutes later.
- **Locally:** <http://localhost:4321/admin/index.html> in Chrome, Edge or Brave,
  then **Work with Local Repository** and select this folder.

Uploaded photos are resized to 1600 px and stripped of metadata such as GPS positions.

## Where things are

| What | Where |
|---|---|
| News posts, with their photos and files | `src/content/naujienos/` |
| Pages (a `parent` makes a subpage) | `src/content/puslapiai/` |
| Contact details, support block | `src/data/settings.json` |
| Menu sections, news topics | `src/lib/taxonomy.ts` (in sync with `public/admin/config.yml`) |
| Old address → new URL | `src/data/pmwiki-urls.json` |

## Publishing

Every push to `main`, including CMS saves, is built and published on GitHub Pages by
`.github/workflows/pages.yml`, as a test copy that search engines skip. Setup, once:
Pages source **GitHub Actions** with the custom domain `naujas.sargeliai.org`, and a
DNS record `naujas` CNAME `sargeliai-org.github.io.`

## Old addresses

Old page addresses forward to the new pages, and old files keep their exact address
(in `public/uploads/`). Old photo addresses need a redirect rule on the web server,
which GitHub Pages can't do.

## Importing from the old site

```bash
scripts/import_pmwiki.py
```

Stop the dev server first. The first run downloads the old site into `.cache/pmwiki/`;
later runs work from that copy, so delete it to fetch the current state.
