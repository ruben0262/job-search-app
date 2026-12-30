/** The map (owner, 2026-12-05: "a world map, where we can select continents and countries too by hovering, and
 * we can see where all the jobs are listed around the world ... a digital intel board where we can constantly see
 * jobs moving and being plotted"; that evening, every job a Jobs page can show, each at its town). The map is the
 * whole page: on a laptop and a tablet the search, the live count, the pipeline and the place's jobs float over it;
 * on a phone the search and the jobs are a drawer dragged up over it, and there is no pipeline (owner, 2026-12-08:
 * "the map takes up the entire screen and we can drag up to see the jobs"). It opens on the world, and a
 * tap goes in a level, to a continent and then a country, the list following (owner, 2026-12-07: "a top down on
 * the jobs ... where we select continents first, and then those jobs appear, and then select countries after");
 * the places a tap goes into pulse round their edges as a level is shown, and are offered by name beside the
 * list too, and in a country its regions and then their towns (owner, 2026-12-10: "do the county step in the
 * list"), drawn with no outline of their own: the map is fitted to their towns (ROADMAP 70). A tap on the sea or the crumbs comes back out. Narrowed by the filters a Jobs page has, behind one
 * button and in its design (owner, 2026-12-08): a match score and remote jobs in sight, and their own words, the
 * employers and the job sites folded; the places are the map's own. By default nothing is: every job coming in.
 * The list follows the person's plan, as their Jobs page does. */
import { useEffect, useMemo, useRef, useState, type Ref, type RefObject } from "react";

import { api, type Schema } from "../api";
import { draggable, useDrawer } from "../drag";
import { CompaniesSection, FilterSheet, Finder, FiltersOn, MoreFilters, ScoreSection, SitesSection, WhereSection,
         folded, narrowing, showing, toggled } from "../finder";
import { count, t } from "../i18n";
import { JobView } from "../jobview";
import { Credit, IntelMap, called, type Inset, type MapHandle } from "../map/IntelMap";
import { useLive, type Ping } from "../map/live";
import { Pipeline, type PipeHandle } from "../map/Pipeline";
import { useWorld, type Box, type Country, type World } from "../map/world";
import { type Mark, bookmark, bookmarked, mark as record } from "../marks";
import { MemberLock } from "../membership";
import { ago, useNow } from "../time";
import { Gone, PICTURES, useButtons } from "./JobsPage";
import "../map/map.css";

// Read ahead with this page (`App.tsx`).
export { readWorld } from "../map/world";

type MapJobs = Schema<"MapJobs">;
type MapJob = Schema<"MapJob">;
type Town = Schema<"MapTown">;
type Towns = Schema<"MapTowns">;
type Region = Schema<"MapRegion">;
/** Where the map is: a continent or a country, apart (Asia and American Samoa are both "AS"), a region of a
 * country, a town in one, or the world. */
type Place = { kind: "continent" | "country"; code: string } | { kind: "region"; code: string; region: Region }
  | { kind: "town"; code: string; town: Town } | null;
/** How far round a town the map is fitted to, in the map's units (a thousand across the world): some 300 km
 * across, so the town is seen among its neighbours and its country's edge; at 75 km it was a field of one colour.
 * A region of one town, or of a few close together, is fitted as widely. */
const ROUND_A_TOWN = 6;
const around = ([west, north, east, south]: Box): Box => {
  const x = (west + east) / 2, y = (north + south) / 2;
  return [Math.min(west, x - ROUND_A_TOWN), Math.min(north, y - ROUND_A_TOWN), Math.max(east, x + ROUND_A_TOWN),
          Math.max(south, y + ROUND_A_TOWN)];
};

/** What the map is narrowed to beside a search (`map_routes.narrowed`), none by default: the filters a Jobs page
 * has that mean something for every job, and any one of their own words (`mine`). */
type Narrow = { mine: boolean; remote: boolean; word: string[]; source: string[]; company: string[];
                min_fit: number | null };
const WIDE: Narrow = { mine: false, remote: false, word: [], source: [], company: [], min_fit: null };
/** The places are the map's own: none is ever picked in its filters. */
const NOWHERE = { continent: [], country: [], city: [], continents: [], countries: [], cities: [] };

/** Whether the tab is the one on the screen: a hidden one asks for nothing and draws nothing. */
function useShown(): boolean {
  const [shown, setShown] = useState(() => document.visibilityState === "visible");
  useEffect(() => {
    const change = () => setShown(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", change);
    return () => document.removeEventListener("visibilitychange", change);
  }, []);
  return shown;
}

/** A point of the map, a tenth of a unit close, as one number. */
const spotOf = (x: number, y: number) => Math.round(x * 10) * 10_000 + Math.round(y * 10);

/** What the panels floating over the board cover, measured, so a place is fitted into what is left: a band
 * across it covers its top or its foot, a column down it a side, and a corner's panel the top or the foot. On a
 * phone the search and the list are in a drawer dragged up over the board, and it covers what it shows when down
 * (`.map-peek`), however far up it is: the map is not fitted again as a finger moves it. The layout is
 * `map.css`'s alone. */
function useInset(page: RefObject<HTMLElement | null>): Inset {
  const [inset, setInset] = useState<Inset>([0, 0, 0, 0]);
  useEffect(() => {
    const element = page.current!;
    const board = element.querySelector<HTMLElement>(".map-board")!;
    const drawer = element.querySelector<HTMLElement>(".map-drawer")!;
    const measure = () => {
      const room = board.getBoundingClientRect();
      const edge: Inset = [0, 0, 0, 0];
      const dragged = draggable(drawer);
      element.querySelectorAll<HTMLElement>("[data-panel]").forEach((panel) => {
        if (dragged && drawer.contains(panel)) return;
        const box = panel.getBoundingClientRect();
        if (!box.width || box.top >= room.bottom - 1 || box.bottom <= room.top + 1) return;
        if (box.height > room.height * 0.6 && box.width < room.width * 0.6) {
          if (box.left + box.width / 2 > room.left + room.width / 2) edge[1] = Math.max(edge[1], room.right - box.left);
          else edge[3] = Math.max(edge[3], box.right - room.left);
        } else if (box.top + box.height / 2 < room.top + room.height / 2) {
          edge[0] = Math.max(edge[0], box.bottom - room.top);
        } else {
          edge[2] = Math.max(edge[2], room.bottom - box.top);
        }
      });
      setInset((now) => (now.join() === edge.map(Math.round).join() ? now : edge.map(Math.round) as Inset));
    };
    const sized = new ResizeObserver(measure);
    sized.observe(board);
    element.querySelectorAll("[data-panel]").forEach((panel) => sized.observe(panel));
    return () => sized.disconnect();
  }, [page]);
  return inset;
}

/** The region a place is in: itself, or a town's, from its country's regions. */
const regionOf = (place: Place, regions: Region[]): Region | undefined =>
  place?.kind === "region" ? place.region
    : place?.kind === "town" ? regions.find((each) => each.code === place.town.region) : undefined;

/** The place's name and box, and the place it is in. */
function where(world: World, place: Place, regions: Region[]): {
  name: string; box: Box; up: Place; country?: Country; region?: Region;
} {
  const country = place && place.kind !== "continent" ? world.countries.find((each) => each.id === place.code)
    : undefined;
  const region = regionOf(place, regions);
  const inCountry: Place = country ? { kind: "country", code: country.id } : null;
  if (place?.kind === "town" && country) {
    const { x, y } = place.town;
    return { name: place.town.town, country, region, box: around([x, y, x, y]),
             up: region ? { kind: "region", code: country.id, region } : inCountry };
  }
  if (place?.kind === "region" && country) {
    return { name: place.region.name, country, region, box: around(place.region.box), up: inCountry };
  }
  const continent = world.continents.find((each) => each.id === (country?.continent ?? place?.code));
  if (country) return { name: country.name, box: country.box, country,
                        up: continent ? { kind: "continent", code: continent.id } : null };
  if (continent) return { name: continent.name, box: continent.box, up: null };
  return { name: t.map.theWorld, box: [0, 0, world.width, world.height], up: null };
}

/** The places one level in from here, each with its jobs, and the one picked: from the world, the continents;
 * from a continent, its countries; from a country, its regions, or the continent's countries where it has none
 * with jobs; from a region or a town in one, the region's towns. `jobsAt` counts a region's or a town's from the
 * map's lights, as the map is narrowed. */
type Offer = { label: string; picked: string; places: { code: string; name: string; jobs: number; place: Place }[] };
function offered(world: World, counts: Record<string, number>, place: Place, regions: Region[],
                 jobsAt: (towns: Town[]) => number): Offer {
  const region = regionOf(place, regions);
  if (region && place) {
    return { label: t.map.pickTown, picked: place.kind === "town" ? place.town.town : "",
             places: region.towns.map((town) => ({ code: town.town, name: town.town, jobs: jobsAt([town]),
                                                   place: { kind: "town", code: town.country, town } })) };
  }
  if (place?.kind === "country" && regions.length) {
    const places = regions.map((each) => ({ code: each.code, name: each.name, jobs: jobsAt(each.towns),
                                            place: { kind: "region", code: place.code, region: each } as Place }));
    if (places.some((each) => each.jobs)) return { label: t.map.pickRegion, picked: "", places };
  }
  const continent = place && (place.kind === "continent" ? place.code
    : world.countries.find((each) => each.id === place.code)?.continent);
  if (continent) {
    return { label: t.map.pickCountry, picked: place?.kind === "country" ? place.code : "",
             places: world.countries.filter((each) => each.continent === continent).map((each) => ({
               code: each.id, name: each.name, jobs: counts[each.id] ?? 0, place: { kind: "country", code: each.id },
             })) };
  }
  return { label: t.map.pickContinent, picked: "", places: world.continents.map((each) => ({
    code: each.id, name: each.name, place: { kind: "continent", code: each.id },
    jobs: world.countries.filter((country) => country.continent === each.id)
      .reduce((sum, country) => sum + (counts[country.id] ?? 0), 0),
  })) };
}

/** The places one level in from here (`offered`), by name, the most jobs first; none without jobs. */
function PlacePick({ offer, onPlace }: { offer: Offer; onPlace: (place: Place) => void }) {
  const places = offer.places.filter((each) => each.jobs || each.code === offer.picked)
    .sort((a, b) => b.jobs - a.jobs || a.name.localeCompare(b.name));
  if (!places.length) return null;
  return (
    <label className="map-pick">
      <select value={offer.picked} aria-label={offer.label}
              onChange={(event) => onPlace(places.find((each) => each.code === event.target.value)!.place)}>
        <option value="" disabled>{offer.label}</option>
        {places.map((each) => <option key={each.code} value={each.code}>{each.name} · {count(each.jobs)}</option>)}
      </select>
    </label>
  );
}

/** The live count, and the time, ticking. */
function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = window.setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(tick);
  }, []);
  return <time>{now.toISOString().slice(11, 19)} UTC</time>;
}

/** The pipeline, the jobs it has just put on the map and whose the data is, at the foot of the board. Apart from the
 * page, so that a new job, every second or so, draws its own line again and not the page and its list as well. */
function Ops({ pipe, map }: { pipe: Ref<PipeHandle>; map: RefObject<MapHandle | null> }) {
  const [log, setLog] = useState<Ping[]>([]);
  return (
    <div className="map-ops" data-panel>
      <Pipeline handle={pipe} onPlot={(ping, from) => {
        map.current?.plot(ping, called(ping), from);
        setLog((last) => [ping, ...last].slice(0, 5));
      }} />
      <ol className="map-log" aria-label={t.map.justFound}>
        {log.map((ping) => (
          <li key={ping.id}><time>{ping.at.slice(11, 16)}</time> {called(ping)}</li>
        ))}
      </ol>
      <Credit />
    </div>
  );
}

/** A job of the list, opened: the posting, its bookmark, and the buttons a Jobs page's job has opened
 * (`useButtons`): its CV and cover letter, "Apply on …", "I applied" and Skip, then its Undo once marked. */
function Opened({ job, done, onMark, onClose }: {
  job: MapJob;
  done?: Mark;
  onMark: (job: MapJob, kind: Mark, on: boolean) => void;
  onClose: () => void;
}) {
  const [saved, setSaved] = useState(() => bookmarked(job));
  const { everything } = useButtons(job, onMark);
  return (
    <JobView id={job.id} title={job.title} onClose={onClose}>
      <div className="map-open-bar">
        <p className="job-meta">{[job.company, job.city].filter(Boolean).join(" · ")}</p>
        <button type="button" className={saved ? "bookmark on" : "bookmark"} aria-pressed={saved}
                aria-label={saved ? t.card.unsave : t.card.save} title={saved ? t.card.savedTitle : t.card.save}
                onClick={() => {
                  setSaved(!saved);
                  void bookmark(job.id, !saved);
                }}>
          {PICTURES.bookmark}
        </button>
      </div>
      {done ? <Gone title={job.title} done={done} onUndo={() => onMark(job, done, false)} /> : everything}
    </JobView>
  );
}

export function MapPage({ starter, onChanged }: { starter: boolean; onChanged: () => void }) {
  const world = useWorld();
  const shown = useShown();
  const page = useRef<HTMLDivElement>(null);
  const inset = useInset(page);
  const drawer = useRef<HTMLDivElement>(null);
  const grip = useRef<HTMLButtonElement>(null);
  // Down, the drawer shows its grip and the search: down to where the list starts.
  const { up, toggle } = useDrawer(drawer, grip,
                                   () => drawer.current!.querySelector<HTMLElement>(".map-list")!.offsetTop);
  const map = useRef<MapHandle>(null);
  const pipe = useRef<PipeHandle>(null);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [narrow, setNarrow] = useState<Narrow>(WIDE);
  const [filtering, setFiltering] = useState(false);
  const [place, setPlace] = useState<Place>(null);
  // The places what is typed can be (owner, 2026-12-10: "search for their home town or city on the map"), offered
  // under the search, and none for a job (owner, 2026-12-12: "when we search for jobs, it should not bring up
  // suggestions"): one picked, the map goes to it and lists its jobs, the search left with its job's words.
  const [towns, setTowns] = useState<Towns>({ towns: [], words: "" });
  const [jobs, setJobs] = useState<MapJobs | null>(null);
  const [open, setOpen] = useState<MapJob | null>(null);
  // Skipped or applied to here: gone from the list, as from a Jobs page, and its Undo while it is open.
  const [marked, setMarked] = useState<Map<number, Mark>>(new Map());
  const onMark = (job: MapJob, kind: Mark, on: boolean) => {
    const next = new Map(marked);
    if (on) next.set(job.id, kind);
    else next.delete(job.id);
    setMarked(next);
    void record(job.id, kind, on).then(() => {
      if (kind === "applied") onChanged();
    });
  };
  const now = useNow();
  // The question every part of the map asks: the search and the filters on.
  const question = new URLSearchParams({ ...(q ? { q } : {}), ...(narrow.mine ? { mine: "true" } : {}),
                                         ...(narrow.remote ? { remote: "true" } : {}),
                                         ...(narrow.min_fit ? { min_fit: `${narrow.min_fit}` } : {}) });
  for (const key of ["word", "source", "company"] as const) for (const each of narrow[key]) question.append(key, each);
  const asked = question.toString();
  const { view, asking } = useLive(asked, shown, (ping) => pipe.current?.add(ping));

  // What is typed is asked for once they stop typing.
  useEffect(() => {
    const ask = window.setTimeout(() => setQ(typed.trim()), 350);
    return () => clearTimeout(ask);
  }, [typed]);

  useEffect(() => {
    let live = true;
    setTowns({ towns: [], words: "" });
    if (q.length >= 2) {
      api.get<Towns>(`/map/towns?q=${encodeURIComponent(q)}`).then((found) => live && setTowns(found), () => undefined);
    }
    return () => {
      live = false;
    };
  }, [q]);
  // A country has no town: "nurse in Germany".
  const goTo = (town: Town, words = "") => {
    setTyped(words);
    setQ(words);
    if (!town.town) {
      setPlace({ kind: "country", code: town.country });
      return;
    }
    setPlace({ kind: "town", code: town.country, town });
    map.current?.plot({ x: town.x, y: town.y }, town.town.toUpperCase());
  };
  const go = (next: Place) => (next?.kind === "town" ? goTo(next.town) : setPlace(next));

  // The regions of the country the map is in, read as it goes into one.
  const inCountry = place && place.kind !== "continent" ? place.code : null;
  const [regions, setRegions] = useState<{ country: string; list: Region[] } | null>(null);
  useEffect(() => {
    let live = true;
    if (inCountry) {
      api.get<Region[]>(`/map/regions?country=${inCountry}`)
        .then((list) => live && setRegions({ country: inCountry, list }), () => undefined);
    }
    return () => {
      live = false;
    };
  }, [inCountry]);
  const theirs = regions && regions.country === inCountry ? regions.list : [];

  useEffect(() => {
    let live = true;
    const here = new URLSearchParams(asked);
    if (place) here.set(place.kind === "continent" ? "continent" : "country", place.code);
    if (place?.kind === "region") here.set("region", place.region.code);
    if (place?.kind === "town") here.set("town", place.town.town);
    api.get<MapJobs>(`/map/jobs?${here}`).then((read) => live && setJobs(read), () => live && setJobs(null));
    return () => {
      live = false;
    };
  }, [asked, place]);

  const here = world ? where(world, place, theirs) : null;
  const counts = view?.countries ?? {};
  // A town's and a region's, from their lights on the map, which are counted as the map is narrowed: each light
  // once, as two towns close together are one. Only once in a country: 28,000 of them held a phone's map up as it
  // opened, and nobody asks before.
  const lights = useMemo(() => new Map(inCountry ? view?.spots.map(([x, y, n]) => [spotOf(x, y), n]) : []),
                         [view, !inCountry]);
  const jobsAt = (towns: Town[]) => [...new Set(towns.map(({ x, y }) => spotOf(x, y)))]
    .reduce((sum, at) => sum + (lights.get(at) ?? 0), 0);
  const jobsHere = !view || !world ? null : place?.kind === "town" ? jobsAt([place.town])
    : place?.kind === "region" ? jobsAt(place.region.towns)
    : here?.country ? counts[here.country.id] ?? 0
    : place ? world.countries.filter((each) => each.continent === place.code)
      .reduce((sum, each) => sum + (counts[each.id] ?? 0), 0)
      : view.total;
  // A tap goes in a level: the world to a continent, anything to a country; on the sea, out a level.
  const pick = (country: Country | null) => {
    if (country && !place) setPlace({ kind: "continent", code: country.continent });
    else if (country) setPlace({ kind: "country", code: country.id });
    else setPlace(here?.up ?? null);
  };
  const continent: Place = here?.country ? { kind: "continent", code: here.country.continent } : place;
  const set = (change: Partial<Narrow>) => setNarrow((now) => ({ ...now, ...change }));
  // What the filters offer, from the list's last answer: their words, a match score where their plan and their
  // documents make one, and every job site with how many of the map's jobs came from it.
  const offers = { ...NOWHERE, sources: jobs?.sources ?? [] };
  const scoring = jobs?.match_scores ?? false;
  const on: [string, Partial<Narrow>][] = [
    ...(narrow.min_fit ? [[t.finder.chipScore(narrow.min_fit), { min_fit: null }] as [string, Partial<Narrow>]] : []),
    ...(narrow.mine ? [[t.map.mineChip, { mine: false }] as [string, Partial<Narrow>]] : []),
    ...narrow.word.map((each): [string, Partial<Narrow>] => [each, { word: narrow.word.filter((other) => other !== each) }]),
    ...narrowing({ ...NOWHERE, ...narrow }, offers),
  ];

  return (
    <div className="map-page" ref={page}>
      <div className="map-board">
        {world && here ? (
          <IntelMap world={world} view={view} aim={here.box} inset={inset} awake={shown} named={3} handle={map}
                    country={here.country?.id ?? null} continent={continent?.code ?? null} onPick={pick} />
        ) : null}
        <div className="map-hud" data-panel>
          <p className="map-live"><i />{t.map.live} <Clock /></p>
          <p className="map-total" aria-busy={asking}>
            <strong>{view ? count(view.total) : "—"}</strong>
            <span>{asking ? t.map.searching : t.map.jobs}</span>
          </p>
        </div>
        <Ops pipe={pipe} map={map} />
      </div>

      {/* On a phone, what the drawer covers when it is down; nothing wider. */}
      <div className="map-peek" data-panel aria-hidden="true" />
      {/* On a phone, the search and the list in one drawer over the whole-screen map (owner, 2026-12-08); wider,
          each a panel of its own. */}
      <div className="map-drawer" ref={drawer}>
        <button type="button" className="map-grip" ref={grip} aria-expanded={up}
                aria-label={up ? t.map.showMap : t.map.showJobs} onClick={toggle} />
        <section className="map-find" data-panel aria-label={t.map.find}>
          <Finder query={typed} onQuery={setTyped} label={t.map.search} on={on.length}
                  onOpen={() => setFiltering(true)} />
          {towns.towns.length && typed.trim() ? (
            <ul className="map-towns" aria-label={t.map.towns}>
              {towns.towns.map((town) => {
                const country = world?.countries.find((each) => each.id === town.country)?.name ?? town.country;
                return (
                  <li key={`${town.country}/${town.town}`}>
                    <button type="button" className="map-town" onClick={() => goTo(town, towns.words)}>
                      <strong>{town.town || country}</strong>
                      {town.town ? <span>{country}</span> : null}
                      <small>{t.map.townJobs(town.jobs, count(town.jobs))}</small>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : null}
          <FiltersOn on={on} set={set} clear={() => setNarrow(WIDE)} />
          <nav className="map-crumbs" aria-label={t.map.whereOnMap}>
            <button type="button" aria-current={!place ? "location" : undefined} onClick={() => setPlace(null)}>
              {t.map.world}
            </button>
            {world && continent ? (
              <button type="button" aria-current={place?.kind === "continent" ? "location" : undefined}
                      onClick={() => setPlace(continent)}>
                {world.continents.find((each) => each.id === continent.code)?.name}
              </button>
            ) : null}
            {here?.country ? (
              <button type="button" aria-current={place?.kind === "country" ? "location" : undefined}
                      onClick={() => setPlace({ kind: "country", code: here.country!.id })}>
                {here.country.name}
              </button>
            ) : null}
            {here?.region && here.country ? (
              <button type="button" aria-current={place?.kind === "region" ? "location" : undefined}
                      onClick={() => setPlace({ kind: "region", code: here.country!.id, region: here.region! })}>
                {here.region.name}
              </button>
            ) : null}
            {place?.kind === "town" ? <button type="button" aria-current="location">{place.town.town}</button> : null}
          </nav>
        </section>

        <section className="map-list" data-panel aria-labelledby="map-place">
          <header>
            {/* Keyed by the place, so its name comes in again, glitching, at each new one. */}
            <h2 key={here?.name} id="map-place">{here?.name ?? t.map.theWorld}</h2>
            <p>
              <strong>{jobsHere === null ? "—" : count(jobsHere)}</strong> {asking ? t.map.searching : t.map.jobs}
            </p>
            {world ? <PlacePick offer={offered(world, counts, place, theirs, jobsAt)} onPlace={go} /> : null}
            <p className="map-hint">{t.map.hints[here?.country ? "country" : place ? "continent" : "world"]}</p>
          </header>
          {jobs?.waiting ? (
            <MemberLock starter={starter}>{t.map.waiting(count(jobs.waiting))}</MemberLock>
          ) : null}
          {jobs && !jobs.jobs.length ? (
            <p className="muted">{q ? t.map.noneFor(q) : t.map.none}</p>
          ) : null}
          <ol className="map-jobs">
            {jobs?.jobs.filter((job) => !marked.has(job.id)).map((job) => (
              <li key={job.id}>
                <button type="button" className="map-job" onClick={() => setOpen(job)}>
                  <strong>{job.title}</strong>
                  <span>{[job.company, job.city].filter(Boolean).join(" · ")}</span>
                  <time dateTime={job.at}>{ago(job.at, now)}</time>
                </button>
              </li>
            ))}
          </ol>
        </section>
      </div>
      {open ? <Opened job={open} done={marked.get(open.id)} onMark={onMark} onClose={() => setOpen(null)} /> : null}
      {filtering ? (
        <FilterSheet on={on.length > 0} clear={() => setNarrow(WIDE)} showing={showing(asking, jobsHere ?? 0)}
                     onClose={() => setFiltering(false)}>
          {scoring ? (
            <ScoreSection fit={narrow.min_fit} set={(min_fit) => set({ min_fit })} hint={t.map.scoreHint} />
          ) : null}
          <WhereSection narrow={{ ...NOWHERE, remote: narrow.remote }} set={set} offers={offers} hint={t.map.whereHint} />
          <MoreFilters on={folded(narrow) + narrow.word.length + (narrow.mine ? 1 : 0)}>
            {jobs?.words.length ? (
              <section className="filter-group">
                <h3>{t.finder.yourWords}</h3>
                <p className="filter-hint">{t.finder.wordsHint}</p>
                <label className="pick">
                  <input type="checkbox" role="switch" checked={narrow.mine} onChange={() => set({ mine: !narrow.mine })} />
                  <span>{t.map.mine}<span className="pick-hint">{t.map.mineHint}</span></span>
                </label>
                <div className="chips" role="group" aria-label={t.finder.yourWords}>
                  {jobs.words.map((each) => {
                    const pressed = narrow.word.includes(each);
                    return (
                      <button key={each} type="button" className={pressed ? "chip on" : "chip"} aria-pressed={pressed}
                              onClick={() => set({ word: toggled(narrow.word, each) })}>
                        {each}
                      </button>
                    );
                  })}
                </div>
              </section>
            ) : null}
            <CompaniesSection company={narrow.company} set={set} />
            <SitesSection narrow={narrow} set={set} offers={offers} />
          </MoreFilters>
        </FilterSheet>
      ) : null}
    </div>
  );
}
