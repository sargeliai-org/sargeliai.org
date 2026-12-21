import { getCollection, type CollectionEntry } from 'astro:content';
import { sections, type SectionId } from './taxonomy';

export type Post = CollectionEntry<'naujienos'>;
export type Page = CollectionEntry<'puslapiai'>;

export const postUrl = (post: Post) => `/naujienos/${post.id}/`;
/** The news archive has one page per year: /naujienos/2025/. */
export const yearUrl = (year: number) => `/naujienos/${year}/`;
/** Years that have posts, newest first. */
export const postYears = (posts: Post[]) => [...new Set(posts.map((p) => p.data.date.getFullYear()))].sort((a, b) => b - a);
/** /section/page/, /section/parent/page/ or /page/ for the top-level ones. */
export const pageUrl = (page: Page) =>
  `/${[page.data.section, page.data.parent, page.id].filter(Boolean).join('/')}/`;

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

/** Sections with their pages, in menu order. Subpages are listed on their parent page instead. */
export async function getNavigation() {
  const pages = (await getPages()).filter((p) => !p.data.parent);
  return {
    sections: sections.map((s) => ({ ...s, pages: pages.filter((p) => p.data.section === s.id) })),
    topLevel: pages.filter((p) => !p.data.section),
  };
}
