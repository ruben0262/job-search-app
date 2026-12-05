/** The map (owner, 2026-12-05: "a world map, where we can select continents and countries too by hovering, and
 * we can see where all the jobs are listed around the world ... a digital intel board where we can constantly see
 * jobs moving and being plotted"; that evening, every job a Jobs page can show, each at its town). A laptop's and a tablet's is the whole page, with the search, the live
 * count, the pipeline and the place's jobs floating over the map; a phone's is the map on top and the list
 * under it (owner, the same day). A tap goes in a level, the world to a continent to a country, and a tap on the
 * sea or the crumbs comes back out. The list follows the person's plan, as their Jobs page does. */
import { useEffect, useRef, useState, type RefObject } from "react";

import { api, type Schema } from "../api";
import { JobView } from "../jobview";
import { Credit, IntelMap, called, type Inset, type MapHandle } from "../map/IntelMap";
import { useLive, type Ping } from "../map/live";
import { Pipeline, type PipeHandle } from "../map/Pipeline";
import { useWorld, type Box, type Country, type World } from "../map/world";
import { bookmark, bookmarked } from "../marks";
import { MemberLock } from "../membership";
import { ago, useNow } from "../time";
import { PICTURES } from "./JobsPage";
import "../map/map.css";

type MapJobs = Schema<"MapJobs">;
type MapJob = Schema<"MapJob">;
/** Where the map is: a continent or a country, apart (Asia and American Samoa are both "AS"), or the world. */
type Place = { kind: "continent" | "country"; code: string } | null;

/** Where most of the jobs are, for now: the map opens there. */
const HOME: Place = { kind: "continent", code: "EU" };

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
  return { name: "The world", box: [0, 0, world.width, world.height], up: null };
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

/** A job of the list, opened: the posting, its way to apply, and its bookmark. */
function Opened({ job, onClose }: { job: MapJob; onClose: () => void }) {
  const [saved, setSaved] = useState(() => bookmarked(job));
  return (
    <JobView id={job.id} title={job.title} onClose={onClose}>
      <p className="job-meta">{[job.company, job.city].filter(Boolean).join(" · ")}</p>
      <div className="map-open-bar">
        <a className="button small apply" href={job.url} target="_blank" rel="noreferrer">
          Apply on {job.apply_on}{PICTURES.apply}
        </a>
        <button type="button" className={saved ? "bookmark on" : "bookmark"} aria-pressed={saved}
                aria-label={saved ? "Remove from Saved" : "Save for later"} title={saved ? "Saved" : "Save for later"}
                onClick={() => {
                  setSaved(!saved);
                  void bookmark(job.id, !saved);
                }}>
          {PICTURES.bookmark}
        </button>
      </div>
    </JobView>
  );
}

export function MapPage({ starter }: { starter: boolean }) {
  const world = useWorld();
  const shown = useShown();
  const page = useRef<HTMLDivElement>(null);
  const inset = useInset(page);
  const map = useRef<MapHandle>(null);
  const pipe = useRef<PipeHandle>(null);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [place, setPlace] = useState<Place>(HOME);
  const [jobs, setJobs] = useState<MapJobs | null>(null);
  const [open, setOpen] = useState<MapJob | null>(null);
  const [log, setLog] = useState<Ping[]>([]);
  const now = useNow();
  const { view, asking } = useLive(q, shown, (ping) => pipe.current?.add(ping));

  // What is typed is asked for once they stop typing.
  useEffect(() => {
    const ask = window.setTimeout(() => setQ(typed.trim()), 350);
    return () => clearTimeout(ask);
  }, [typed]);

  useEffect(() => {
    let live = true;
    const asked = new URLSearchParams(q ? { q } : {});
    if (place) asked.set(place.kind, place.code);
    api.get<MapJobs>(`/map/jobs?${asked}`).then((read) => live && setJobs(read), () => live && setJobs(null));
    return () => {
      live = false;
    };
  }, [q, place]);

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

  return (
    <div className="map-page" ref={page}>
      <div className="map-board">
        {world && here ? (
          <IntelMap world={world} view={view} aim={here.box} inset={inset} awake={shown} named handle={map}
                    country={here.country?.id ?? null} continent={continent?.code ?? null} onPick={pick} />
        ) : null}
        <div className="map-hud" data-panel>
          <p className="map-live"><i />Live <Clock /></p>
          <p className="map-total" aria-busy={asking}>
            <strong>{view ? view.total.toLocaleString() : "—"}</strong>
            <span>{asking ? "searching…" : "jobs"}</span>
          </p>
        </div>
        <div className="map-ops" data-panel>
          <Pipeline handle={pipe} onPlot={(ping, from) => {
            map.current?.plot(ping, from);
            setLog((last) => [ping, ...last].slice(0, 5));
          }} />
          <ol className="map-log" aria-label="Just found">
            {log.map((ping) => (
              <li key={ping.id}><time>{ping.at.slice(11, 16)}</time> {called(ping)}</li>
            ))}
          </ol>
          <Credit />
        </div>
      </div>

      <section className="map-find" data-panel aria-label="Find jobs on the map">
        <input type="search" value={typed} onChange={(event) => setTyped(event.target.value)}
               placeholder="Search job titles" aria-label="Search job titles" enterKeyHint="search" />
        <nav className="map-crumbs" aria-label="Where on the map">
          <button type="button" aria-current={!place ? "location" : undefined} onClick={() => setPlace(null)}>
            World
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
          <h2 key={here?.name} id="map-place">{here?.name ?? "The world"}</h2>
          <p><strong>{jobsHere === null ? "—" : jobsHere.toLocaleString()}</strong> {asking ? "searching…" : "jobs"}</p>
          <p className="map-hint">Tap a place on the map to see its jobs.</p>
        </header>
        {jobs?.waiting ? (
          <MemberLock starter={starter}>{jobs.waiting.toLocaleString()} newer jobs here are for members now.</MemberLock>
        ) : null}
        {jobs && !jobs.jobs.length ? (
          <p className="muted">{q ? `No "${q}" jobs here yet.` : "No jobs here yet."}</p>
        ) : null}
        <ol className="map-jobs">
          {jobs?.jobs.map((job) => (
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
      {open ? <Opened job={open} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}
