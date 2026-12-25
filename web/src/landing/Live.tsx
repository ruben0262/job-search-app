/** See it working: the real thing, for anybody (owner, 2026-12-25: "has to show it working in real time or do something
 * more useful"). Real jobs as they come in, and a box to type the job they want and see its own: how many the last day
 * brought near them, and the newest, each with where it is, the job site it is on and how new it is
 * (`/jobs/live`, `services/api/map_routes.py`). Who is hiring and where to apply are inside, as on the map, so a job
 * tapped leads to signing up. It was a phone playing a day's use, then three stills of one: pictures of made-up jobs,
 * which told nobody anything about their own. Never quoted in a search result: the jobs are gone by the time it is read
 * (`data-nosnippet`). */
import { useEffect, useRef, useState, type CSSProperties } from "react";

import { api, type Schema } from "../api";
import { count, nameOf, t } from "../i18n";
import { ago, useNow } from "../time";
import { Arrow } from "./pricecards";

type LiveJob = Schema<"LiveJob">;
type LiveJobs = Schema<"LiveJobs">;

/** The jobs on the screen, and how often the newest are asked for, in ms. */
const ROWS = 6;
const LOOK = 10_000;
/** How long after the last letter a search is asked, in ms. */
const TYPED = 500;

/** Newest first, as many as are shown and one more, which leaves under the edge as a new one lands. */
const newest = (jobs: LiveJob[]) => [...jobs].sort((a, b) => b.at.localeCompare(a.at) || b.id - a.id).slice(0, ROWS + 1);

/** The newest jobs of a search (`q`, "" for every job), asked for again every `LOOK` while `awake`, each new one landing
 * in its turn over the time to the next look. With nothing searched for, some of the first answer land so too, and the
 * list moves from the start; a search is shown whole at once. */
function useNewest(q: string, awake: boolean) {
  const [live, setLive] = useState<{ q: string; answer: LiveJobs; jobs: LiveJob[] } | null>(null);
  const [failed, setFailed] = useState(false);
  // The jobs that have been on the screen: one still waiting to land when they look away comes when they are back.
  const had = useRef({ q: "", ids: new Set<number>() });
  useEffect(() => {
    if (!awake) return;
    let on = true;
    const timers: number[] = [];
    const waiting = new Set<number>();
    const country = document.documentElement.dataset.country;
    const asked = new URLSearchParams({ q, ...(country ? { country } : {}) });
    const look = async () => {
      try {
        const answer = await api.get<LiveJobs>(`/jobs/live?${asked}`);
        if (!on) return;
        setFailed(false);
        const first = had.current.q !== q || had.current.ids.size === 0;
        if (first) had.current = { q, ids: new Set() };
        const { ids } = had.current;
        const fresh = answer.jobs.filter((job) => !ids.has(job.id) && !waiting.has(job.id));
        const later = !first ? fresh : q ? [] : fresh.slice(0, Math.max(0, fresh.length - ROWS));
        const now = first ? fresh.slice(later.length) : [];
        now.forEach((job) => ids.add(job.id));
        setLive((held) => ({ q, answer, jobs: first ? newest(now) : held?.jobs ?? [] }));
        later.reverse().forEach((job, i) => {
          waiting.add(job.id);
          timers.push(window.setTimeout(() => {
            ids.add(job.id);
            setLive((held) => held && { ...held, jobs: newest([job, ...held.jobs]) });
          }, ((i + 1) * LOOK) / (later.length + 1)));
        });
      } catch {
        // Offline or the server down: said while there is nothing to show, and asked again either way.
        if (on) setFailed(true);
      }
      if (on) timers.push(window.setTimeout(look, LOOK));
    };
    void look();
    return () => {
      on = false;
      timers.forEach(clearTimeout);
    };
  }, [q, awake]);
  return { live, failed, asking: live?.q !== q };
}

export function Live() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  // Asked for only while it is on the screen, or about to be, and the tab is shown.
  const [near, setNear] = useState(false);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const box = useRef<HTMLDivElement>(null);
  const { live, failed, asking } = useNewest(q, near && visible);

  useEffect(() => {
    const wait = setTimeout(() => setQ(typed.trim()), TYPED);
    return () => clearTimeout(wait);
  }, [typed]);

  useEffect(() => {
    const seen = new IntersectionObserver(([entry]) => setNear(entry!.isIntersecting), { rootMargin: "200px 0px" });
    seen.observe(box.current!);
    const shown = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", shown);
    return () => {
      seen.disconnect();
      document.removeEventListener("visibilitychange", shown);
    };
  }, []);

  const search = (text: string) => {
    setTyped(text);
    setQ(text.trim());
  };
  const found = live?.answer.found;
  const where = live && [live.answer.town, live.answer.country && nameOf("country", live.answer.country)]
    .filter(Boolean).join(", ");
  return (
    <div className="tile live" ref={box} data-reveal>
      <form role="search" onSubmit={(event) => {
        event.preventDefault();
        search(typed);
        // The phone's keyboard goes, and the jobs are in sight.
        (document.activeElement as HTMLElement | null)?.blur();
      }}>
        <input type="search" enterKeyHint="search" maxLength={100} aria-label={t.live.label}
               placeholder={t.live.example} value={typed} onChange={(event) => setTyped(event.target.value)} />
      </form>
      <div className="live-tries">
        {t.live.tries.map((job) => (
          <button key={job} type="button" className={typed === job ? "chip on" : "chip"} aria-pressed={typed === job}
                  onClick={() => search(typed === job ? "" : job)}>{job}</button>
        ))}
      </div>
      <div className="live-found" role="status" aria-busy={asking}>
        {found ? <strong>{count(found)}</strong> : found === 0 ? null : <i aria-hidden="true" />}
        <p>
          {found ? t.live.found(live!.answer.days) : found === 0 ? t.live.none(live!.answer.days) : t.live.now}
          {where ? <span>{where}</span> : null}
        </p>
      </div>
      <ol className="live-jobs" aria-label={t.live.list} aria-busy={asking} data-nosnippet
          style={{ "--rows": ROWS } as CSSProperties}>
        {live ? live.jobs.map((job, i) => <Row key={job.id} job={job} at={i} />)
          : failed ? <li className="live-failed">{t.live.failed}</li>
          : Array.from({ length: ROWS }, (_, i) => (
              <li key={i} className="live-job waiting" style={{ "--at": i } as CSSProperties} />
            ))}
      </ol>
      <a className="btn btn-primary" href="/signup">{t.live.start} <Arrow /></a>
    </div>
  );
}

/** A job where it stands in the list: a new one lands in its place, and those under it move down one. */
function Row({ job, at }: { job: LiveJob; at: number }) {
  const now = useNow();
  return (
    <li className="live-job" style={{ "--at": at } as CSSProperties} aria-hidden={at >= ROWS || undefined}>
      <a href="/signup" tabIndex={at >= ROWS ? -1 : undefined}>
        <img src={`/boards/${job.source}.png`} alt="" width="32" height="32" decoding="async" />
        <b>{job.title}</b>
        <span className="live-place">{job.city ?? (job.country && nameOf("country", job.country))}</span>
        <span className="live-board">{job.board}</span>
        <time dateTime={job.at}>{ago(job.at, now)}</time>
      </a>
    </li>
  );
}
