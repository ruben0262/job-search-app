/** The map (owner, 2026-12-05: "a world map, where we can select continents and countries too by hovering, and
 * we can see where all the jobs are listed around the world ... a digital intel board where we can constantly see
 * jobs moving and being plotted"; that evening, every job a Jobs page can show, each at its town). A laptop's and
 * a tablet's is the whole page, with the search, the live count, the pipeline and the place's jobs floating over
 * the map; a phone's is the map on top and the list under it (owner, the same day). It opens on the world, and a
 * tap goes in a level, to a continent and then a country, the list following (owner, 2026-12-07: "a top down on
 * the jobs ... where we select continents first, and then those jobs appear, and then select countries after");
 * the places a tap goes into pulse round their edges as a level is shown, and are offered by name beside the
 * list too. A tap on the sea or the crumbs comes back out. Narrowed as a Jobs page is, behind one button, to the
 * person's own words or remote jobs, and by default to nothing: every job coming in. The list follows the
 * person's plan, as their Jobs page does. */
import { useEffect, useRef, useState, type RefObject } from "react";

import { api, type Schema } from "../api";
import { FilterSheet, Finder, FiltersOn, showing } from "../finder";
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

type MapJobs = Schema<"MapJobs">;
type MapJob = Schema<"MapJob">;
/** Where the map is: a continent or a country, apart (Asia and American Samoa are both "AS"), or the world. */
type Place = { kind: "continent" | "country"; code: string } | null;

/** What the map is narrowed to beside a search (`map_routes.narrowed`), none by default. */
type Narrow = { mine: boolean; remote: boolean };
const WIDE: Narrow = { mine: false, remote: false };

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

/** What the panels floating over the board cover, measured, so a place is fitted into what is left: a band
 * across it covers its top or its foot, a column down it a side, and a corner's panel the top or the foot. A
 * panel not over the board (a phone's list, under it) covers nothing. The layout is `map.css`'s alone. */
function useInset(page: RefObject<HTMLElement | null>): Inset {
  const [inset, setInset] = useState<Inset>([0, 0, 0, 0]);
  useEffect(() => {
    const element = page.current!;
    const board = element.querySelector<HTMLElement>(".map-board")!;
    const measure = () => {
      const room = board.getBoundingClientRect();
      const edge: Inset = [0, 0, 0, 0];
      element.querySelectorAll<HTMLElement>("[data-panel]").forEach((panel) => {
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

/** The place's name and box, and the place it is in. */
function where(world: World, place: Place): { name: string; box: Box; up: Place; country?: Country } {
  const country = place?.kind === "country" ? world.countries.find((each) => each.id === place.code) : undefined;
  const continent = world.continents.find((each) => each.id === (country?.continent ?? place?.code));
  if (country) return { name: country.name, box: country.box, country,
                        up: continent ? { kind: "continent", code: continent.id } : null };
  if (continent) return { name: continent.name, box: continent.box, up: null };
  return { name: t.map.theWorld, box: [0, 0, world.width, world.height], up: null };
}

/** The places a tap goes into from here, by name, the most jobs first, and the one picked: from the world, the
 * continents with jobs; from a continent or a country, the continent's countries with jobs. */
function PlacePick({ world, counts, place, onPlace }: {
  world: World;
  counts: Record<string, number>;
  place: Place;
  onPlace: (place: Place) => void;
}) {
  const continent = place && (place.kind === "continent" ? place.code
    : world.countries.find((each) => each.id === place.code)?.continent);
  const jobs = new Map<string, number>();
  for (const each of world.countries) {
    const key = continent ? (each.continent === continent ? each.id : null) : each.continent;
    if (key && counts[each.id]) jobs.set(key, (jobs.get(key) ?? 0) + counts[each.id]!);
  }
  const named = (code: string) => (continent ? world.countries.find((each) => each.id === code)
    : world.continents.find((each) => each.id === code))?.name ?? code;
  const offered = [...jobs].sort((a, b) => b[1] - a[1]);
  if (!offered.length) return null;
  const label = continent ? t.map.pickCountry : t.map.pickContinent;
  return (
    <label className="map-pick">
      <select value={place?.kind === "country" ? place.code : ""} aria-label={label}
              onChange={(event) => onPlace({ kind: continent ? "country" : "continent", code: event.target.value })}>
        <option value="" disabled>{label}</option>
        {offered.map(([code, n]) => <option key={code} value={code}>{named(code)} · {count(n)}</option>)}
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
  const map = useRef<MapHandle>(null);
  const pipe = useRef<PipeHandle>(null);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [narrow, setNarrow] = useState<Narrow>(WIDE);
  const [filtering, setFiltering] = useState(false);
  const [place, setPlace] = useState<Place>(null);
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
  const [log, setLog] = useState<Ping[]>([]);
  const now = useNow();
  // The question every part of the map asks: the search and the filters on.
  const asked = new URLSearchParams({ ...(q ? { q } : {}), ...(narrow.mine ? { mine: "true" } : {}),
                                      ...(narrow.remote ? { remote: "true" } : {}) }).toString();
  const { view, asking } = useLive(asked, shown, (ping) => pipe.current?.add(ping));

  // What is typed is asked for once they stop typing.
  useEffect(() => {
    const ask = window.setTimeout(() => setQ(typed.trim()), 350);
    return () => clearTimeout(ask);
  }, [typed]);

  useEffect(() => {
    let live = true;
    const here = new URLSearchParams(asked);
    if (place) here.set(place.kind, place.code);
    api.get<MapJobs>(`/map/jobs?${here}`).then((read) => live && setJobs(read), () => live && setJobs(null));
    return () => {
      live = false;
    };
  }, [asked, place]);

  const here = world ? where(world, place) : null;
  const counts = view?.countries ?? {};
  const jobsHere = !view || !world ? null : here?.country ? counts[here.country.id] ?? 0
    : place ? world.countries.filter((each) => each.continent === place.code)
      .reduce((sum, each) => sum + (counts[each.id] ?? 0), 0)
      : view.total;
  // A tap goes in a level: the world to a continent, anything to a country; on the sea, out a level.
  const pick = (country: Country | null) => {
    if (country && !place) setPlace({ kind: "continent", code: country.continent });
    else if (country) setPlace({ kind: "country", code: country.id });
    else setPlace(here?.up ?? null);
  };
  const continent = place?.kind === "country" ? here?.up : place;
  const set = (change: Partial<Narrow>) => setNarrow((now) => ({ ...now, ...change }));
  const on: [string, Partial<Narrow>][] = [
    ...(narrow.mine ? [[t.map.mineChip, { mine: false }] as [string, Partial<Narrow>]] : []),
    ...(narrow.remote ? [[t.finder.remoteOnly, { remote: false }] as [string, Partial<Narrow>]] : []),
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
      </div>

      <section className="map-find" data-panel aria-label={t.map.find}>
        <Finder query={typed} onQuery={setTyped} label={t.map.searchTitles} on={on.length}
                onOpen={() => setFiltering(true)} />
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
          {here?.country ? <button type="button" aria-current="location">{here.country.name}</button> : null}
        </nav>
      </section>

      <section className="map-list" data-panel aria-labelledby="map-place">
        <header>
          {/* Keyed by the place, so its name comes in again, glitching, at each new one. */}
          <h2 key={here?.name} id="map-place">{here?.name ?? t.map.theWorld}</h2>
          <p><strong>{jobsHere === null ? "—" : count(jobsHere)}</strong> {asking ? t.map.searching : t.map.jobs}</p>
          {world ? <PlacePick world={world} counts={counts} place={place} onPlace={setPlace} /> : null}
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
      {open ? <Opened job={open} done={marked.get(open.id)} onMark={onMark} onClose={() => setOpen(null)} /> : null}
      {filtering ? (
        <FilterSheet on={on.length > 0} clear={() => setNarrow(WIDE)} showing={showing(asking, jobsHere ?? 0)}
                     onClose={() => setFiltering(false)}>
          <section className="filter-group">
            <h3>{t.map.only}</h3>
            <p className="filter-hint">{t.map.onlyHint}</p>
            <label className="pick">
              <input type="checkbox" role="switch" checked={narrow.mine} onChange={() => set({ mine: !narrow.mine })} />
              <span>{t.map.mine}<span className="pick-hint">{t.map.mineHint}</span></span>
            </label>
            <label className="pick">
              <input type="checkbox" role="switch" checked={narrow.remote}
                     onChange={() => set({ remote: !narrow.remote })} />
              <span>{t.map.remote}</span>
            </label>
          </section>
        </FilterSheet>
      ) : null}
    </div>
  );
}
