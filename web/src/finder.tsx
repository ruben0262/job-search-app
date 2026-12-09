/** The search and the filters every list of jobs has: Jobs, Bookmarks and Applied (owner, 2026-11-24: "we
 * should be able to search in all of them"), and the same filters on every alert and on the map (owner,
 * 2026-12-08: "keeping the same simple design we have for filters on the jobs page"). A search box, one button
 * to the filters over the page, and each filter that is on said under them as a chip that takes it off. In the
 * filters, the match score and where are in sight and the rest folded under "More filters". What a list offers,
 * and how many of its jobs have each, the server counts (`Offers`); what a filter keeps, the server alone
 * decides (`libs.matching.narrowing`), here as everywhere. */
import { useId, useState } from "react";
import type { CSSProperties, ReactNode } from "react";

import type { Schema } from "./api";
import { nameOf, t } from "./i18n";
import { Sheet, Words } from "./ui";

export type Offers = Schema<"Offers">;
type Place = Schema<"FeedPlace">;

/** What every list is narrowed by, named as the server takes it: the search, remote only, and as many
 * continents, countries, towns ("DE/Berlin"), job sites, employers and kinds of job as are picked. The Jobs page
 * saves them with its other filters (`JobFilters`), and an alert keeps them (`AlertIn`). */
export type Narrow = Pick<Schema<"JobFilters">,
  "q" | "remote" | "continent" | "country" | "city" | "source" | "company" | "employment">;
/** Full-time, part-time, a contract. */
type Kind = Narrow["employment"][number];
const KINDS: Kind[] = ["full_time", "part_time", "contract"];
/** Where a job is: the places picked, and remote only. */
type Where = Pick<Narrow, "remote" | "continent" | "country" | "city">;

/** Nothing narrowed: what "Clear all" goes back to. */
export const WIDE: Omit<Narrow, "q"> = {
  remote: false, continent: [], country: [], city: [], source: [], company: [], employment: [] };

const LISTS = ["continent", "country", "city", "source", "company", "employment"] as const;

/** The question for these filters: each one that is on, by its name. */
export function narrowed(narrow: Narrow, params = new URLSearchParams()): URLSearchParams {
  if (narrow.q.trim()) params.set("q", narrow.q.trim());
  if (narrow.remote) params.set("remote", "true");
  for (const key of LISTS) for (const each of narrow[key]) params.append(key, each);
  return params;
}

type Level = "continent" | "country" | "city";

/** What a place is called in the language the page is read in (`nameOf`), as the list offers it (`english`) or,
 * for one its jobs are no longer in, from its value alone: a town as it is called where it is, after its country
 * ("DE/Berlin"). */
function named(level: Level, value: string, english?: string): string {
  if (level === "city") return english ?? value.split("/").slice(1).join("/");
  return nameOf(level, value, english);
}

/** The label a list offers for a place picked, if it still offers it. */
const offered = (places: Place[], value: string) => places.find((each) => each.value === value)?.label;

/** Each filter of these that is on, as the chip under the search says it, with the change that takes it off. */
export function narrowing(narrow: Omit<Narrow, "q">, offers: Offers): [string, Partial<Narrow>][] {
  const without = (key: (typeof LISTS)[number], value: string) => ({ [key]: narrow[key].filter((each) => each !== value) });
  return [
    ...narrow.continent.map((each): [string, Partial<Narrow>] => [named("continent", each, offered(offers.continents, each)), without("continent", each)]),
    ...narrow.country.map((each): [string, Partial<Narrow>] => [named("country", each, offered(offers.countries, each)), without("country", each)]),
    ...narrow.city.map((each): [string, Partial<Narrow>] => [named("city", each, offered(offers.cities, each)), without("city", each)]),
    ...(narrow.remote ? [[t.finder.remoteOnly, { remote: false }] as [string, Partial<Narrow>]] : []),
    ...narrow.source.map((each): [string, Partial<Narrow>] => [
      offers.sources.find((board) => board.name === each)?.label ?? each, without("source", each)]),
    ...narrow.company.map((each): [string, Partial<Narrow>] => [each, without("company", each)]),
    ...narrow.employment.map((each): [string, Partial<Narrow>] => [t.finder.kinds[each], without("employment", each)]),
  ];
}

/** How many of these filters are folded under "More filters": the job sites, employers and kinds picked. */
export const folded = (narrow: Pick<Narrow, "source" | "company" | "employment">) =>
  narrow.source.length + narrow.company.length + narrow.employment.length;

/** One in, or out if it was in. */
export const toggled = (list: string[], value: string) =>
  list.includes(value) ? list.filter((each) => each !== value) : [...list, value];

/** The sliders on the button that opens the filters. */
export const SLIDERS = <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5" /></svg>;

/** The search, and the button to every other filter, saying how many are on; anything else a page keeps at hand
 * between them (Jobs' "Posted"). */
export function Finder({ query, onQuery, label, on, onOpen, children }: {
  query: string;
  onQuery: (query: string) => void;
  /** What the search box says it searches: "Search your jobs". */
  label: string;
  /** How many filters are on. */
  on: number;
  onOpen: () => void;
  children?: ReactNode;
}) {
  return (
    <div className={children ? "finder" : "finder plain"}>
      <input type="search" placeholder={label} aria-label={label} value={query}
             onChange={(event) => onQuery(event.target.value)} />
      {children}
      <button type="button" className="secondary finder-open" aria-haspopup="dialog"
              aria-label={on ? t.finder.filtersOn(on) : undefined} onClick={onOpen}>
        {SLIDERS}{t.finder.filters}{on ? <span className="finder-count">{on}</span> : null}
      </button>
    </div>
  );
}

/** Each filter that is on, a chip that takes it off, and "Clear all" after them. */
export function FiltersOn<T>({ on, set, clear }: {
  on: [string, Partial<T>][];
  set: (change: Partial<T>) => void;
  clear: () => void;
}) {
  if (!on.length) return null;
  return (
    <div className="filters-on" role="group" aria-label={t.finder.on}>
      {on.map(([label, off], i) => (
        <button key={`${i}:${label}`} type="button" className="chip on" aria-label={t.finder.takeOff(label)}
                onClick={() => set(off)}>
          {label}<span className="chip-x" aria-hidden="true">×</span>
        </button>
      ))}
      <button type="button" className="chip clear" onClick={clear}>{t.finder.clearAll}</button>
    </div>
  );
}

/** The filters, over the page (owner, 2026-11-16: "lots to see and navigate"): each kind under a heading that
 * says what it is, the list behind following every change as it is made, and one button back to it that says
 * how many jobs it holds now. */
export function FilterSheet({ on, clear, showing, onClose, children }: {
  /** Any filter is on: "Clear all" is offered. */
  on: boolean;
  clear: () => void;
  /** What the button back to the list says: "Show 332 jobs". */
  showing: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Sheet title={t.finder.filters} onClose={onClose} foot={(
      <>
        {on ? <button type="button" className="secondary" onClick={clear}>{t.finder.clearAll}</button> : null}
        <button type="button" onClick={onClose}>{showing}</button>
      </>
    )}>
      <div className="filter-sheet">{children}</div>
    </Sheet>
  );
}

/** How many of each kind show before "Show all": the ones with the most jobs. */
const SHOWN = 10;

/** One row of places to tap, the most jobs first, each with how many: the first few and every one picked, and the
 * rest a tap away; a box to find one by its name where there are many (towns). */
function Places({ level, places: listed, picked, onPick, findable = false }: {
  level: Level;
  places: Place[];
  picked: string[];
  onPick: (value: string) => void;
  findable?: boolean;
}) {
  const { label, find: findOne, none, fewer, all: every } = t.finder.levels[level];
  const places = listed.map((each) => ({ ...each, label: named(level, each.value, each.label) }));
  const [all, setAll] = useState(false);
  const [find, setFind] = useState("");
  const sought = find.trim().toLocaleLowerCase();
  const found = sought ? places.filter((each) => each.label.toLocaleLowerCase().includes(sought)) : places;
  const shown = all || sought ? found : found.filter((each, index) => index < SHOWN || picked.includes(each.value));
  // A town picked whose jobs are gone from the list is still shown, so it can be taken off here too.
  const gone = picked.filter((value) => !places.some((each) => each.value === value))
    .map((value): Place => ({ value, label: named(level, value), jobs: 0 }));
  return (
    <div className="place-level">
      <p className="place-label">{label}</p>
      {findable && places.length > SHOWN ? (
        <input type="search" className="place-find" placeholder={findOne} aria-label={findOne} value={find} onChange={(event) => setFind(event.target.value)} />
      ) : null}
      <div className="chips" role="group" aria-label={label}>
        {[...gone, ...shown].map((each) => {
          const pressed = picked.includes(each.value);
          return (
            <button key={each.value} type="button" className={pressed ? "chip on" : "chip"} aria-pressed={pressed}
                    onClick={() => onPick(each.value)}>
              {each.label} <span className="count">{each.jobs}</span>
            </button>
          );
        })}
        {sought && !found.length ? <span className="small muted">{none}</span> : null}
      </div>
      {!sought && found.length > SHOWN ? (
        <button type="button" className="secondary small place-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? fewer : every(found.length)}
        </button>
      ) : null}
    </div>
  );
}

/** Where (owner, 2026-11-24: "narrow down continent, then country and then city as well, AND we should be able to
 * choose multiple of each, with remote jobs still being an option"): the continents their jobs are on, then the
 * countries, on the continents picked, then the towns, in the countries picked; and remote only. A place picked
 * inside another narrows it to that place (`libs.matching.places`). */
export function WhereSection({ narrow, set, offers, hint = t.finder.whereHint }: {
  narrow: Where;
  set: (change: Partial<Where>) => void;
  offers: Offers;
  /** What the places are picked with, under the heading: the map's are picked on the map. */
  hint?: string;
}) {
  const { continent: continents, country: countries, city: cities, remote } = narrow;
  // Each kind offered inside what is picked above it, and every one picked: a country's towns once it is
  // picked; with no country picked, the towns on the continents picked; with neither, every town.
  const inside = (each: Place, scope: string[]) => !scope.length || scope.includes(each.within ?? "");
  const onContinents = offers.countries.filter((each) => inside(each, continents) || countries.includes(each.value));
  const scope = countries.length ? countries : continents.length ? onContinents.map((each) => each.value) : [];
  const towns = offers.cities.filter((each) => inside(each, scope) || cities.includes(each.value));
  return (
    <section className="filter-group">
      <h3>{t.finder.where}</h3>
      <p className="filter-hint">{hint}</p>
      {offers.continents.length > 1 || continents.length ? (
        <Places level="continent" places={offers.continents} picked={continents}
                onPick={(value) => set({ continent: toggled(continents, value) as Where["continent"] })} />
      ) : null}
      {offers.countries.length > 1 || countries.length ? (
        <Places level="country" places={onContinents} picked={countries}
                onPick={(value) => set({ country: toggled(countries, value) })} />
      ) : null}
      {towns.length || cities.length ? (
        <Places level="city" places={towns} picked={cities} findable
                onPick={(value) => set({ city: toggled(cities, value) })} />
      ) : null}
      <label className="pick">
        <input type="checkbox" role="switch" checked={remote} onChange={() => set({ remote: !remote })} />
        <span>{t.finder.remoteJobsOnly}</span>
      </label>
    </section>
  );
}

/** The job sites the list's jobs came from, as many as somebody taps (owner, 2026-11-24: "name that job sites and
 * we should be able to select at least one, and more as well"). */
export function SitesSection({ narrow, set, offers }: {
  narrow: Pick<Narrow, "source">;
  set: (change: Pick<Narrow, "source">) => void;
  offers: Pick<Offers, "sources">;
}) {
  if (offers.sources.length < 2 && !narrow.source.length) return null;
  return (
    <section className="filter-group">
      <h3>{t.finder.sites}</h3>
      <p className="filter-hint">{t.finder.sitesHint}</p>
      <div className="chips" role="group" aria-label={t.finder.sites}>
        {offers.sources.map((each) => {
          const pressed = narrow.source.includes(each.name);
          return (
            <button key={each.name} type="button" className={pressed ? "chip on" : "chip"} aria-pressed={pressed}
                    onClick={() => set({ source: toggled(narrow.source, each.name) })}>
              {each.label} <span className="count">{each.jobs}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

/** The scores the match filter offers, each "this or more": below 5 is not a fit worth asking for. */
const FIT_STEPS = [5, 6, 7, 8, 9];

/** How well a job fits their CV (owner, 2026-11-16: "a score or above it"): numbers, not words, each in its
 * colour on the cards' line from red to green, the one picked filled. */
export function ScoreSection({ fit, set, hint = t.finder.scoreHint }: {
  fit: number | null;
  set: (fit: number | null) => void;
  hint?: string;
}) {
  return (
    <section className="filter-group">
      <h3>{t.finder.score}</h3>
      <p className="filter-hint">{hint}</p>
      <div className="score-steps" role="group" aria-label={t.finder.score}>
        {[null, ...FIT_STEPS].map((at) => (
          <button key={at ?? "any"} type="button" aria-pressed={fit === at}
                  aria-label={at === null ? t.finder.anyScore : t.finder.scoreAtLeast(at)}
                  className={`chip score-step${at === null ? " any" : ""}${fit === at ? " on" : ""}`}
                  style={at === null ? undefined : { "--fit": at } as CSSProperties}
                  onClick={() => set(at)}>
            {at === null ? t.finder.any : `${at}+`}
          </button>
        ))}
      </div>
    </section>
  );
}

/** The employers they want, typed: any one of them will do, by whole words of its name ("LEGO" is "The LEGO
 * Group" too). */
export function CompaniesSection({ company, set }: {
  company: string[];
  set: (change: Pick<Narrow, "company">) => void;
}) {
  return (
    <section className="filter-group">
      <h3>{t.finder.companies}</h3>
      <Words tone="plain" label={t.finder.companies} hint={t.finder.companiesHint} placeholder={t.finder.typeCompany}
             values={company} onChange={(next) => set({ company: next })} />
    </section>
  );
}

/** The kinds of job they want, any one of those tapped: full-time and part-time the regular jobs, and contracts
 * (fixed-term, temporary, freelance) whatever their hours, as LinkedIn sorts them (`libs.matching.narrowing`). */
export function KindSection({ employment, set }: {
  employment: Kind[];
  set: (change: Pick<Narrow, "employment">) => void;
}) {
  return (
    <section className="filter-group">
      <h3>{t.finder.kind}</h3>
      <p className="filter-hint">{t.finder.kindHint}</p>
      <div className="chips" role="group" aria-label={t.finder.kind}>
        {KINDS.map((each) => {
          const pressed = employment.includes(each);
          return (
            <button key={each} type="button" className={pressed ? "chip on" : "chip"} aria-pressed={pressed}
                    onClick={() => set({ employment: toggled(employment, each) as Kind[] })}>
              {t.finder.kinds[each]}
            </button>
          );
        })}
      </div>
    </section>
  );
}

/** The filters past the first few, folded under one button that says how many of them are on (owner,
 * 2026-12-08: "a drop down for advanced filters ... keep the simple filters where they are today"): open from
 * the start when one of them is, so nothing on is out of sight. */
export function MoreFilters({ on, children }: { on: number; children: ReactNode }) {
  const [open, setOpen] = useState(on > 0);
  const id = useId();
  return (
    <section className="filter-more">
      <button type="button" className="filter-more-open" aria-expanded={open} aria-controls={id}
              onClick={() => setOpen(!open)}>
        <span>{t.finder.more}</span>
        {on ? <span className="finder-count" aria-label={t.finder.moreOn(on)}>{on}</span> : null}
      </button>
      <div id={id} hidden={!open}>{children}</div>
    </section>
  );
}

/** "Show 12 jobs", while the list is not being read again. */
export function showing(busy: boolean, total: number, cut = false): string {
  return busy ? t.jobs.finding : t.finder.showing(total, cut);
}
