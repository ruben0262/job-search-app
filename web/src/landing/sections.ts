/** The landing page's sections that are pages of their own too, by the section's id (owner, 2026-12-23: "so we
 * have /what /how /contact and so on"): each address draws the landing page with that section alone, for a link
 * to it and for a search engine to list it, in each language at the landing page's address in it (`/hu/how`).
 * Their heads, and the list a search engine is given, are the server's (`libs/pages.py` `SECTIONS`). */
export const SECTION_PAGES = {
  what: "/what", how: "/how", why: "/why", live: "/demo", price: "/plans", ask: "/contact",
} as const;

export type SectionPage = keyof typeof SECTION_PAGES;

/** The section an address without its language (`i18n` `bare`) shows alone, or none: the landing page whole. */
export const sectionAt = (path: string): SectionPage | undefined =>
  (Object.keys(SECTION_PAGES) as SectionPage[]).find((id) => SECTION_PAGES[id] === path);
