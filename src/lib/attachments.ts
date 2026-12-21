// Files added to a post or page in the CMS (PDFs, audio, ...) are stored next to its
// Markdown and served at the URL of the post or page: `[Ataskaita](./ataskaita.pdf)` on
// /apie-mus/dokumentai/ is /apie-mus/dokumentai/ataskaita.pdf. Photos shown in the text
// or the gallery go through astro:assets instead. Files imported from the old site keep
// their old address in public/uploads/.
//
// Astro exempts an endpoint from `trailingSlash: 'always'` only if its file name has an
// extension, so each file type has its own endpoint: src/pages/[...file].<type>.ts.
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import type { APIRoute } from 'astro';
import { getPages, getPosts, pageUrl, postUrl } from './site';

const TYPES: Record<string, string> = { pdf: 'application/pdf', ogg: 'audio/ogg', mp4: 'video/mp4', webp: 'image/webp' };
// a link to a file in the same folder, ](./file.pdf) or ](file.pdf), and the same as a photo
const LINK = /\]\((?:\.\/)?([^\s()/:?#]+)\.(\w+)\)/g;
const IMAGE = /!\[[^\]]*\]\((?:\.\/)?([^\s()/:?#]+\.\w+)\)/g;

/** getStaticPaths() for the files of one type. */
export async function attachmentPaths(type: string) {
  const entries = [
    ...(await getPosts()).map((entry) => ({ entry, url: postUrl(entry) })),
    ...(await getPages()).map((entry) => ({ entry, url: pageUrl(entry) })),
  ];
  return entries.flatMap(({ entry, url }) => {
    const body = entry.body ?? '';
    const photos = new Set([...body.matchAll(IMAGE)].map((m) => m[1]));
    const files = new Set<string>();
    for (const [, name, ext] of body.matchAll(LINK)) {
      if (photos.has(`${name}.${ext}`)) continue;
      if (!Object.hasOwn(TYPES, ext)) {
        throw new Error(`${entry.filePath} links a .${ext} file: add the type to TYPES and src/pages/[...file].${ext}.ts`);
      }
      if (ext === type) files.add(name);
    }
    return [...files].map((name) => ({
      params: { file: `${url.slice(1)}${name}` },
      props: { source: path.join(path.dirname(entry.filePath!), `${name}.${type}`), type: TYPES[type] },
    }));
  });
}

export const serveAttachment: APIRoute = async ({ props }) =>
  new Response(await readFile(props.source), { headers: { 'Content-Type': props.type } });
