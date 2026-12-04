/** Jobs, the home page: the jobs that match your words, each a tap from a CV and a cover letter written
 * for it with their own AI account, and a tap on one shows all of it. New ones are announced, never
 * pushed in under the reader. Every alert lands here, on `/jobs?job=<id>`. */
import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties, MouseEvent, ReactNode } from "react";

import { AlertsOffer } from "../alerts";
import { api, request, type Ready, type Schema } from "../api";
import { useBuild } from "../documents";
import { FilterSheet, Finder, FiltersOn, type Offers, SitesSection, SLIDERS, WhereSection, WIDE, narrowed, narrowing,
         showing } from "../finder";
import { textsAhead } from "../jobtext";
import { JobView } from "../jobview";
import { keep, peek, useKept } from "../kept";
import { type Mark, bookmark, bookmarked, mark as record, send, unsent } from "../marks";
import { POLL_MS } from "../notifications";
import { PLACES } from "../places";
import { go } from "../route";
import { ago, span, useNow } from "../time";
import { Banner, Error, Field, Prompt, useAction } from "../ui";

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

/** How long a job marked applied keeps its Undo before it leaves the page. */
const UNDO_MS = 6000;

/** "Posted": hours back, as the server's `since_hours` takes them. */
const POSTED: [string, number | null][] = [["Any time", null], ["Last 24 hours", 24], ["Last 3 days", 72],
                                           ["Last week", 168], ["Last 2 weeks", 336]];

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
const ORDERS = [
  ["best", "Most of your words", "The jobs with the most of your words come first."],
  ["newest", "Newest on the job site", "By the day the job site says it was posted."],
  ["arrived", "Newest to your list", "By when the job reached your list here, even if the site posted it days ago."],
] as const;

/** The other pictures the job lists use: the sliders on the button that opens the filters, the arrow back of an
 * Undo, the tray of a download and the circling arrow of "Make it again". Applied has them too. */
export const MORE_PICTURES = {
  filters: SLIDERS,
  undo: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14L4.5 9.5 9 5M4.5 9.5H15a4.5 4.5 0 010 9h-3" /></svg>,
  download: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19.5h14" /></svg>,
  again: <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 11-2.2-5.3M19.5 4.5v4.2h-4.2" /></svg>,
};

/** A country's name from its code, as the browser knows it in English. */
const REGIONS = new Intl.DisplayNames(["en"], { type: "region" });

/** The list as it first opens, kept (`kept.ts`): coming back to Jobs shows it at once. */
/** The filters as this tab last had them (`kept.ts`), over the saved ones the dashboard brought. */
const FILTERS = "/feed/filters";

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

/** The scores the match filter offers, each "this or more": below 5 is not a fit worth asking for. */
const FIT_STEPS = [5, 6, 7, 8, 9];

/** Each filter that narrows the list past their words, as the chip under the search says it, with the change
 * that takes it off: what the button to the filters counts, and "Clear all" takes off together. */
function jobsNarrowing(filters: Filters, offers: Offers, scoring: boolean): [string, Partial<Filters>][] {
  const { made, word = [], min_words: atLeast, min_fit: fit } = filters;
  const on: [string, Partial<Filters>][] = [];
  if (scoring && fit) on.push([`Match ${fit}+`, { min_fit: null }]);
  on.push(...narrowing(filters, offers));
  for (const each of word) on.push([each, { word: word.filter((other) => other !== each) }]);
  if (atLeast > 1) on.push([`${atLeast}+ of your words`, { min_words: 1 }]);
  if (made === false) on.push(["No CV yet", { made: null }]);
  return on;
}

/** What the filters offer, and none of the jobs, from an answer that has both. */
const offersOf = ({ sources, continents, countries, cities }: Offers): Offers => ({ sources, continents, countries, cities });
const NO_OFFERS: Offers = { sources: [], continents: [], countries: [], cities: [] };

/** The jobs kept under `path` (`kept.ts`), a page of them at first, as cards, with what is done to each: a
 * skipped one is gone, one marked applied shows its Undo. What Bookmarks, Add a job and an alert's own list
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
  const card = (job: Job) => marked.get(job.id) === "hidden" ? null : (
    <JobCard key={job.id} job={job} focus={false} fresh={false} onMark={onMark}
             done={marked.get(job.id) === "applied" ? "applied" : undefined} />
  );
  const more = listed && listed.jobs.length < listed.total ? (
    <>
      <button type="button" className="secondary more" disabled={rest.busy} onClick={() => void rest.run()}>
        {rest.busy ? "Loading more…" : "Show more jobs"}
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
  /** "Mark as applied" changed the count the dashboard keeps. */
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
  const [failed, setFailed] = useState(false);
  // A read under way: a week of jobs takes longer than a day's, so the list says it is coming. From the first
  // drawing, as a read starts when the page opens (`reload`, after the list kept from the last visit is drawn):
  // said only once it began, a job marked in between was undone by its answer, the "Moved to Applied" line with
  // it (the My search walk, under another suite's load, 2026-12-02).
  const [busy, setBusy] = useState(true);
  // Skipped or applied here, by what: still counted in `feed.total`, so the heading subtracts them.
  // A skip, asked about first, is gone at once; "Mark as applied" keeps an Undo for a moment.
  const [marked, setMarked] = useState<Map<number, Mark>>(new Map());
  const [gone, setGone] = useState<Set<number>>(new Set());
  // How many jobs reached the list since it was read and how long the list is now, and when the one
  // before it was read: what the "new jobs" button says, and which cards it marks new.
  const [news, setNews] = useState({ arrived: 0, total: 0 });
  const [seenUntil, setSeenUntil] = useState<string | null>(null);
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
      setMarked(new Map());
      setGone(unsent());
      setNews({ arrived: 0, total: 0 });
      setFailed(false);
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
        read(0, asOf).then((body) => setNews({ arrived: body.arrived ?? 0, total: body.total })).catch(() => undefined);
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
    }
    const leave = () => setGone((now) => new Set([...now, job.id]));
    if (on && kind === "hidden") leave();
    else if (on) leaving.current.set(job.id, window.setTimeout(leave, UNDO_MS));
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
  // What "Posted" is set to, in a sentence: "the last 24 hours".
  const posted = within
    ? (POSTED.find(([, hours]) => hours === within)?.[0] ?? `Last ${span(within)}`).toLowerCase() : null;
  // The new ones, and the older ones that left meanwhile, past their shelf life: the list a refresh brings
  // is this one, plus the first, less the second.
  const fresh = news.arrived;
  const left = Math.max(0, total + fresh - news.total);
  const card = (job: Job, isFocus = false) => (
    <JobCard key={job.id} job={job} focus={isFocus} done={marked.get(job.id)} onMark={onMark}
             fresh={seenUntil !== null && job.described_at !== null && job.described_at > seenUntil} />
  );
  return (
    <>
      <AlertsOffer can={dashboard.areas.includes("alerts")} />
      {dashboard.banners.map((banner) => (
        <Banner key={banner.key} level={banner.level}>
          <span>{banner.text}</span>{" "}
          <button type="button" className="small" onClick={() => go("/alerts")}>Fix it in Alerts</button>
        </Banner>
      ))}

      {fresh > 0 ? (
        <button type="button" className="fresh-jobs" onClick={showNew}>
          {fresh} new {fresh === 1 ? "job" : "jobs"}
          {left ? ` · ${left} older ${left === 1 ? "one" : "ones"} gone` : ""} · Show {fresh === 1 ? "it" : "them"}
        </button>
      ) : null}

      {/* "+" when more matched than one read takes in: these are the newest of them. A job found somewhere else
          is brought in from here, the button beside the count (2026-12-04: it was the third of three tabs). */}
      <div className="page-head">
        <h1>
          {feed === null
            ? "Finding your jobs…"
            : `${total}${feed.cut ? "+" : ""} ${total === 1 && !feed.cut ? "job matches" : "jobs match"} your ${
              filtered ? "search" : "words"}`}
        </h1>
        <button type="button" className="secondary small" onClick={() => go("/add")}>+ Add a job</button>
      </div>
      {/* How long a job stays here, as Admin sets it: a job leaving is then no surprise (owner, 2026-11-06). */}
      {feed ? (
        <p className="small muted">
          {delay ? `You see new jobs after ${span(delay)}. ` : ""}Jobs stay here for {span(feed.shelf_hours)}
          {feed.shelf_longest_hours > feed.shelf_hours
            ? `, or ${span(feed.shelf_longest_hours)} from slower boards` : ""}.
          {feed.cut ? " More match your words than the page reads at once, so these are the newest." : ""}
        </p>
      ) : null}

      {/* The search and how far back, at hand; every other filter behind one button, and each one that is on
          said under them as a chip that takes it off (owner, 2026-11-16: "simplify it ... not clunky"). */}
      <Finder query={query} onQuery={(q) => set({ q })} label="Search your jobs" on={on.length}
              onOpen={() => setChoosing(true)}>
        <label className="finder-posted">
          <span>Posted</span>
          {/* Only the times shorter than jobs stay and longer than their plan waits: "Any time" is all of them. */}
          <select aria-label="Posted" value={within ?? ""}
                  onChange={(event) => set({ since_hours: event.target.value ? Number(event.target.value) : null })}>
            {POSTED.filter(([, hours]) => hours === null || (hours > delay && hours < longest)).map(([label, hours]) => (
              <option key={label} value={hours ?? ""}>{label}</option>
            ))}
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

      {failed ? <p className="error">Your jobs did not load. Refresh the page to try again.</p> : null}
      {feed && feed.jobs.length === 0 ? (
        <p className="muted">
          {filtered ? (
            <>
              Nothing matches these filters.{" "}
              <button type="button" className="secondary small" onClick={clear}>Clear filters</button>
            </>
          ) : posted ? (
            <>
              Nothing from the {posted} matches your words yet. Choose a longer time under “Posted”, or add more
              words.{" "}
              <button type="button" className="secondary small" onClick={() => go("/words")}>Add words</button>
            </>
          ) : (
            <>
              No jobs match your words yet. New jobs come in all day, or add more words.{" "}
              <button type="button" className="secondary small" onClick={() => go("/words")}>Add words</button>
            </>
          )}
        </p>
      ) : null}
      <div className="jobs" aria-busy={busy || undefined}>
        {feed?.jobs.filter((job) => job.id !== focus && shown(job.id)).map((job) => card(job))}
      </div>
      {feed && feed.jobs.length < feed.total ? (
        <button type="button" className="secondary more" disabled={more.busy} onClick={() => void more.run()}>
          {more.busy ? "Loading more…" : "Show more jobs"}
        </button>
      ) : null}
      <Error>{more.error}</Error>
    </>
  );
}

/** The Jobs page's filters, over the page: how well a job fits, where it is, their words, the job sites, their
 * CV, and the order. */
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
      {/* Numbers, not words (owner, 2026-11-16: "a score or above it"), each in its colour on the cards' line
          from red to green, the one picked filled. */}
      {scoring ? (
        <section className="filter-group">
          <h3>Match score</h3>
          <p className="filter-hint">How well a job fits your CV, out of 10. Pick the lowest you want to see.</p>
          <div className="score-steps" role="group" aria-label="Match score">
            {[null, ...FIT_STEPS].map((at) => (
              <button key={at ?? "any"} type="button" aria-pressed={fit === at}
                      aria-label={at === null ? "Any match score" : `Match score ${at} or more`}
                      className={`chip score-step${at === null ? " any" : ""}${fit === at ? " on" : ""}`}
                      style={at === null ? undefined : { "--fit": at } as CSSProperties}
                      onClick={() => set({ min_fit: at })}>
                {at === null ? "Any" : `${at}+`}
              </button>
            ))}
          </div>
        </section>
      ) : null}
      <WhereSection narrow={filters} set={set} offers={offers} />
      {words.length > 1 ? (
        <section className="filter-group">
          <h3>Your words</h3>
          <p className="filter-hint">Show only the jobs that have the words you tap.</p>
          <div className="chips" role="group" aria-label="Only jobs with">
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
          <Field label="How many of your words a job needs">
            <select value={atLeast} onChange={(event) => set({ min_words: Number(event.target.value) })}>
              <option value={1}>Any one of them</option>
              {[2, 3, 4].filter((count) => count <= words.length).map((count) => (
                <option key={count} value={count}>At least {count}</option>
              ))}
            </select>
          </Field>
        </section>
      ) : null}
      <SitesSection narrow={filters} set={set} offers={offers} />
      <section className="filter-group">
        <h3>Your CV</h3>
        <label className="pick">
          <input type="checkbox" role="switch" checked={made === false}
                 onChange={() => set({ made: made === false ? null : false })} />
          <span>Only jobs you have no CV for yet</span>
        </label>
      </section>
      <section className="filter-group">
        <h3>Sort by</h3>
        {/* One choice of three, each a row: its mark, then what it is called over what it goes by (owner,
            2026-11-24: "so it looks structured"). */}
        <div className="sort-options" role="radiogroup" aria-label="Sort by">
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
      <p>This job is not in your list any more. You may have skipped it or applied, or it is too old.</p>
      <div className="job-docs">
        <MakeDocument doc={cv} kind="cv" />
        <MakeDocument doc={cover} kind="cover" />
      </div>
    </article>
  );
}

/** Where a job is: its company, its country named plainly, and the rest of the place. */
function Where({ job }: { job: Job }) {
  const now = useNow();
  let country: string | null = null;
  try {
    country = job.country ? REGIONS.of(job.country) ?? null : null;
  } catch {
    // A code the browser does not know: the place still says it.
  }
  // "Berlin, Germany" beside "Germany" says it twice.
  const parts = (job.location ?? "").split(",").map((part) => part.trim()).filter(Boolean);
  if (country && parts[parts.length - 1]?.toLowerCase() === country.toLowerCase()) parts.pop();
  const rest = parts.join(", ");
  const remote = job.is_remote && !/remote/i.test(rest) ? "Remote" : null;
  const age = ago(job.posted_at ?? job.first_seen_at, now);
  const when = age ? `${job.posted_at ? "Posted" : "Found"} ${age}` : null;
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
  /** Marked applied here, and still showing its Undo. */
  done?: Mark;
  /** Found since the list before this one was read. */
  fresh: boolean;
  onMark: (job: Job, kind: Mark, on: boolean) => void;
}) {
  // Held here, so the card and its open view are one build each: made in one, ready in both.
  const cv = useBuild(job.id, "cv");
  const cover = useBuild(job.id, "cover");
  const [open, setOpen] = useState(false);
  // A Skip asks first: a job skipped is never shown again (owner, 2026-11-02).
  const [skipping, setSkipping] = useState(false);
  // Its posting opened to apply there: back here, the card asks whether they did (2026-12-04), so nobody has to
  // remember to find "Mark as applied".
  const [away, setAway] = useState(false);
  // A little mark in the card's corner (owner, 2026-11-15): tapped on, the job is under Bookmarks too.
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

  // Marked applied a moment ago: said in a line, with an Undo that is a button like any other (owner,
  // 2026-11-16: "when we undo its a writing or a hyperlink").
  if (done) {
    return (
      <article className="job-card gone">
        <span className="gone-mark">{PICTURES.applied}</span>
        <p><strong>Moved to Applied:</strong> {job.title}</p>
        <button type="button" className="secondary small undo" onClick={() => onMark(job, done, false)}>
          {MORE_PICTURES.undo}Undo
        </button>
      </article>
    );
  }

  // For everyone (owner, 2026-11-10): pressed without what a document needs, a toast says what.
  const existing = latest(job.documents);
  const documents = (
    <div className="job-docs">
      <MakeDocument doc={cv} kind="cv" existing={existing.cv} />
      <MakeDocument doc={cover} kind="cover" existing={existing.cover} />
    </div>
  );
  // Nobody applies here: the job opens where it was posted, and they apply there, then say so here
  // (owner, 2026-11-06). In that order along the card's foot, each its picture and its words, quieter than the
  // documents above them, and Skip, the way out, apart at the far end (owner, 2026-11-16: what every button
  // does is read off it "just by scrolling through"). Once the posting is opened, the question in their place.
  const marks = away ? (
    <div className="job-bar asked" role="group" aria-label="Did you apply?">
      <span className="asked-what">Did you apply?</span>
      <button type="button" className="small" onClick={() => onMark(job, "applied", true)}>
        {PICTURES.applied}Yes, I applied
      </button>
      <button type="button" className="secondary small" onClick={() => setAway(false)}>Not yet</button>
    </div>
  ) : (
    <div className="job-bar">
      <a className="bar-action apply" href={job.url} target="_blank" rel="noreferrer" onClick={() => setAway(true)}>
        Apply on {job.apply_on}{PICTURES.apply}
      </a>
      <button type="button" className="bar-action" onClick={() => onMark(job, "applied", true)}>
        {PICTURES.applied}Mark as applied
      </button>
      <button type="button" className="bar-action skip" onClick={() => setSkipping(true)}>
        {PICTURES.skip}Skip
      </button>
    </div>
  );
  // Who, where and when, then what is worth a glance, each in a tag: how well it fits, whether it is new, the
  // pay.
  const head = (
    <>
      <Where job={job} />
      {job.fit != null || fresh || job.salary ? (
        <p className="job-tags">
          {job.fit != null ? (
            <span className="tag match" style={{ "--fit": job.fit } as CSSProperties}
                  title="How well this job fits your CV, cover letter and About you, from 1 to 10"
                  aria-label={`Match score: ${job.fit} out of 10`}>
              Match {job.fit}/10
            </span>
          ) : null}
          {fresh ? <span className="tag new">New</span> : null}
          {job.salary ? <span className="tag">{money(job.salary)}</span> : null}
        </p>
      ) : null}
    </>
  );
  // A job somebody added by its link is on the page for that, not for their words.
  const why = job.words.length > 0 && (
    <p className="why">
      Your words:{" "}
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
              aria-label={saved ? "Remove bookmark" : "Bookmark this job"}>
        {PICTURES.bookmark}
      </button>
      <h3>
        <button type="button" className="title" onClick={() => setOpen(true)}>{job.title}</button>
      </h3>
      {head}
      {why}
      {documents}
      {marks}
      {open ? (
        <JobView id={job.id} title={job.title} onClose={() => setOpen(false)}>
          {head}
          {why}
          {documents}
          {marks}
        </JobView>
      ) : null}
      {skipping ? (
        <Prompt title="Skip this job?" onClose={() => setSkipping(false)}>
          <p className="small muted"><strong>{job.title}</strong> leaves your list and is not shown to you again.</p>
          <div className="row">
            <button type="button" autoFocus onClick={() => onMark(job, "hidden", true)}>Skip it</button>
            <button type="button" className="secondary" onClick={() => setSkipping(false)}>Keep it</button>
          </div>
        </Prompt>
      ) : null}
    </article>
  );
}

/** One document for one job: a button, then the words while it is made, then the download — and
 * the download straight away for one made before and kept. On Jobs and on Applied alike. */
export function MakeDocument({ doc, kind, existing }: { doc: Build; kind: "cv" | "cover"; existing?: Made }) {
  const { build, making, start, error } = doc;
  const name = kind === "cv" ? "CV" : "cover letter";
  const ready = build?.state === "ready" && build.download_url ? build.download_url : null;
  // The CV is the one most people need, so the cover letter is the quieter of the two, made or not.
  if (ready || (!build && existing)) {
    return (
      <span className="make">
        <a className={kind === "cover" ? "button secondary" : "button"} href={ready ?? existing!.download_url} download>
          {MORE_PICTURES.download}Download {name}
        </a>
        {build?.saved === false ? (
          <span className="small muted">
            Not kept: your storage is full.{" "}
            <button type="button" className="secondary small" onClick={() => go("/documents")}>Make room</button>
          </span>
        ) : (
          <button type="button" className="again" onClick={() => void start()}>{MORE_PICTURES.again}Make it again</button>
        )}
      </span>
    );
  }
  return (
    <span className="make">
      <button type="button" disabled={making} onClick={() => void start()}
              className={[making && "making", kind === "cover" && "secondary"].filter(Boolean).join(" ")}>
        {making ? `Making your ${name}…` : `Make my ${name}`}
      </button>
      <Error>{error}</Error>
    </span>
  );
}

/** "€60–80k a year". */
function money(salary: NonNullable<Job["salary"]>): string {
  const symbol = { EUR: "€", USD: "$", GBP: "£" }[salary.currency] ?? `${salary.currency} `;
  const short = (value: number) => (value >= 10_000 ? `${Math.round(value / 1000)}k` : `${value}`);
  const range = salary.max !== salary.min ? `${short(salary.min)}–${short(salary.max)}` : short(salary.min);
  const period = { year: " a year", month: " a month", day: " a day", hour: " an hour" }[salary.period] ?? "";
  return `${symbol}${range}${period}`;
}
