/** Where somebody is on the site, which is the address itself: `/jobs`, `/applied`, `/notifications?alert=3`. Until
 * 2026-11-21 every address began `/#/` (owner: "instead of /#/ ... something more appropriate like /jobs or
 * /applied"). The server gives a browser the one page for any of them (`services/api/guard.py`), and this
 * draws the page the address names.
 *
 * A secret in an address goes after the `#`: the link in a confirmation or reset email is
 * `/verify#token=…`. That part never leaves the browser, so it is in no request, in no log on the way, and in
 * no address another site is told the visitor came from. */
import { useEffect, useRef, useSyncExternalStore } from "react";

/** Pages whose address changed, by their old one: `/feed` was Jobs, and `/alerts` Notifications until 2026-12-23
 * (owner: "ideally we would add /notifications instead of alerts"). */
const MOVED: Record<string, string> = { "/feed": "/jobs", "/alerts": "/notifications" };

/** An address of the site as it is now: an old page's address, kept anywhere (an email, a bookmark, a bell line
 * stored, a notification already sent), is read as the page it meant, its query and `#` kept. */
const fresh = (address: string) => address.replace(/^[^?#]*/, (path) => MOVED[path] ?? path);

/** An address from before 2026-11-21, which began `#/`: read as the address it means. `#/feed?job=7` was Jobs. */
function modern(old: string): string {
  const [path = "/", query = ""] = old.slice(1).split("?");
  const to = fresh(path);
  if (new URLSearchParams(query).has("token")) return `${to}#${query}`;
  return query ? `${to}?${query}` : to;
}

/** An old address in the bar is put right where it stands, as the page loads and whenever it turns up after. */
function righted(): void {
  const { pathname, search, hash } = window.location;
  const now = hash.startsWith("#/") ? modern(hash) : fresh(pathname + search + hash);
  if (now !== pathname + search + hash) window.history.replaceState(null, "", now);
}
righted();
// Loaded again over a step of its own (below), nothing is open: the page's own place in the history again.
if ((window.history.state as { step?: number } | null)?.step) window.history.replaceState(null, "", window.location.href);

const drawn = new Set<() => void>();
const here = () => window.location.pathname + window.location.search;
/** The page drawn now, which Back is told apart from as it lands (`asking`). */
let shown = here();

function changed(): void {
  shown = here();
  drawn.forEach((draw) => draw());
}

// ── The one page that asks before it is left ─────────────────────────────────────────────────────────────
//
// Every form keeps itself as it changes (`useAutosave`), so no page asks, but My search while what it holds cannot
// be kept (fewer than three keywords: `libs.contracts.config.MIN_GREEN_WORDS`): left then, every change on it was
// lost without a word (owner, 2026-12-10, after complaints). While it says so, a change of page is held and it is
// asked, given the way on: a link or a button of the site's (`go`) and the browser's Back alike. Closing the tab
// gets the browser's own question.

let asking: ((onward: () => void) => void) | null = null;

/** While `ask` is given, leaving this page is held, and `ask` is given what leaving does. */
export function useLeaving(ask: ((onward: () => void) => void) | null): void {
  useEffect(() => {
    if (!ask) return;
    asking = ask;
    const closing = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", closing);
    return () => {
      if (asking === ask) asking = null;
      window.removeEventListener("beforeunload", closing);
    };
  }, [ask]);
}

/** Leaving held: the page asks, and goes on itself if they say so. */
function held(onward: () => void): boolean {
  const ask = asking;
  if (!ask) return false;
  ask(() => {
    asking = null;
    onward();
  });
  return true;
}

// ── Back closes what is open first (owner, 2026-12-04: "build the android back gesture") ─────────────────
//
// A sheet, a question or the bell's panel open over a page is a step in the history of its own, at the same
// address: Back (Android's gesture or button, the browser's) closes the one on top and stays on the page, as a
// phone's own apps do. Closed any other way (its ×, Escape, an answer), its step is taken back off, so the next
// Back leaves the page and is not spent on nothing. One opening as another closes (More's Discord row) takes
// over its step.

/** What is open, the top last: each says whether Back closed it (one that must be answered stays). */
const steps: (() => boolean)[] = [];
/** How many steps of ours are in the history over the page's own. */
let pushed = 0;
/** Steps being taken back off: the history moves by itself, and nothing else moves it until it has landed. A
 * change of page asked for meanwhile (a link in something that has just shut) waits for it: made before, the
 * page went back with the step. */
let travelling = false;
let waiting: (() => void) | null = null;
let settling = false;

/** The history made to match what is open, once whatever opens and closes now has done so. */
function settle(): void {
  if (settling) return;
  settling = true;
  queueMicrotask(() => {
    settling = false;
    if (travelling) return; // settled again where it lands
    while (pushed < steps.length) window.history.pushState({ step: ++pushed }, "");
    if (pushed > steps.length) {
      travelling = true;
      window.history.go(steps.length - pushed);
    }
  });
}

/** How far down each page was when it was left by `go`, by its address; `/` is Jobs, as `/jobs` is (the installed
 * app opens at `/`). */
const left = new Map<string, number>();
const page = (path: string) => (path === "/" ? "/jobs" : path);
/** How far down the page `go` opened last was when it was left, until the page's frame asks (`arrived`). */
let arriving = 0;

/** Go to a page of the site. `replace`: in this one's place, so Back does not return to it. Another page
 * starts at its top: the address names no part of a page, and the browser left the new one scrolled as far
 * down as the old one was. Where it was left is kept, for the page's frame to put a tab of the bar back there
 * (`arrived`). Going back is the browser's own to put right, and is left to it. */
export function go(to: string, replace = false): void {
  if (travelling) {
    waiting = () => go(to, replace);
    return;
  }
  const next = to.startsWith("#/") ? modern(to) : fresh(to);
  const path = next.split(/[?#]/)[0]!;
  const moved = path !== window.location.pathname;
  if (moved && held(() => go(to, replace))) return;
  // From inside something open (a row of More, a link in the bell's panel): the new page takes that open
  // thing's step, so one Back returns to the page it was opened on, not to the page with nothing open on it.
  const fromStep = pushed > 0;
  pushed = 0;
  // Before the new page is drawn, which may be at once (a swipe draws it in `flushSync`), so as not to undo it.
  if (moved) {
    left.set(page(window.location.pathname), window.scrollY);
    arriving = left.get(page(path)) ?? 0;
    window.scrollTo(0, 0);
  }
  window.history[replace || fromStep ? "replaceState" : "pushState"](null, "", next);
  settle();
  changed();
}

/** Once, how far down the page `go` has just opened was when it was left: 0 if it never was, or if it was opened
 * any other way. */
export function arrived(): number {
  const y = arriving;
  arriving = 0;
  return y;
}

/** The address shown, as `/path?query`: every page draws from it and is drawn again when it changes. */
export function useRoute(): string {
  return useSyncExternalStore((draw) => {
    drawn.add(draw);
    return () => void drawn.delete(draw);
  }, here);
}

/** While mounted and `open`, `close` is what Back does to it: a step of the history (above). `close` returns
 * false for something Back must not close. */
export function useBack(close: () => boolean | void, open = true): void {
  const latest = useRef(close);
  useEffect(() => {
    latest.current = close;
  });
  useEffect(() => {
    if (!open) return;
    const step = () => latest.current() !== false;
    steps.push(step);
    settle();
    return () => {
      const at = steps.indexOf(step);
      if (at < 0) return; // closed by Back: its step has gone already
      steps.splice(at, 1);
      settle();
    };
  }, [open]);
}

// The back and forward buttons. Back over something open closes it (above). Back off a page that asks first
// (`useLeaving`) puts that page back where it was, and asks: left, it goes where Back was going.
window.addEventListener("popstate", (event) => {
  pushed = (event.state as { step?: number } | null)?.step ?? 0;
  if (travelling) {
    // Ours, over steps of this same page: nothing to draw, and whatever waited for it can go now.
    travelling = false;
    settle();
    const then = waiting;
    waiting = null;
    then?.();
    return;
  }
  while (steps.length > pushed) {
    const close = steps.pop() as () => boolean;
    if (!close()) {
      steps.push(close);
      break;
    }
  }
  const going = here();
  if (window.location.pathname !== shown.split("?")[0] && asking) {
    window.history.pushState(null, "", shown);
    held(() => go(going));
    return;
  }
  settle();
  righted();
  changed();
});

// A link to a page of the site is a change of page here, not a page fetched again. Left to the browser: a
// link that opens elsewhere or downloads (`target`, `download`), one to another site or to a place on this
// page (`#how`), and a click that asks for a new tab. Taken on the way down, before the page's own handlers:
// a row of More shutting More first gave its step back to the history and the page waited for that, a frame or
// two of the old page (2026-12-08); now the new page takes the step (`go`) and More shuts with it.
document.addEventListener("click", (event) => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey
      || event.altKey) return;
  const link = (event.target as Element | null)?.closest?.("a[href]");
  const href = link?.getAttribute("href") ?? "";
  if (!link || link.hasAttribute("target") || link.hasAttribute("download")) return;
  if (!(href.startsWith("/") && !href.startsWith("//")) && !href.startsWith("#/")) return;
  event.preventDefault();
  // The menu's link to the page open, as it is (its tab tapped again), goes to its top, as a phone's own apps do,
  // and adds no step to the history. Read here, before anything is drawn again: by its own handler, the page it
  // had just opened was already the one open.
  const open = page(window.location.pathname) + window.location.search;
  if (link.getAttribute("aria-current") === "page" && href === open) {
    window.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }
  go(href);
}, true);
