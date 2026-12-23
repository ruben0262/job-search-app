/** The app on a phone, on the landing page, going through a day's use by itself in the order anybody uses it
 * (owner, 2026-12-23: "the jobs page, scrolling through it, finding jobs, making cv or cover, tracking jobs, using the
 * match score filters ... saved tab, applied ... in a normal order, and in a fun way where people can follow the
 * actions done on the screen"): new jobs posted minutes ago, scrolled through; the match score filter; one saved;
 * one applied to, its CV made first; Saved; and Applied, where it moves along its track. Each step is said under the
 * phone and touched where it taps. The app's own classes and pictures as its Jobs page is now, with less on it
 * ("there are a lot of things on the phone screen and it might overwhelm users"), on a screen shaped as a phone's.
 * Only looked at (`inert`): nothing in it takes a tap. Still, on its first step, for reduced motion. Made-up jobs,
 * as every example on the landing page is. And the alerts beside it. */
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";

import { ScoreSection } from "../finder";
import { t } from "../i18n";
import { Track } from "../pages/AppliedPage";
import { MORE_PICTURES, PICTURES } from "../pages/JobsPage";
import { PERSON, PLACES, TABS } from "../places";
import { Mark } from "../wheel";

const JOBS = t.demo.jobs;
const CV = t.demo.cv;
const LETTERS = CV.reduce((sum, [, text]) => sum + text.length, 0);
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** What the phone shows. The tour moves it on a step at a time, and goes round from `START` again. */
type Shown = {
  /** Which step is said under the phone (`t.demo.steps`). */
  step: number;
  page: "jobs" | "bookmarks" | "applied";
  /** The filters open, and the match score asked for. */
  sheet: boolean;
  min: number | null;
  /** The second job saved; the first opened to apply, its CV written to `written` letters (-1: not begun), and
   * marked applied; on Applied, how far it got. */
  saved: boolean;
  away: boolean;
  written: number;
  applied: boolean;
  reached: number;
};
const START: Shown = { step: 0, page: "jobs", sheet: false, min: null, saved: false, away: false, written: -1,
                       applied: false, reached: 0 };

export function Phone() {
  const screen = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(START);
  const [touch, setTouch] = useState<{ x: number; y: number; n: number } | null>(null);
  useEffect(() => {
    const phone = screen.current;
    if (!phone || still()) return;
    const set = (change: Partial<Shown>) => setShown((now) => ({ ...now, ...change }));
    const timers: number[] = [];
    let stopped = false;
    let visible = false;
    let wake: (() => void) | null = null;
    const seen = new IntersectionObserver(([entry]) => {
      visible = Boolean(entry?.isIntersecting);
      if (visible) wake?.();
    }, { threshold: 0.5 });
    seen.observe(phone);
    // A moment, and then the phone in sight: nothing moves where nobody is looking.
    const wait = async (ms: number) => {
      await new Promise<void>((done) => timers.push(window.setTimeout(done, ms)));
      while (!visible && !stopped) await new Promise<void>((done) => { wake = done; });
    };
    const frame = () => new Promise<void>((done) => requestAnimationFrame(() => done()));
    // The phone's page scrolled, never the window.
    const scroll = (top: number) => body.current?.scrollTo({ top, behavior: "smooth" });
    // A touch where the tap lands, the page first brought round to what it taps if that is out of sight.
    const tap = async (selector: string) => {
      const target = phone.querySelector<HTMLElement>(selector);
      const page = body.current;
      if (stopped || !target || !page) return;
      const shows = page.getBoundingClientRect();
      const box = target.getBoundingClientRect();
      if (page.contains(target) && (box.top < shows.top + 40 || box.bottom > shows.bottom - 100)) {
        scroll(page.scrollTop + box.top - shows.top - 120);
        await wait(550);
      }
      const outer = phone.getBoundingClientRect();
      const now = target.getBoundingClientRect();
      setTouch((last) => ({ x: now.left - outer.left + now.width / 2, y: now.top - outer.top + now.height / 2,
                            n: (last?.n ?? 0) + 1 }));
      await wait(420);
    };
    const go = (page: Shown["page"]) => {
      set({ page });
      body.current?.scrollTo({ top: 0 });
    };
    void (async () => {
      while (!stopped) {
        setShown(START);
        body.current?.scrollTo({ top: 0 });
        // New jobs, posted minutes ago, scrolled through.
        await wait(2200);
        scroll(260);
        await wait(1500);
        scroll(0);
        await wait(1000);
        // Only the best fits: the 6 out of 10 goes.
        set({ step: 1 });
        await tap(".phone .finder-open");
        set({ sheet: true });
        await wait(900);
        await tap(".phone-sheet .score-step:nth-child(4)");
        set({ min: 7 });
        await wait(700);
        set({ sheet: false });
        await wait(1800);
        set({ step: 2 });
        await tap('[data-job="1"] .bookmark');
        set({ saved: true });
        await wait(1300);
        // Apply opens the posting where it was posted; back here, its CV, written while you watch.
        set({ step: 3 });
        await tap('[data-job="0"] .apply');
        set({ away: true });
        await wait(1000);
        await tap('[data-job="0"] .to-make');
        for (let letters = 0; letters < LETTERS && !stopped; letters += 5) {
          set({ written: letters });
          await frame();
        }
        set({ written: LETTERS });
        await wait(1400);
        set({ step: 4 });
        await tap('[data-job="0"] .i-applied');
        set({ applied: true });
        await wait(1800);
        set({ step: 5 });
        await tap('.phone-tabs [data-tab="bookmarks"]');
        go("bookmarks");
        await wait(2400);
        // Heard back: it moves along its track.
        set({ step: 6 });
        await tap('.phone-tabs [data-tab="applied"]');
        go("applied");
        await wait(1400);
        await tap(".phone .progress li.next .dot");
        set({ reached: 1 });
        await wait(2800);
        await tap('.phone-tabs [data-tab="jobs"]');
      }
    })();
    return () => {
      stopped = true;
      timers.forEach(clearTimeout);
      seen.disconnect();
    };
  }, []);

  const { step, page, sheet, min } = shown;
  const jobs = JOBS.map((job, at) => ({ job, at })).filter(({ job }) => min === null || job[4] >= min);
  return (
    <figure className="phone" data-reveal aria-label={t.demo.phone}>
      {/* Made-up jobs: never quoted in a search result as if they were real (`data-nosnippet`). */}
      <div className="phone-screen" ref={screen} data-nosnippet inert>
        <div className="phone-body" ref={body}>
          <div key={page} className="phone-page">
            {page === "applied" ? <AppliedScreen reached={shown.reached} /> : page === "bookmarks" ? (
              <>
                <p className="phone-title">{t.saved.count(1)}</p>
                <Card at={1} shown={{ ...shown, away: false, applied: false }} />
              </>
            ) : (
              <>
                <p className="phone-title">{t.jobs.heading(`${jobs.length}`, jobs.length === 1, min !== null)}</p>
                {/* How far back, and the filters, as the Jobs page has them on a phone. */}
                <div className="finder">
                  <select defaultValue="24"><option value="24">{t.demo.last24}</option></select>
                  <button type="button" className="secondary finder-open">{MORE_PICTURES.filters}{t.finder.filters}</button>
                </div>
                {JOBS.map((_, at) => (
                  <div key={at} className={jobs.some((each) => each.at === at) ? "phone-fold" : "phone-fold out"}>
                    <div><Card at={at} shown={shown} /></div>
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
        {/* The filters, as the Jobs page's sheet opens them: the match score's. */}
        <div className={sheet ? "phone-sheet open" : "phone-sheet"}>
          <ScoreSection fit={min} set={() => undefined} />
        </div>
        {/* The app's tab bar, as a phone draws it (`places.tsx`). */}
        <div className="phone-tabs">
          {[...PLACES.filter(([key]) => TABS.includes(key)), ["more", t.menu.account, PERSON, t.menu.account] as const].map(
            ([key, , icon, short]) => (
              <span key={key} data-tab={key} className={key === page ? "on" : undefined}>
                <svg viewBox="0 0 24 24">{icon}</svg>
                {short}
              </span>
            ))}
        </div>
        {touch ? <span key={touch.n} className="phone-touch" style={{ left: touch.x, top: touch.y }} /> : null}
      </div>
      <figcaption key={step} className="phone-step" aria-hidden="true">{t.demo.steps[step]}</figcaption>
    </figure>
  );
}

/** One of the made-up jobs, as the Jobs page draws a card: saved in its corner, who, where and how long ago, its
 * match score, and Apply and Skip; opened to apply, its CV and cover letter and whether they applied, as there. */
function Card({ at, shown }: { at: number; shown: Shown }) {
  const [title, company, city, minutes, fit] = JOBS[at]!;
  const first = at === 0;
  const made = first && shown.written >= LETTERS;
  if (first && shown.applied) {
    return (
      <article className="job-card gone">
        <span className="gone-mark">{PICTURES.applied}</span>
        <p><strong>{t.card.movedToApplied}:</strong> {title}</p>
      </article>
    );
  }
  return (
    <article className="job-card" data-job={at}>
      <button type="button" className={at === 1 && shown.saved ? "bookmark on" : "bookmark"}>{PICTURES.bookmark}</button>
      <h3>{title}</h3>
      <p className="job-meta">
        <strong className="company">{company}</strong>
        <span className="country">{t.demo.country}</span>
        {city} · {t.card.posted(t.demo.minutesAgo(minutes))}
      </p>
      <p className="job-tags">
        <span className="tag match" style={{ "--fit": fit } as CSSProperties}>{t.card.match(fit)}</span>
        <span className="tag new">{t.card.new}</span>
      </p>
      {first && shown.away ? (
        <div className="job-actions">
          <div className="job-docs">
            <span className={made ? "make made cv" : "make"}>
              <button type="button" className="secondary small to-make">
                {made ? MORE_PICTURES.page : MORE_PICTURES.make}{t.card.label.cv}
              </button>
            </span>
            <span className="make">
              <button type="button" className="secondary small">{MORE_PICTURES.make}{t.card.label.cover}</button>
            </span>
          </div>
          {shown.written >= 0 ? <Paper written={shown.written} /> : null}
          <div className="job-bar">
            <span className="asked-what">{t.card.didYouApply}</span>
            <span className="replies">
              <button type="button" className="small i-applied">{PICTURES.applied}{t.card.iApplied}</button>
              <button type="button" className="secondary small">{t.card.notYet}</button>
            </span>
          </div>
        </div>
      ) : (
        <div className="job-actions">
          <div className="job-bar">
            <button type="button" className="small apply">{t.card.applyOn("LinkedIn")}{PICTURES.apply}</button>
            <button type="button" className="bar-action skip">{PICTURES.skip}{t.card.skip}</button>
          </div>
        </div>
      )}
    </article>
  );
}

/** The CV on its page, written up to `written` letters. The rest is laid out already, unseen, so nothing under it
 * moves while it is written. */
function Paper({ written }: { written: number }) {
  let left = written;
  return (
    <div className="paper">
      <div className="paper-bar"><span style={{ transform: `scaleX(${written / LETTERS})` }} /></div>
      {CV.map(([kind, text], index) => {
        const done = Math.max(0, Math.min(left, text.length));
        left -= text.length;
        return (
          <p key={index} className={done > 0 && done < text.length ? `paper-${kind} typing` : `paper-${kind}`}>
            <span className="paper-done">{text.slice(0, done)}</span>
            <span className="paper-rest">{text.slice(done)}</span>
          </p>
        );
      })}
    </div>
  );
}

/** Applied, as the app draws it: each application on the track it moves along. The first is the one just applied
 * to, which the tour moves on (`reached`). Made-up applications. */
function AppliedScreen({ reached }: { reached: number }) {
  return (
    <>
      <p className="phone-title">{t.applied.appliedTo(t.demo.applications.length)}</p>
      {t.demo.applications.map(([title, company], at) => (
        <article key={title} className="job-card">
          <h3>{title}</h3>
          <p className="job-meta"><strong className="company">{company}</strong>{t.demo.thisWeek}</p>
          <Track reached={at ? at : reached} ended={false} onMove={() => undefined} />
        </article>
      ))}
    </>
  );
}

/** New jobs as alerts on a phone, as `services/notifier/card.py` words them: one arrives at the top every few
 * seconds while they are in sight, and the older ones move down (owner, 2026-11-12). Made-up jobs. */
const ALERTS = t.demo.alerts;
const SHOWN = 3;
const EVERY_MS = 2800;

export function Alerts() {
  const box = useRef<HTMLDivElement>(null);
  // How many have arrived: the newest on top, the two before it under it, and the one before those folding away.
  const [arrived, setArrived] = useState(() => (still() ? SHOWN : 1));
  // The room of SHOWN alerts, kept from the first one: they arrive, move down and fold away inside it, and
  // nothing under it moves (owner, 2026-11-16: the reviews below went up and down with them, by up to 430 px
  // on a phone). Measured on the cards as drawn, the tallest, again when the width or the fonts change.
  const [room, setRoom] = useState<number>();
  useLayoutEffect(() => {
    const here = box.current;
    if (!here) return;
    const measure = () => {
      const cards = [...here.querySelectorAll<HTMLElement>(".alert-card")];
      const fold = here.querySelector<HTMLElement>(".alert-fold");
      if (!cards.length || !fold) return;
      const slot = Math.max(...cards.map((card) => card.offsetHeight)) + parseFloat(getComputedStyle(fold).paddingBottom);
      setRoom((was) => Math.max(was ?? 0, Math.ceil(slot * SHOWN)));
    };
    measure();
    void document.fonts?.ready.then(measure);
    const watch = new ResizeObserver(() => {
      setRoom(undefined);
      measure();
    });
    watch.observe(here);
    return () => watch.disconnect();
  }, []);
  useEffect(() => {
    if (still() || !box.current) return;
    let visible = false;
    const seen = new IntersectionObserver(([entry]) => {
      visible = Boolean(entry?.isIntersecting);
    }, { threshold: 0.3 });
    seen.observe(box.current);
    const timer = window.setInterval(() => {
      if (visible) setArrived((n) => n + 1);
    }, EVERY_MS);
    return () => {
      clearInterval(timer);
      seen.disconnect();
    };
  }, []);
  // Newest first; one more than shown, folding away.
  const cards = Array.from({ length: Math.min(arrived, SHOWN + 1) }, (_, i) => arrived - 1 - i);
  return (
    <div className="alerts" ref={box} role="img" aria-label={t.demo.alertsLabel} data-nosnippet
         style={room ? { height: room } : undefined}>
      {cards.map((n, i) => {
        const [title, body] = ALERTS[n % ALERTS.length]!;
        return (
          <div key={n} className={i === SHOWN ? "alert-slot leaving" : "alert-slot"}>
            <div className="alert-fold">
              <div className="alert-card">
                <div className="alert-app"><i><Mark /></i>Mahoraga<span>{i ? t.demo.minutesAgo(i * 3) : t.landing.art.now}</span></div>
                <div className="alert-title">{title}</div>
                <div className="alert-meta">{body}</div>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

