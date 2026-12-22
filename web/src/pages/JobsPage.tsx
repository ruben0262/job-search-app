/** Jobs, the home page: the jobs that match your words, each a tap from a CV and a cover letter written
 * for it with their own AI account, and a tap on one shows all of it. New ones are announced, never
 * pushed in under the reader. Every alert lands here, on `/jobs?job=<id>`. */
import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";

import { AlertsOffer } from "../alerts";
import { DASHBOARD, api, request, type Ready, type Schema } from "../api";
import { useBuild } from "../documents";
import { CompaniesSection, FilterSheet, Finder, FiltersOn, MoreFilters, type Offers, PLUS, ScoreSection, SitesSection,
         SLIDERS, WhereSection, WIDE, folded, narrowed, narrowing, showing } from "../finder";
import { nameOf, said, t } from "../i18n";
import { textsAhead } from "../jobtext";
import { JobView } from "../jobview";
import { keep, keepOnDevice, peek, useKept } from "../kept";
import { type Mark, bookmark, bookmarked, mark as record, send, unsent } from "../marks";
import { LOCKED, Waiting, lacks, openLocked } from "../membership";
import { POLL_MS } from "../notifications";
import { PLACES } from "../places";
import { openDocument } from "../opened";
import { go } from "../route";
import { ago, useNow } from "../time";
import { Banner, Error, Field, useAction } from "../ui";

type Feed = Schema<"Feed">;
type Filters = Schema<"JobFilters">;
type Job = Schema<"FeedJob">;
/** A page of the jobs somebody holds a mark on, and how many there are (`link_routes.marked_jobs`). */
type Listed = Schema<"MarkedJobs">;
type Made = Schema<"JobDocument">;
type Build = ReturnType<typeof useBuild>;

/** The newest of each kind, which is the one a card offers. */
export function latest(documents: Made[]): Partial<Record<Made["kind"], Made>> {
  const found: Partial<Record<Made["kind"], Made>> = {};
  for (const each of documents) found[each.kind] ??= each;
  return found;
}

/** How long a job marked applied or skipped keeps its Undo before it leaves the page. */
const UNDO_MS = 6000;

/** The pictures on a job's own buttons, in each button's colour: out to the site it was posted on, the tick
 * that is Applied's picture, an eye shut on a job not shown again, and the bookmark in a card's corner. The
 * landing page's card has them too. */
export const PICTURES = {
  apply: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13.5 4.5h6v6M19.5 4.5l-8 8M18 13.5v5a1.5 1.5 0 01-1.5 1.5h-11A1.5 1.5 0 014 18.5v-11A1.5 1.5 0 015.5 6h5" /></svg>,
  applied: <svg viewBox="0 0 24 24" aria-hidden="true">{PLACES.find(([key]) => key === "applied")?.[2]}</svg>,
  skip: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM14.5 12a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zM4 4l16 16" /></svg>,
  bookmark: <svg viewBox="0 0 24 24" aria-hidden="true">{PLACES.find(([key]) => key === "bookmarks")?.[2]}</svg>,
};

/** The orders the list comes in, each saying what it goes by (owner, 2026-11-24: "the last two sounds similar but
 * they probably do different things"): their words, the day the job site gives, the moment it reached their
 * list here, which is later for a job a site lists days after posting it or that we read late. */
const ORDERS = (["best", "newest", "arrived"] as const).map((order) => [order, ...t.jobs.orders[order]] as const);

/** The other pictures the job lists use: the sliders on the button that opens the filters, the arrow back of an
 * Undo, the plus of making a document, the tray of its download and the circling arrow of making it again.
 * Applied has them too. */
export const MORE_PICTURES = {
  filters: SLIDERS,
  make: PLUS,
  undo: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14L4.5 9.5 9 5M4.5 9.5H15a4.5 4.5 0 010 9h-3" /></svg>,
  page: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3.5h7l4 4V20a.5.5 0 01-.5.5H7a.5.5 0 01-.5-.5V4a.5.5 0 01.5-.5zM14 3.5v4h4M9.5 12.5h5M9.5 16h5" /></svg>,
  again: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 11-2.2-5.3M19.5 4.5v4.2h-4.2" /></svg>,
};

/** The list as it first opens, kept (`kept.ts`): coming back to Jobs shows it at once. */
/** The filters as this tab last had them (`kept.ts`), over the saved ones the dashboard brought; what an alert
 * copies them from. */
export const FILTERS = "/feed/filters";

/** The feed's question for these filters: each one that is on, by the name `/feed` takes it, those of every list
 * among them (`finder.narrowed`). Its answer is kept under it, so the page comes back drawn at once, whatever
 * they had chosen. */
function asked(filters: Filters, offset = 0): URLSearchParams {
  const { since_hours, sort, made, word = [], min_words, min_fit } = filters;
  const params = narrowed(filters, new URLSearchParams({ offset: `${offset}` }));
  if (since_hours) params.set("since_hours", `${since_hours}`);
  if (sort !== "best") params.set("sort", sort);
  if (made === false) params.set("made", "false");
  for (const each of word) params.append("word", each);
  if (min_words > 1) params.set("min_words", `${min_words}`);
  if (min_fit) params.set("min_fit", `${min_fit}`);
  return params;
}

/** Each filter that narrows the list past their words, as the chip under the search says it, with the change
 * that takes it off: what the button to the filters counts, and "Clear all" takes off together. */
function jobsNarrowing(filters: Filters, offers: Offers, scoring: boolean): [string, Partial<Filters>][] {
  const { made, word = [], min_words: atLeast, min_fit: fit } = filters;
  const on: [string, Partial<Filters>][] = [];
  if (scoring && fit) on.push([t.finder.chipScore(fit), { min_fit: null }]);
  on.push(...narrowing(filters, offers));
  for (const each of word) on.push([each, { word: word.filter((other) => other !== each) }]);
  if (atLeast > 1) on.push([t.jobs.chipWords(atLeast), { min_words: 1 }]);
  if (made === false) on.push([t.jobs.chipNoCv, { made: null }]);
  return on;
}

/** What the filters offer, and none of the jobs, from an answer that has both. */
const offersOf = ({ sources, continents, countries, cities }: Offers): Offers => ({ sources, continents, countries, cities });
const NO_OFFERS: Offers = { sources: [], continents: [], countries: [], cities: [] };

/** The jobs kept under `path` (`kept.ts`), a page of them at first, as cards, with what is done to each: a
 * skipped one and one marked applied show their Undo. What Bookmarks, Add a job and an alert's own list
 * show, Bookmarks with its filters on (`query`). Marks still waiting in this browser are sent before the list is
 * asked for, so a bookmark tapped a moment ago is in it. `total` is how many there are, on this page or not,
 * and `more` the way to the rest. */
export function useJobList(base: string, onChanged: () => void, query = "") {
  const path = query ? `${base}?${query}` : base;
  const { data: listed, set, failed } = useKept<Listed>(path, send);
  const jobs = listed?.jobs ?? null;
  // Their texts, so each opens at once (`jobtext.ts`).
  useEffect(() => textsAhead((jobs ?? []).map((job) => job.id)), [jobs]);
  const [marked, setMarked] = useState<Map<number, Mark>>(new Map());
  // The list as the server has it now: without the ones skipped or applied to here.
  const less = (all: Listed, gone: Map<number, Mark>): Listed => {
    const left = all.jobs.filter((job) => !gone.has(job.id));
    return { jobs: left, total: all.total - (all.jobs.length - left.length) };
  };
  const onMark = (job: Job, kind: Mark, on: boolean) => {
    const next = new Map(marked);
    if (on) next.set(job.id, kind);
    else next.delete(job.id);
    setMarked(next);
    // Gone from the list kept for next time at once; this one keeps its Undo while it is open.
    if (listed) keep(path, less(listed, next));
    void record(job.id, kind, on).then(() => {
      if (kind === "applied") onChanged();
    });
  };
  // The next page starts after the ones the server still lists: a bookmark taken off here has left Bookmarks.
  // One counted out that is still listed only comes a second time, and is dropped.
  const rest = useAction(async () => {
    if (!listed) return;
    await send();
    const still = less(listed, marked).jobs.filter((job) => bookmarked(job) || !job.bookmarked).length;
    const next = await api.get<Listed>(`${base}?${query ? `${query}&` : ""}offset=${still}`);
    const have = new Set(listed.jobs.map((job) => job.id));
    const longer = { total: next.total + listed.jobs.length - less(listed, marked).jobs.length,
                     jobs: [...listed.jobs, ...next.jobs.filter((job) => !have.has(job.id))] };
    set(() => longer);
    keep(path, less(longer, marked));
  });
  const card = (job: Job) => (
    <JobCard key={job.id} job={job} focus={false} fresh={false} onMark={onMark} done={marked.get(job.id)} />
  );
  const more = listed && listed.jobs.length < listed.total ? (
    <>
      <button type="button" className="secondary more" disabled={rest.busy} onClick={() => void rest.run()}>
        {rest.busy ? t.jobs.loadingMore : t.jobs.showMore}
      </button>
      <Error>{rest.error}</Error>
    </>
  ) : null;
  return { jobs, total: listed ? less(listed, marked).total : 0, offers: listed?.offers ?? null, set, failed, card,
           more };
}

export function JobsPage({ dashboard, focus, onChanged, onRead }: {
  dashboard: Ready;
  /** The job an alert's link names, if they arrived from one. */
  focus: number | null;
  /** "I applied" changed the count the dashboard keeps. */
  onChanged: () => void;
  /** The list has its first answer, or could not get one: what waited behind it may go. */
  onRead: () => void;
}) {
  // As they left them, here or on another device (owner, 2026-11-07).
  const [filters, setFilters] = useState<Filters>(() => peek<Filters>(FILTERS) ?? dashboard.job_filters);
  const set = (change: Partial<Filters>) => setFilters((now) => ({ ...now, ...change }));
  const { q: query, since_hours: since } = filters;
  // The filters, open over the page: the list behind them follows each change as it is made.
  const [choosing, setChoosing] = useState(false);
  const cached = peek<Feed>(`/feed?${asked(filters)}`);
  // The places, boards and words their jobs have, from the last answer: counted before any filter, a filtered
  // one still offers them all.
  const [offers, setOffers] = useState<Offers>(cached ? offersOf(cached) : NO_OFFERS);
  const [words, setWords] = useState<Feed["words"]>(cached?.words ?? []);
  const [feed, setFeed] = useState<Feed | null>(cached);
  // The filters the list drawn answers. It fades while another's is read, a filter changed, and not while its own
  // is read again: opened on the one kept, it showed as loading until the counting heading had stopped (owner,
  // 2026-12-16: "i can still see the page loading until the counter is finished").
  const [drawnFor, setDrawnFor] = useState(cached ? `${asked(filters)}` : "");
  const [failed, setFailed] = useState(false);
  // A read under way: a week of jobs takes longer than a day's, so the list says it is coming. From the first
  // drawing, as a read starts when the page opens (`reload`, after the list kept from the last visit is drawn):
  // said only once it began, a job marked in between was undone by its answer, the "Moved to Applied" line with
  // it (the My search walk, under another suite's load, 2026-12-02).
  const [busy, setBusy] = useState(true);
  // Skipped or applied here, by what: still counted in `feed.total`, so the heading subtracts them.
  // A skip and "I applied" each keep an Undo for a moment (owner, 2026-12-04: Skip asked first).
  const [marked, setMarked] = useState<Map<number, Mark>>(new Map());
  const [gone, setGone] = useState<Set<number>>(new Set());
  // How many jobs reached the list since it was read and how long the list is now, and when the one
  // before it was read: what the "new jobs" button says, and which cards it marks new. The one drawn at once
  // from what was kept, on this device since the site last opened among them: what came in since is marked
  // new as the fresh list takes its place.
  const [news, setNews] = useState(0);
  const [seenUntil, setSeenUntil] = useState<string | null>(cached?.as_of ?? null);
  const shown = (id: number) => !gone.has(id);
  // Their plan has match scores and they have documents to compare with: the filter by it is offered.
  const scoring = feed?.match_scores ?? false;
  // Narrowed past their words, each said as a chip under the search that takes it off, and the search itself.
  // The time chosen under "Posted" and the order are how the list is shown, not what is in it, so they stay
  // when the rest is cleared.
  const on = jobsNarrowing(filters, offers, scoring);
  const filtered = query.trim() !== "" || on.length > 0;
  const clear = () => set({ q: "", ...WIDE, made: null, word: [], min_words: 1, min_fit: null });

  // Saved as they change, for the next time Jobs opens: a moment after the last change, and at once on
  // leaving, for another page or by closing the tab (`keepalive`). One that fails is sent again with the
  // next change; this tab keeps them meanwhile.
  const opened = useRef(filters);
  const unsaved = useRef<Filters | null>(null);
  const save = useCallback(() => {
    if (unsaved.current) {
      void request(FILTERS, { method: "PUT", body: unsaved.current, keepalive: true }).catch(() => undefined);
    }
    unsaved.current = null;
  }, []);
  useEffect(() => {
    keep(FILTERS, filters);
    if (filters === opened.current) return;
    unsaved.current = filters;
    const timer = window.setTimeout(save, 400);
    return () => window.clearTimeout(timer);
  }, [filters, save]);
  useEffect(() => {
    addEventListener("pagehide", save);
    return () => {
      removeEventListener("pagehide", save);
      save();
    };
  }, [save]);

  // A page is as long as the server's own page (`FEED_PAGE`): the next one starts where this one ends.
  const read = useCallback(async (offset: number, foundAfter?: string): Promise<Feed> => {
    const params = asked(filters, offset);
    if (foundAfter) {
      // How many there are now and how many are new, and nothing else: no job comes back with it.
      params.set("found_after", foundAfter);
      params.set("counts", "true");
    }
    return api.get<Feed>(`/feed?${params}`);
  }, [filters]);

  // Which read is the newest: an answer to an older one is dropped. Two filters tapped one after the other
  // are two reads under way, and whichever answered last was drawn, the first one's list under the second
  // one's filters when it was the slower.
  const newest = useRef(0);
  const reload = useCallback(() => {
    const mine = ++newest.current;
    setBusy(true);
    // Marks this browser still holds go first, so the answer already leaves them out.
    void send().finally(() => read(0).then((body) => {
      keep(`/feed?${asked(filters)}`, body);
      if (mine !== newest.current) return;
      setOffers(offersOf(body));
      setWords(body.words);
      setFeed(body);
      setDrawnFor(`${asked(filters)}`);
      setMarked(new Map());
      setGone(unsent());
      setNews(0);
      setFailed(false);
      // On this device too, with their account and these filters, while they are still the ones kept (another
      // device's take their place as the site opens: `App.tsx`): what the site opens with next time.
      if (peek(FILTERS) === filters) keepOnDevice([DASHBOARD, FILTERS, `/feed?${asked(filters)}`]);
    }).catch(() => {
      if (mine === newest.current) setFailed(true);
    }).finally(() => {
      if (mine === newest.current) setBusy(false);
      onRead();
    }));
  }, [read, filters, onRead]);

  // Typing does not fire a request per key.
  useEffect(() => {
    const timer = window.setTimeout(reload, query ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [reload, query]);

  // The text of every job on the page, as soon as the page is: a job opens drawn (`jobtext.ts`). After "Show
  // more" too, for the jobs it added.
  useEffect(() => textsAhead((feed?.jobs ?? []).map((job) => job.id)), [feed]);

  // New jobs are counted, not added: the list never moves under somebody reading it.
  const asOf = feed?.as_of;
  useEffect(() => {
    if (!asOf) return;
    const look = () => {
      if (document.visibilityState === "visible") {
        read(0, asOf).then((body) => setNews(body.arrived ?? 0)).catch(() => undefined);
      }
    };
    const timer = window.setInterval(look, POLL_MS);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [asOf, read]);

  const showNew = () => {
    setSeenUntil(asOf ?? null);
    window.scrollTo({ top: 0, behavior: "smooth" });
    reload();
  };

  // Marked jobs have left the server's list, so the next page starts that many earlier, and its
  // total no longer counts them while this one does.
  const more = useAction(async () => {
    if (!feed) return;
    const next = await read(feed.jobs.filter((job) => !marked.has(job.id)).length);
    const have = new Set(feed.jobs.map((job) => job.id));
    setFeed({ ...next, total: next.total + marked.size, as_of: feed.as_of,
              jobs: [...feed.jobs, ...next.jobs.filter((job) => !have.has(job.id))] });
  });

  // Off the page, sent when it can be, and kept until it is: see `marks.ts`. An Undo stops the card
  // leaving.
  const leaving = useRef(new Map<number, number>());
  const onMark = (job: Job, kind: Mark, on: boolean) => {
    setMarked((now) => {
      const next = new Map(now);
      if (on) next.set(job.id, kind);
      else next.delete(job.id);
      return next;
    });
    window.clearTimeout(leaving.current.get(job.id));
    // Off the list kept for next time at once, as `useJobList` does: coming back to Jobs drew the job again,
    // from what was read before it was marked, until a fresh answer came, and with no connection for good.
    const path = `/feed?${asked(filters)}`;
    const before = peek<Feed>(path);
    if (on && before?.jobs.some((each) => each.id === job.id)) {
      keep(path, { ...before, total: before.total - 1, jobs: before.jobs.filter((each) => each.id !== job.id) });
      keepOnDevice([DASHBOARD, FILTERS, path]);
    }
    const leave = () => setGone((now) => new Set([...now, job.id]));
    if (on) leaving.current.set(job.id, window.setTimeout(leave, UNDO_MS));
    void record(job.id, kind, on).then(() => {
      if (kind === "applied") onChanged();
    });
  };

  const total = feed ? feed.total - marked.size : 0;
  // How long the longest-kept jobs stay, once an answer says: "Any time" under "Posted" is all of it. And how
  // old a job is before their plan shows it: a shorter time would be empty, so the server reads it as all
  // of their list (`/feed`), and so does "Posted" here.
  const longest = feed?.shelf_longest_hours ?? Infinity;
  const delay = feed?.delay_hours ?? 0;
  const within = since && since > delay && since < longest ? since : null;
  // Only the times shorter than jobs stay and longer than their plan waits: "Any time" is all of them.
  const times = t.jobs.posted.filter(([, hours]) => hours === null || (hours > delay && hours < longest));
  // The jobs that reached their list since it was read. Not the ones that left meanwhile (owner, 2026-12-05: the
  // button "should not show how many jobs have disappeared").
  const fresh = news;
  // Add a job, or on a plan without it the pop-up that says what it is (owner, 2026-12-22).
  const addJob = () => (lacks("add_job") ? openLocked("add_job") : go("/add"));
  const card = (job: Job, isFocus = false) => (
    <JobCard key={job.id} job={job} focus={isFocus} done={marked.get(job.id)} onMark={onMark}
             fresh={seenUntil !== null && job.described_at !== null && job.described_at > seenUntil} />
  );
  return (
    <>
      <AlertsOffer can={dashboard.areas.includes("alerts")} />
      {dashboard.banners.map((banner) => (
        <Banner key={banner.key} level={banner.level}>
          <span>{said(banner.text)}</span>{" "}
          <button type="button" className="small" onClick={() => go("/alerts")}>{t.jobs.fixIt}</button>
        </Banner>
      ))}

      {fresh > 0 ? (
        <button type="button" className="fresh-jobs" onClick={showNew}>
          {t.jobs.fresh(fresh)}
        </button>
      ) : null}

      {/* "+" when more matched than one read takes in: these are the newest of them. A job found somewhere else
          is brought in from here, the button beside the count (2026-12-04: it was the third of three tabs), on a
          phone a + at the end of the search's row (owner, 2026-12-12). */}
      <div className="page-head">
        <h1>{feed === null ? t.jobs.finding : <Counted total={total} cut={feed.cut} filtered={filtered} />}</h1>
        <div className="row">
          {/* On a plan that waits, how many of their jobs a member sees now, the way to the plans: asked once the
              list has its answer, as it costs a read of their list. */}
          {dashboard.plan !== "member" && dashboard.wait_hours && feed !== null ? <Waiting href="/upgrade" /> : null}
          <button type="button" className="secondary small add-job" onClick={addJob}>
            {t.jobs.addJob}{lacks("add_job") ? LOCKED : null}
          </button>
        </div>
        <p className="lede">{t.jobs.lede}</p>
      </div>

      {/* The search and how far back, at hand; every other filter behind one button, and each one that is on
          said under them as a chip that takes it off (owner, 2026-11-16: "simplify it ... not clunky"). */}
      <Finder query={query} onQuery={(q) => set({ q })} label={t.jobs.search} on={on.length}
              onOpen={() => setChoosing(true)}
              after={<button type="button" className="secondary add-job" aria-label={t.menu.addJob}
                             onClick={addJob}>{PLUS}</button>}>
        {/* "Posted" and the time picked side by side, each as wide as its words ("Megjelenés" is twice "Posted"),
            the browser's own list over the whole of it; every time is laid in the same place and only the one picked
            is seen, so the box is as wide as the longest and does not move as another is picked. The time first:
            where both do not fit, "Posted" is the one that goes (`styles.css`). */}
        <label className="finder-posted">
          <span className="finder-posted-value" aria-hidden="true">
            {times.map(([label, hours]) => (
              <span key={label} className={(hours ?? null) === within ? undefined : "unseen"}>{label}</span>
            ))}
          </span>
          <span className="finder-posted-name">{t.jobs.postedLabel}</span>
          <select aria-label={t.jobs.postedLabel} value={within ?? ""}
                  onChange={(event) => set({ since_hours: event.target.value ? Number(event.target.value) : null })}>
            {times.map(([label, hours]) => <option key={label} value={hours ?? ""}>{label}</option>)}
          </select>
        </label>
      </Finder>
      <FiltersOn on={on} set={set} clear={clear} />
      {choosing ? (
        <JobFilters filters={filters} set={set} clear={clear} on={on.length > 0} scoring={scoring}
                    offers={offers} words={words} onClose={() => setChoosing(false)}
                    showing={showing(busy || !feed, total, feed?.cut)} />
      ) : null}

      {focus !== null && shown(focus) ? (
        <Focused id={focus} card={(job) => card(job, true)} />
      ) : null}

      {failed ? <p className="error">{t.jobs.failed}</p> : null}
      {feed && feed.jobs.length === 0 ? (
        <p className="muted">
          {filtered ? (
            <>
              {t.jobs.noneFiltered}{" "}
              <button type="button" className="secondary small" onClick={clear}>{t.jobs.clearFilters}</button>
            </>
          ) : within ? (
            <>
              {t.jobs.noneIn(within)}{" "}
              <button type="button" className="secondary small" onClick={() => go("/words")}>{t.jobs.addWords}</button>
            </>
          ) : (
            <>
              {t.jobs.none}{" "}
              <button type="button" className="secondary small" onClick={() => go("/words")}>{t.jobs.addWords}</button>
            </>
          )}
        </p>
      ) : null}
      <div className={busy && drawnFor !== `${asked(filters)}` ? "jobs changing" : "jobs"}
           aria-busy={busy || undefined}>
        {feed?.jobs.filter((job) => job.id !== focus && shown(job.id)).map((job) => card(job))}
      </div>
      {feed && feed.jobs.length < feed.total ? (
        <button type="button" className="secondary more" disabled={more.busy} onClick={() => void more.run()}>
          {more.busy ? t.jobs.loadingMore : t.jobs.showMore}
        </button>
      ) : null}
      <Error>{more.error}</Error>
    </>
  );
}

/** How long the count in the heading takes to reach the list's length. */
const COUNT_MS = 700;

/** How many jobs their list has, counted up to fast as the page opens, and to the new number as it changes (owner,
 * 2026-12-15: "an increase of numbers from 0 all the way to however many jobs people have on their page fast"): the
 * list drawn at once from what was kept is read again behind it meanwhile. A part of its own, so each count draws
 * the heading again and none of the cards. At once for somebody who asked for less motion. */
function Counted({ total, cut, filtered }: { total: number; cut: boolean; filtered: boolean }) {
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [shown, setShown] = useState(() => (calm() ? total : 0));
  const now = useRef(shown);
  useEffect(() => {
    const from = now.current;
    const start = performance.now();
    let frame = 0;
    const step = (at: number) => {
      const done = calm() ? 1 : Math.min((at - start) / COUNT_MS, 1);
      // Quick at first, settling on the number.
      now.current = Math.round(from + (total - from) * (1 - (1 - done) ** 3));
      setShown(now.current);
      if (done < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [total]);
  return t.jobs.heading(`${shown}${cut ? "+" : ""}`, shown === 1 && !cut, filtered);
}

/** The Jobs page's filters, over the page: how well a job fits and where it is; folded under "More filters",
 * their words, the employers, the job sites and their CV; and the order. */
function JobFilters({ filters, set, clear, on, scoring, offers, words, showing: back, onClose }: {
  filters: Filters;
  set: (change: Partial<Filters>) => void;
  clear: () => void;
  /** Any filter is on: "Clear all" is offered. */
  on: boolean;
  scoring: boolean;
  offers: Offers;
  words: Feed["words"];
  /** What the button back to the list says: "Show 332 jobs". */
  showing: string;
  onClose: () => void;
}) {
  const { sort: order, made, word: picked = [], min_words: atLeast } = filters;
  const fit = scoring ? filters.min_fit ?? null : null;
  return (
    <FilterSheet on={on} clear={clear} showing={back} onClose={onClose}>
      {/* A plan without match scores sees the filter all the same, locked (owner, 2026-12-22: "idk if for example
          job match score filters are on filters or not"). */}
      {scoring ? <ScoreSection fit={fit} set={(min_fit) => set({ min_fit })} />
        : lacks("match_scores") ? <ScoreSection fit={null} set={() => openLocked("match_scores")} locked /> : null}
      <WhereSection narrow={filters} set={set} offers={offers} />
      <MoreFilters on={folded(filters) + picked.length + (atLeast > 1 ? 1 : 0) + (made === false ? 1 : 0)}>
        {words.length > 1 ? (
          <section className="filter-group">
            <h3>{t.finder.yourWords}</h3>
            <p className="filter-hint">{t.finder.wordsHint}</p>
            <div className="chips" role="group" aria-label={t.jobs.onlyWith}>
              {words.map((each) => {
                const pressed = picked.includes(each.name);
                return (
                  <button key={each.name} type="button" className={pressed ? "chip on" : "chip"} aria-pressed={pressed}
                          onClick={() => set({ word: pressed ? picked.filter((other) => other !== each.name)
                            : [...picked, each.name] })}>
                    {each.name} <span className="count">{each.jobs}</span>
                  </button>
                );
              })}
            </div>
            <Field label={t.jobs.howMany}>
              <select value={atLeast} onChange={(event) => set({ min_words: Number(event.target.value) })}>
                <option value={1}>{t.jobs.anyOne}</option>
                {[2, 3, 4].filter((count) => count <= words.length).map((count) => (
                  <option key={count} value={count}>{t.jobs.atLeast(count)}</option>
                ))}
              </select>
            </Field>
          </section>
        ) : null}
        <CompaniesSection company={filters.company} set={set} />
        <SitesSection narrow={filters} set={set} offers={offers} />
        <section className="filter-group">
          <h3>{t.jobs.yourCv}</h3>
          <label className="pick">
            <input type="checkbox" role="switch" checked={made === false}
                   onChange={() => set({ made: made === false ? null : false })} />
            <span>{t.jobs.noCvYet}</span>
          </label>
        </section>
      </MoreFilters>
      <section className="filter-group">
        <h3>{t.jobs.sortBy}</h3>
        {/* One choice of three, each a row: its mark, then what it is called over what it goes by (owner,
            2026-11-24: "so it looks structured"). */}
        <div className="sort-options" role="radiogroup" aria-label={t.jobs.sortBy}>
          {ORDERS.map(([value, label, hint]) => (
            <button key={value} type="button" role="radio" className="sort-option" aria-checked={order === value}
                    onClick={() => set({ sort: value })}>
              <span className="sort-name">{label}</span>
              <span className="sort-hint">{hint}</span>
            </button>
          ))}
        </div>
      </section>
    </FilterSheet>
  );
}

/** The job an alert pointed at, first and marked. Gone from their list, it says so and still offers
 * the documents: the alert was for a real job, and it may be the one they want to apply to. */
function Focused({ id, card }: { id: number; card: (job: Job) => ReactNode }) {
  const [job, setJob] = useState<Job | null | undefined>(undefined);
  const cv = useBuild(id, "cv");
  const cover = useBuild(id, "cover");
  useEffect(() => {
    setJob(undefined);
    api.get<Feed>(`/feed?job=${id}`).then((body) => setJob(body.jobs[0] ?? null)).catch(() => setJob(null));
  }, [id]);

  if (job === undefined) return null;
  if (job) return card(job);
  return (
    <article className="job-card focus">
      <p>{t.card.gone}</p>
      <div className="job-docs">
        <MakeDocument doc={cv} kind="cv" title={null} />
        <MakeDocument doc={cover} kind="cover" title={null} />
      </div>
    </article>
  );
}

/** Where a job is: its company, its country named plainly, and the rest of the place. */
function Where({ job }: { job: Job }) {
  const now = useNow();
  const country = job.country ? nameOf("country", job.country) : null;
  // "Berlin, Germany" beside "Germany" says it twice.
  const parts = (job.location ?? "").split(",").map((part) => part.trim()).filter(Boolean);
  if (country && parts[parts.length - 1]?.toLowerCase() === country.toLowerCase()) parts.pop();
  const rest = parts.join(", ");
  const remote = job.is_remote && !/remote/i.test(rest) ? t.card.remote : null;
  const age = ago(job.posted_at ?? job.first_seen_at, now);
  const when = age ? (job.posted_at ? t.card.posted : t.card.found)(age) : null;
  return (
    <p className="job-meta">
      {job.company ? <strong className="company">{job.company}</strong> : null}
      {country ? <span className="country">{country}</span> : null}
      {[rest, remote, when].filter(Boolean).join(" · ")}
    </p>
  );
}

export function JobCard({ job, focus, done, fresh, onMark }: {
  job: Job;
  focus: boolean;
  /** Marked applied or skipped here, and still showing its Undo. */
  done?: Mark;
  /** Found since the list before this one was read. */
  fresh: boolean;
  onMark: (job: Job, kind: Mark, on: boolean) => void;
}) {
  const { cv, cover, away, setAway, documents, apply, skip, applied, everything } = useButtons(job, onMark);
  const [open, setOpen] = useState(false);
  // In the card's corner (owner, 2026-11-15), its picture alone (owner, 2026-12-05: "save doesn't need to have the
  // word save next to it nor does it need a container"): tapped, the job is kept under Saved too.
  const [saved, setSaved] = useState(() => bookmarked(job));
  const save = () => {
    setSaved(!saved);
    void bookmark(job.id, !saved);
  };
  // Made before (kept, so a refresh still shows it) or made now: what colours the card's edge, beside its
  // "Download CV", which says it in words.
  const made = new Set(job.documents.map((each) => each.kind));
  if (cv.build?.state === "ready") made.add("cv");
  if (cover.build?.state === "ready") made.add("cover");

  // Marked applied or skipped a moment ago: its line and its Undo.
  if (done) return <Gone title={job.title} done={done} onUndo={() => onMark(job, done, false)} />;

  // The card has two buttons (owner, 2026-12-05: "keeping save or bookmark, apply on ... and skip"): "Apply on
  // …", its one main button, and Skip, apart at the far end. Once the posting is opened, in their place its CV
  // and cover letter, and whether they applied. The whole job, opened here, has all of them (`everything`).
  const foot = away ? (
    <div className="job-actions" role="group" aria-label={t.card.didYouApply}>
      {documents}
      <div className="job-bar">
        <span className="asked-what">{t.card.didYouApply}</span>
        <span className="replies">
          {applied(true)}
          <button type="button" className="secondary small" onClick={() => setAway(false)}>{t.card.notYet}</button>
        </span>
      </div>
    </div>
  ) : (
    <div className="job-actions"><div className="job-bar">{apply}{skip}</div></div>
  );
  // Who, where and when, then what is worth a glance, each in a tag: how well it fits, whether it is new, the
  // pay. A plan without match scores is shown the tag without its number, as a member's but grey (owner,
  // 2026-12-22: "we just don't post the number its just /10 instead", "the same as in member but grey and no
  // score"), which the server never works out for it.
  const hidden = lacks("match_scores");
  const head = (
    <>
      <Where job={job} />
      {job.fit != null || hidden || fresh || job.salary ? (
        <p className="job-tags">
          {job.fit != null ? (
            <span className="tag match" style={{ "--fit": job.fit } as CSSProperties}
                  title={t.card.matchTitle} aria-label={t.card.matchLabel(job.fit)}>
              {t.card.match(job.fit)}
            </span>
          ) : hidden ? (
            <button type="button" className="tag match locked" aria-label={t.card.matchLockedLabel}
                    onClick={() => openLocked("match_scores")}>
              {t.card.matchLocked}
            </button>
          ) : null}
          {fresh ? <span className="tag new">{t.card.new}</span> : null}
          {job.salary ? <span className="tag">{money(job.salary)}</span> : null}
        </p>
      ) : null}
    </>
  );
  // A job somebody added by its link is on the page for that, not for their words.
  const why = job.words.length > 0 && (
    <p className="why">
      {t.card.yourWords}{" "}
      {job.words.map((word) => <span key={word} className="word green">{word}</span>)}
    </p>
  );
  // Anywhere on the card but its buttons and links opens the whole job; a click in a box it opened
  // is that box's own.
  const opener = (event: MouseEvent) => {
    if (!(event.target as HTMLElement).closest("a, button, input, select, label, dialog")) setOpen(true);
  };
  return (
    <article onClick={opener} onPointerEnter={() => textsAhead([job.id])}
             className={["job-card", focus && "focus", made.has("cv") && "made-cv", made.has("cover") && "made-cover"]
               .filter(Boolean).join(" ")}>
      <button type="button" className={saved ? "bookmark on" : "bookmark"} aria-pressed={saved} onClick={save}
              aria-label={saved ? t.card.unsave : t.card.save} title={saved ? t.card.savedTitle : t.card.save}>
        {PICTURES.bookmark}
      </button>
      <h3>
        <button type="button" className="title" onClick={() => setOpen(true)}>{job.title}</button>
      </h3>
      {head}
      {why}
      {foot}
      {open ? (
        <JobView id={job.id} title={job.title} onClose={() => setOpen(false)}>
          {head}
          {why}
          {everything}
        </JobView>
      ) : null}
    </article>
  );
}

/** A job's buttons, on its card and opened, on Jobs and on the map alike (owner, 2026-12-07: "the same buttons on
 * the map when we click a job ... as on the job page"): its CV and cover letter, "Apply on …", "I applied" and
 * Skip, and `everything`, all of them as the whole job opened shows them. */
export function useButtons<J extends Pick<Job, "id" | "title" | "url" | "apply_on" | "documents">>(
  job: J, onMark: (job: J, kind: Mark, on: boolean) => void) {
  // Held here, so the card and its open view are one build each: made in one, ready in both.
  const cv = useBuild(job.id, "cv");
  const cover = useBuild(job.id, "cover");
  // Its posting opened to apply there: the card turns to what applying takes (owner, 2026-12-05: "after we click
  // on the apply on ... offer to make the cv or cover and mark it as applied"), so nobody has to remember to find
  // "I applied".
  const [away, setAway] = useState(false);
  // For everyone (owner, 2026-11-10): pressed without what a document needs, a toast says what.
  const existing = latest(job.documents);
  const documents = (
    <div className="job-docs">
      <MakeDocument doc={cv} kind="cv" title={job.title} existing={existing.cv} />
      <MakeDocument doc={cover} kind="cover" title={job.title} existing={existing.cover} />
    </div>
  );
  // Nobody applies here: the job opens where it was posted, and they apply there, then say so here (owner,
  // 2026-11-06).
  const apply = (
    <a className="button small apply" href={job.url} target="_blank" rel="noreferrer" onClick={() => setAway(true)}>
      {t.card.applyOn(job.apply_on)}{PICTURES.apply}
    </a>
  );
  const skip = (
    <button type="button" className="bar-action skip" onClick={() => onMark(job, "hidden", true)}>
      {PICTURES.skip}{t.card.skip}
    </button>
  );
  const applied = (main: boolean) => (
    <button type="button" className={main ? "small" : "secondary small"} onClick={() => onMark(job, "applied", true)}>
      {PICTURES.applied}{t.card.iApplied}
    </button>
  );
  const everything = (
    <div className="job-actions">{documents}<div className="job-bar">{apply}{applied(false)}{skip}</div></div>
  );
  return { cv, cover, away, setAway, documents, apply, skip, applied, everything };
}

/** A job marked applied or skipped a moment ago: said in a line, with an Undo that is a button like any other
 * (owner, 2026-11-16: "when we undo its a writing or a hyperlink"). A skip asked "Skip this job?" first, until the
 * owner chose the Undo (2026-12-04): one box less, and a wrong tap is taken back the same way. */
export function Gone({ title, done, onUndo }: { title: string; done: Mark; onUndo: () => void }) {
  return (
    <article className={done === "applied" ? "job-card gone" : "job-card gone skipped"}>
      <span className="gone-mark">{done === "applied" ? PICTURES.applied : PICTURES.skip}</span>
      <p><strong>{done === "applied" ? t.card.movedToApplied : t.card.skipped}:</strong> {title}</p>
      <button type="button" className="secondary small undo" onClick={onUndo}>
        {MORE_PICTURES.undo}{t.common.undo}
      </button>
    </article>
  );
}

/** One document for one job, a small button of its name (owner, 2026-12-05: "without download word ... same with
 * make again symbol ... making a cv or cover in a simply manner"): a plus to make it, the words while it is made,
 * then the document itself in its colour (the card's edge says the same), opened over the page to be read, changed
 * and downloaded (owner, 2026-12-09: "view and edit ... before they download it"; `docview.tsx`), with the circling
 * arrow that makes it again joined to it. Each named in full for a screen reader and in its hint. One made before
 * and kept opens straight away. On Jobs and on Applied alike. */
export function MakeDocument({ doc, kind, title, existing }: {
  doc: Build;
  kind: "cv" | "cover";
  /** The job's, which the opened document is named by. */
  title: string | null;
  existing?: Made;
}) {
  const { build, making, start, error } = doc;
  const label = t.card.label[kind];
  const ready = build?.state === "ready" ? build : null;
  if (ready || (!build && existing)) {
    return (
      <span className={`make made ${kind}`}>
        <button type="button" className="secondary small open" aria-label={t.card.open[kind]} title={t.card.open[kind]}
                onClick={() => openDocument({ id: ready?.id ?? existing!.id, kind, title })}>
          {MORE_PICTURES.page}{label}
        </button>
        {build?.saved === false ? (
          <span className="small muted">
            {t.card.notKept}{" "}
            <button type="button" className="secondary small" onClick={() => go("/documents")}>{t.card.makeRoom}</button>
          </span>
        ) : (
          <button type="button" className="secondary small again" aria-label={t.card.makeAgain[kind]}
                  title={t.card.makeAgain[kind]} onClick={() => void start()}>
            {MORE_PICTURES.again}
          </button>
        )}
      </span>
    );
  }
  // Locked on a plan without documents: tapped, the pop-up, and nothing is asked of the server.
  if (lacks(kind === "cv" ? "cvs" : "covers")) {
    return (
      <span className="make">
        <button type="button" className="secondary small to-make locked" aria-label={t.card.make[kind]}
                title={t.card.make[kind]} onClick={() => openLocked("cvs")}>
          {LOCKED}{label}
        </button>
      </span>
    );
  }
  return (
    <span className="make">
      {making ? (
        <button type="button" disabled className="secondary small making">{t.card.making[kind]}</button>
      ) : (
        <button type="button" className="secondary small to-make" aria-label={t.card.make[kind]}
                title={t.card.make[kind]} onClick={() => void start()}>
          {MORE_PICTURES.make}{label}
        </button>
      )}
      <Error>{error}</Error>
    </span>
  );
}

/** "€60–80k a year", "60–80 ezer €/év": as the language the page is read in writes it. */
const money = ({ min, max, currency, period }: NonNullable<Job["salary"]>) => t.card.salary(min, max, currency, period);
