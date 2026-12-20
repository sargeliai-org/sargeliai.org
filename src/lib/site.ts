import { getCollection, type CollectionEntry } from 'astro:content';
import { sections, type SectionId } from './taxonomy';

export type Post = CollectionEntry<'naujienos'>;
export type Page = CollectionEntry<'puslapiai'>;

export const postUrl = (post: Post) => `/naujienos/${post.id}/`;
export const pageUrl = (page: Page) =>
  page.data.section ? `/${page.data.section}/${page.id}/` : `/${page.id}/`;

export const section = (id: SectionId) => sections.find((s) => s.id === id)!;

const dateFormat = new Intl.DateTimeFormat('lt-LT', { dateStyle: 'long' });
export const formatDate = (date: Date) => dateFormat.format(date);

export async function getPosts(): Promise<Post[]> {
  const posts = await getCollection('naujienos', ({ data }) => import.meta.env.DEV || !data.draft);
  return posts.sort((a, b) => b.data.date.valueOf() - a.data.date.valueOf());
}

export async function getPages(): Promise<Page[]> {
  const pages = await getCollection('puslapiai');
  return pages.sort((a, b) => a.data.order - b.data.order || a.data.title.localeCompare(b.data.title, 'lt'));
}

/** Sections with their pages, in menu order. */
export async function getNavigation() {
  const pages = await getPages();
  return {
    sections: sections.map((s) => ({ ...s, pages: pages.filter((p) => p.data.section === s.id) })),
    topLevel: pages.filter((p) => !p.data.section),
  };
}
