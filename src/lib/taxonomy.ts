// Plain constants shared by the content schema, the CMS config and the pages.
// Keep the ids in sync with public/admin/config.yml.

export const sections = [
  {
    id: 'veikla',
    title: 'Veikla',
    description: 'Vaikų dienos centras, socialinė reabilitacija, paslaugos ir projektai.',
  },
  {
    id: 'krastas',
    title: 'Kraštas',
    description: 'Pelkės, miškapievės, retos rūšys ir lankytinos vietos aplink Sargelius.',
  },
  {
    id: 'apie-mus',
    title: 'Apie mus',
    description: 'Bendruomenė, dokumentai, ataskaitos ir leidiniai.',
  },
] as const;

export type SectionId = (typeof sections)[number]['id'];
export const sectionIds = sections.map((s) => s.id) as [SectionId, ...SectionId[]];

export const categories = {
  'vaiku-dienos-centras': 'Vaikų dienos centras',
  'neigaliuju-centras': 'Neįgaliųjų centras',
  projektai: 'Projektai',
  bendruomene: 'Bendruomenė',
} as const;

export type CategoryId = keyof typeof categories;
export const categoryIds = Object.keys(categories) as [CategoryId, ...CategoryId[]];
