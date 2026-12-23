/** The language the site is read in (owner, 2026-12-05: Hungarian first, then German, the clients'
 * quotes and the offer with the rest; what we write to people ourselves stays English, but the emails that sign
 * them up). Every word a person reads is in the dictionaries beside this file, `en.tsx` and one file a language,
 * each checked against English when the site is built: a phrase missing in one fails the build, and nothing falls
 * back to English unseen. Written once and read by a person, never translated as the page loads.
 *
 * Which language: the one the address names (`/hu`, the landing page in Hungarian, at an address of its own so a
 * search engine lists it), else the one chosen before on this browser, else English. Chosen again, the page is
 * loaded again in it: the words are read once, before any page's code runs (the `await` below), so a list built
 * as a file loads is in the right language too. */
import { sectionAt } from "../landing/sections";
import { en, type Messages } from "./en";

export const LANGUAGES = ["en", "hu"] as const;
export type Language = (typeof LANGUAGES)[number];

/** Each language in its own words, as the picker names it. */
export const NAMES: Record<Language, string> = { en: "English", hu: "Magyar" };

/** Where a language is offered to somebody who has not chosen one, besides a browser that asks for it: the
 * country they are in, as Cloudflare says it (`data-country`, `services/api/page_routes.py`). */
const COUNTRIES: Record<Language, string[]> = { en: [], hu: ["HU"] };

/** The offer of a language, in that language, for somebody who cannot read this one: shown before its words are
 * loaded, so it is here and not in its dictionary. */
export const OFFERS: Record<Exclude<Language, "en">, { line: string; yes: string }> = {
  hu: { line: "Ezt az oldalt magyarul is olvashatod.", yes: "Magyarul" },
};

const KEY = "language";
const isLanguage = (value: unknown): value is Language => LANGUAGES.includes(value as Language);

function stored(): Language | null {
  try {
    const value = localStorage.getItem(KEY);
    return isLanguage(value) ? value : null;
  } catch {
    return null; // storage switched off: the address still says
  }
}

function remember(language: Language): void {
  try {
    localStorage.setItem(KEY, language);
  } catch {
    // As above.
  }
}

/** The language a landing page's address names, `/hu` or a section's `/hu/how`; English is `/` and names none. */
export function named(path: string): Language | null {
  const first = path.split("/")[1];
  return first !== "en" && isLanguage(first) ? first : null;
}

/** A landing address without the language it names: `/hu/how` is `/how`, and `/hu` is `/`. */
export function bare(path: string): string {
  const language = named(path);
  return language ? path.slice(language.length + 1) || "/" : path;
}

/** A landing address in a language: `/how` in Hungarian is `/hu/how`, and `/` is `/hu`. */
export const inLanguage = (language: Language, path: string) =>
  language === "en" ? path : `/${language}${path === "/" ? "" : path}`;

// Arriving at `/hu` is choosing Hungarian: the pages after it, signing up, are in it too.
const addressed = named(window.location.pathname);
if (addressed) remember(addressed);
const wanted = addressed ?? stored() ?? "en";

async function load(language: Language): Promise<[Language, Messages]> {
  if (language === "en") return ["en", en];
  try {
    return [language, (await import("./hu")).hu];
  } catch (error) {
    // A file that did not arrive: the site in English rather than no site.
    console.warn(`language: the ${language} words did not load; English instead`, error);
    return ["en", en];
  }
}

const [loaded, words] = await load(wanted);
export const lang: Language = loaded;
export const t: Messages = words;
/** For numbers, money and dates: the reader's own way in English, as before; the language's way in another. */
export const locale: string | undefined = lang === "en" ? undefined : lang;
document.documentElement.lang = lang;

/** Read the site in another language, from here on: the landing page or its section at its address in it (an
 * address naming a language that is neither, the landing page), any other page again, faded
 * into from this one where the browser can (`styles.css`), not blank between them. Loaded again as a visit to the
 * same address: a reload is never faded. */
let switching = false;
export function choose(language: Language): void {
  remember(language);
  switching = true;
  const path = window.location.pathname;
  const rest = bare(path);
  const to = rest === "/" || sectionAt(rest) ? inLanguage(language, rest) : named(path) ? inLanguage(language, "/")
    : path;
  window.location.assign(to + window.location.search);
}

// Any other page loaded after this one is shown as it always was.
addEventListener("pageswap", (event) => {
  if (!switching) event.viewTransition?.skipTransition();
});

/** The language to offer somebody who has never chosen one, if it is not the one they are reading: their
 * browser's, or their country's. */
export function suggested(): Exclude<Language, "en"> | null {
  if (stored()) return null;
  const country = document.documentElement.dataset.country ?? "";
  const spoken = navigator.languages.map((tag) => tag.slice(0, 2).toLowerCase());
  const offer = LANGUAGES.find((language): language is Exclude<Language, "en"> =>
    language !== "en" && (spoken.includes(language) || COUNTRIES[language].includes(country)));
  return offer && offer !== lang ? offer : null;
}

/** Not this language, thank you: never offered again here. */
export const keep = () => remember(lang);

/** The server's messages with a number or a name in them, each as a pattern: "{}" is any part of it. */
const PATTERNS = Object.entries(t.said).filter(([english]) => english.includes("{}")).map(([english, ours]) =>
  [new RegExp(`^${english.split("{}").map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("(.+?)")}$`),
   ours] as const);

/** What the server said, in this language where the dictionary has it: the server writes English. A message with
 * a number or a name in it is matched by its pattern, the number given back where this language puts it. */
export function said(english: string): string {
  const exact = t.said[english];
  if (exact !== undefined) return exact;
  for (const [pattern, ours] of PATTERNS) {
    const found = pattern.exec(english);
    let at = 0;
    if (found) return ours.replace(/\{\}/g, () => found[++at] ?? "");
  }
  return english;
}

/** A count, the reader's way: "1 234" in Hungarian, "1,234" in English. */
export const count = (n: number) => n.toLocaleString(locale);

const NAMES_OF = { country: new Intl.DisplayNames([lang], { type: "region" }),
                   language: new Intl.DisplayNames([lang], { type: "language" }) };

/** A continent, a country or a language by its code, as the language the page is read in names it. In English,
 * as the server named it (`english`) where it did; otherwise a continent in the site's words, and a country or a
 * language in the browser's. */
export function nameOf(kind: "continent" | "country" | "language", code: string, english?: string): string {
  if (lang === "en" && english) return english;
  if (kind === "continent") return t.finder.continents[code] ?? english ?? code;
  try {
    // A language is written small inside a Hungarian sentence ("angol"), and starts with a capital in a list.
    const name = NAMES_OF[kind].of(code);
    return name ? name.charAt(0).toLocaleUpperCase(lang) + name.slice(1) : english ?? code;
  } catch {
    // A code the browser does not know.
    return english ?? code;
  }
}
