import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';
import { categoryIds, sectionIds } from './lib/taxonomy';

// One folder per entry (`<slug>/index.md` plus its photos), which is what the
// CMS writes with `path: '{{slug}}/index'`. The folder name is the entry id.
const bundles = (base: string) =>
  glob({ pattern: '*/index.md', base, generateId: ({ entry }) => entry.split('/')[0] });

const naujienos = defineCollection({
  loader: bundles('./src/content/naujienos'),
  schema: ({ image }) =>
    z.object({
      title: z.string(),
      date: z.coerce.date(),
      category: z.enum(categoryIds),
      summary: z.string().optional(),
      cover: image().optional(),
      gallery: z.array(image()).default([]),
      draft: z.boolean().default(false),
    }),
});

const puslapiai = defineCollection({
  loader: bundles('./src/content/puslapiai'),
  schema: ({ image }) =>
    z.object({
      title: z.string(),
      // no section = linked from the top level (Kontaktai, Paremkite)
      section: z.enum(sectionIds).optional(),
      // id of the page this one belongs to (same section): listed there, not in the menu
      parent: z.string().optional(),
      order: z.number().default(100),
      summary: z.string().optional(),
      cover: image().optional(),
      gallery: z.array(z.object({ image: image(), caption: z.string().optional() })).default([]),
    }),
});

export const collections = { naujienos, puslapiai };
