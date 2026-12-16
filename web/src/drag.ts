/** Panels dragged by their top on a phone, as a phone's own are (owner, 2026-12-08: "drag them down or fully up
 * with a draggable from the top of the modal and make it smooth just like all the mobile applications have
 * nowadays"): the bottom sheets (`ui.tsx`'s `Sheet`) and the map's list (`MapPage.tsx`). A panel is laid out as
 * tall as it can be shown and moved down out of sight, never made shorter, so a finger is followed by the
 * compositor alone; let go, it glides to the stop nearest where the flick would carry it. Whether a panel is
 * dragged is its stylesheet's to say (`--drag: 1`), where the phone's layout is: one place, not a width written
 * here as well. And a phone's pages swiped sideways from tab to tab (`useSwipe`), said the same way (`--swipe: 1`). */
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** How far a finger moves before it is a drag and not a tap, in px. */
const SLOP = 6;
/** How far a flick carries on: its speed for this many ms. */
const THROW = 200;
/** Past its last stop, a panel follows a finger this much of the way. */
const GIVE = 0.3;
/** Of a sheet taller than this much of the screen, this much shows as it opens; the rest is a drag up away. */
const OPEN = 0.7;
/** The map's list halfway: this much of its height. */
const HALF = 0.55;

/** How fast a sheet or a question goes down out of sight as it shuts, in px a ms: a flick's. */
const SINKING = 2.4;

/** `panel`, `below` px down from where it is laid out, sent on down out of sight at one speed, its backdrop going
 * with it; settled once it has gone. Whether it goes, and how, is the stylesheet's (`.shutting`): on a laptop, or
 * with motion turned down, there is nothing to run and it is settled at once. A sheet let go to shut goes here
 * (below), and any other sheet or question shutting on a phone as a copy (`ui.tsx`'s `useSink`). */
export function sink(panel: HTMLElement, below: number): Promise<unknown> {
  panel.classList.add("shutting");
  // Its own, which nothing in it inherits: a custom property here had all of it styled again first (2026-12-11).
  panel.style.animationDuration = `${Math.round(Math.max(120, (panel.offsetHeight - below) / SINKING))}ms`;
  return Promise.allSettled(panel.getAnimations().map((each) => each.finished));
}

/** Whether the stylesheet lays `panel` out to be dragged. */
export function draggable(panel: Element): boolean {
  return getComputedStyle(panel).getPropertyValue("--drag").trim() === "1";
}

/** Where a panel is: how tall it is laid out, the heights of it that may show (lowest first; 0 is gone), how much
 * shows now, and how much showed as a finger took it. */
type Held = { height: number; stops: number[]; shown: number; from: number };

/** How much of a panel a finger `dy` px down from where it took it shows: past either end, it gives a little. */
function follow({ stops, from }: Held, dy: number): number {
  const [bottom, top] = [stops[0]!, stops[stops.length - 1]!];
  const aim = from - dy;
  return aim > top ? top + (aim - top) * GIVE : aim < bottom ? bottom - (bottom - aim) * GIVE : aim;
}

/** Of a panel's stops, the one it settles at, let go showing `shown` at `speed` px a ms (down is positive). */
function landing({ stops }: Held, shown: number, speed: number): number {
  const aim = shown - speed * THROW;
  return stops.reduce((best, stop) => (Math.abs(stop - aim) < Math.abs(best - aim) ? stop : best));
}

/** `panel` moved to show `shown` of it, at once while a finger holds it, else gliding there (`transition` in the
 * stylesheet); `with` moved alongside it, by how far it is down. */
function put(panel: HTMLElement, held: Held, shown: number, glide: boolean, also?: (down: number) => void): void {
  held.shown = shown;
  panel.style.transition = glide ? "" : "none";
  panel.style.translate = `0 ${Math.round(held.height - shown)}px`;
  also?.(held.height - shown);
}

/** A box typed in, which is never dragged: a finger there moves the caret or picks words. */
function typed(target: Element): boolean {
  return !!target.closest("input, textarea, select, [contenteditable]");
}

/** Whether anything from `target` up to `content` is scrolled down from its top: a finger drawn down there scrolls
 * it back, and does not drag. */
function scrolled(target: Element, content: Element): boolean {
  for (let at: Element | null = target; at && at !== content.parentElement; at = at.parentElement) {
    if (at.scrollTop > 0) return true;
  }
  return false;
}

/** `grip` dragged up and down: `start` once a finger has moved past a tap, `move` with how far down it is from
 * where it went down (px), `end` with that and its speed as it lets go. Pressed on the grip, the pointer is
 * followed wherever it goes: a finger's moves stay with what it touched, a mouse's or a trackpad's do not, and a
 * sheet dragged up by one left its grip at the first move, never moved, and was shut by the click above it
 * (2026-12-08). A tap stays a tap, and a drag is not one: the click that ends it is passed to nothing, wherever it
 * lands. Asked only while `on()`.
 *
 * `content`, what scrolls under the grip, drags too, as a phone's own sheets do (owner, 2026-12-11: "if you're on
 * top of the page and you drag down ... make it disappear"): by a finger, drawn down more than across, from where
 * nothing is scrolled; and drawn up, while `up()` says the panel goes higher (the map's list, owner 2026-12-12:
 * "drag the bottom modal down from anywhere ... just like other pages"). Any other way, it scrolls as it did; a
 * mouse there picks text. */
function useGrip(grip: RefObject<HTMLElement | null>, hand: {
  on: () => boolean;
  start: () => void;
  move: (dy: number) => void;
  end: (dy: number, speed: number) => void;
  up?: () => boolean;
}, content?: RefObject<HTMLElement | null>): void {
  const latest = useRef(hand);
  useEffect(() => {
    latest.current = hand;
  });
  useEffect(() => {
    const element = grip.current;
    const body = content?.current;
    if (!element) return;
    let from: number | null = null;
    let across = 0;
    // Pressed on `body`, not the grip: it drags only the ways it may (`down`, `up`), and only once it plainly goes
    // one of them.
    let inside: HTMLElement | null = null;
    let [downward, upward] = [true, true];
    let dragging = false;
    let dragged = false;
    let id = 0;
    let track: [number, number][] = [];
    const down = (event: PointerEvent) => {
      if (!event.isPrimary || event.button !== 0 || !latest.current.on()) return;
      inside = event.currentTarget === body ? body : null;
      const target = event.target as Element;
      // The grip inside what it drags (the map's list) is the grip's: pressed there, it is not pressed again here.
      if (inside && (event.pointerType !== "touch" || typed(target) || element.contains(target))) return;
      downward = !inside || !scrolled(target, inside);
      upward = !inside || !!latest.current.up?.();
      if (!downward && !upward) return;
      [from, across, dragging, id, track] = [event.clientY, event.clientX, false, event.pointerId,
        [[event.timeStamp, event.clientY]]];
    };
    const moved = (event: PointerEvent) => {
      if (from === null || event.pointerId !== id) return;
      const dy = event.clientY - from;
      if (!dragging) {
        const dx = inside ? Math.abs(event.clientX - across) : 0;
        if (Math.max(Math.abs(dy), dx) < SLOP) return;
        // Across what scrolls, or a way it may not go: its own scroll, and nothing of this.
        if (inside && (Math.abs(dy) <= dx || !(dy > 0 ? downward : upward))) {
          from = null;
          return;
        }
        dragging = dragged = true;
        (inside ?? element).setPointerCapture(id);
        latest.current.start();
      }
      track.push([event.timeStamp, event.clientY]);
      while (track.length > 2 && event.timeStamp - track[0]![0] > 100) track.shift();
      latest.current.move(dy);
    };
    const up = (event: PointerEvent) => {
      if (from === null || event.pointerId !== id) return;
      const dy = event.clientY - from;
      from = null;
      if (!dragging) return;
      const [then, at] = track[0]!;
      const speed = event.type === "pointerup" && event.timeStamp > then ? (event.clientY - at) / (event.timeStamp - then) : 0;
      latest.current.end(dy, speed);
    };
    const click = (event: MouseEvent) => {
      if (!dragged) return;
      dragged = false;
      event.stopPropagation();
      event.preventDefault();
    };
    // A finger's drag ends in no click: the next press anywhere starts afresh.
    const pressed = () => {
      dragged = false;
    };
    // A finger's moves on it are no scroll: flicked, the browser went on with a fling nobody saw, and took the next
    // tap anywhere as the one that stops it, the search not taken (2026-12-08).
    const still = (event: TouchEvent) => {
      if (event.cancelable) event.preventDefault();
    };
    // On what scrolls, only a finger dragging it, or on its way to: the browser's scroll waits on this answer, so
    // the first move decides, before the browser has taken the finger for a scroll of its own.
    const held = (event: TouchEvent) => {
      const touch = event.touches[0];
      if (from === null || !touch || !event.cancelable) return;
      const dy = touch.clientY - from;
      if (dragging || (Math.abs(dy) > Math.abs(touch.clientX - across) && (dy > 0 ? downward : upward))) {
        event.preventDefault();
      }
    };
    element.addEventListener("pointerdown", down);
    element.addEventListener("touchmove", still, { passive: false });
    body?.addEventListener("pointerdown", down);
    body?.addEventListener("touchmove", held, { passive: false });
    window.addEventListener("pointermove", moved);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    window.addEventListener("click", click, true);
    window.addEventListener("pointerdown", pressed, true);
    return () => {
      element.removeEventListener("pointerdown", down);
      element.removeEventListener("touchmove", still);
      body?.removeEventListener("pointerdown", down);
      body?.removeEventListener("touchmove", held);
      window.removeEventListener("pointermove", moved);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      window.removeEventListener("click", click, true);
      window.removeEventListener("pointerdown", pressed, true);
    };
  }, [grip, content]);
}

/** A bottom sheet dragged by its head: down to shut it, up to all of it; and by what is in it (`body`), down,
 * while that is at its top. One taller than `OPEN` of the screen opens at that; its foot (the buttons that finish
 * it) stays at the foot of the screen however much shows, and the end of what scrolls in it can be scrolled above
 * the foot (`--hidden`). `whole`: a menu opens all of it, its last rows as much its point as its first. */
export function useSheetDrag(sheet: RefObject<HTMLElement | null>, head: RefObject<HTMLElement | null>,
                             body: RefObject<HTMLElement | null>, close: () => boolean | void, whole = false): void {
  const held = useRef<Held>({ height: 0, stops: [0], shown: 0, from: 0 });
  const place = (shown: number, glide: boolean) => {
    const element = sheet.current!;
    const foot = element.querySelector<HTMLElement>(":scope > .sheet-foot");
    const open = held.current.stops[1] ?? held.current.height;
    put(element, held.current, shown, glide, (down) => {
      if (foot) {
        foot.style.transition = element.style.transition;
        foot.style.translate = `0 ${-Math.round(held.current.height - Math.max(shown, open))}px`;
      }
      if (glide) element.style.setProperty("--hidden", `${Math.max(0, Math.round(down))}px`);
    });
  };
  useLayoutEffect(() => {
    const element = sheet.current;
    if (!element || !draggable(element)) return;
    const height = element.offsetHeight;
    const open = Math.round(window.innerHeight * OPEN);
    const tall = !whole && height > open + 48;
    held.current = { height, stops: tall ? [0, open, height] : [0, height], shown: height, from: height };
    if (!tall) return;
    element.style.height = `${height}px`;
    place(open, true);
  }, [sheet]);
  useGrip(head, {
    on: () => !!sheet.current && draggable(sheet.current) && held.current.height > 0,
    start: () => {
      held.current.from = held.current.shown;
    },
    move: (dy) => place(follow(held.current, dy), false),
    // Let go to shut, it goes on down from where it was let go, and is shut once out of sight: shut first, a copy
    // went in its place (`ui.tsx`'s `useSink`), and drawing the copy held it still for a frame as the finger let
    // go. Its room at the end (`--hidden`) is left as it was: grown as it glided, it grew too, and was taken away
    // with its top still in sight (2026-12-11). One that stays (changes nobody has kept) comes back up.
    end: (dy, speed) => {
      const shown = landing(held.current, follow(held.current, dy), speed);
      if (shown) return place(shown, true);
      const element = sheet.current!;
      void sink(element, held.current.height - held.current.shown).then(() => {
        if (!element.isConnected || close() !== false) return;
        element.classList.remove("shutting");
        place(held.current.stops[1]!, true);
      });
    },
  }, body);
}

/** The map's list on a phone, over the whole-screen map (owner, 2026-12-08: "drag up to see the jobs and search
 * and filter and drag down to see the whole screen again"): down, it shows `peek()` of itself, its search and
 * where the map is; halfway; or all of it, dragged by its grip or anywhere on it. It opens down. A tap on its grip takes it halfway and back down; the
 * search taken, it goes all the way up, over the keyboard. How much shows when down is `--peek` on its parent,
 * what the map is fitted above. Whether it is up, for its grip to say. */
export function useDrawer(drawer: RefObject<HTMLElement | null>, grip: RefObject<HTMLElement | null>,
                          peek: () => number): { up: boolean; toggle: () => void } {
  const held = useRef<Held>({ height: 0, stops: [0], shown: 0, from: 0 });
  const [up, setUp] = useState(false);
  // Held by a finger, it only moves; let go or measured, it settles: room at the list's end, and whether it is up.
  const place = (shown: number, how: "held" | "glide" | "there") => {
    const element = drawer.current!;
    put(element, held.current, shown, how === "glide", (down) => {
      if (how !== "held") element.style.setProperty("--hidden", `${Math.max(0, Math.round(down))}px`);
    });
    if (how !== "held") setUp(shown > held.current.stops[0]!);
  };
  useLayoutEffect(() => {
    const element = drawer.current!;
    // Laid out again (the screen turned, the keyboard, a filter's chip under the search): the same stop of the new
    // stops, there at once.
    const measure = () => {
      if (!draggable(element)) {
        element.style.translate = element.style.transition = "";
        return;
      }
      const at = held.current.stops.indexOf(held.current.shown);
      const height = element.offsetHeight;
      const low = Math.round(peek());
      held.current = { ...held.current, height, stops: [low, Math.max(low, Math.round(height * HALF)), height] };
      element.parentElement?.style.setProperty("--peek", `${low}px`);
      place(held.current.stops[Math.max(0, at)]!, "there");
    };
    const sized = new ResizeObserver(measure);
    sized.observe(element);
    for (const child of element.children) sized.observe(child);
    // The search taken (or the place's list): all the way up, its answers above the keyboard. A job tapped is not.
    const taken = (event: FocusEvent) => {
      if (!(event.target as Element).matches("input, select, textarea") || !draggable(element)) return;
      if (held.current.shown < held.current.height) place(held.current.height, "glide");
    };
    element.addEventListener("focusin", taken);
    return () => {
      sized.disconnect();
      element.removeEventListener("focusin", taken);
    };
  }, [drawer]);
  useGrip(grip, {
    on: () => !!drawer.current && draggable(drawer.current),
    start: () => {
      held.current.from = held.current.shown;
    },
    move: (dy) => place(follow(held.current, dy), "held"),
    end: (dy, speed) => place(landing(held.current, follow(held.current, dy), speed), "glide"),
    // From anywhere on it, as a sheet: up until all of it shows, then its list scrolls.
    up: () => held.current.shown < held.current.height,
  }, drawer);
  const toggle = () => {
    const [low, half] = held.current.stops;
    place(held.current.shown > low! ? low! : half!, "glide");
  };
  return { up, toggle };
}

/** Of the screen's width, how far a page is swiped across for it to turn to the next tab as it is let go. */
const TURN = 0.3;
/** A flick across turns it sooner: this fast, in px a ms. */
const FLICK = 0.4;
/** The screen's sides, in px, where a finger is the phone's own Back and never a swipe. */
const EDGE = 24;

/** Whether a finger on `target`, inside `page`, is taken by what it is on: a box typed in, a row that scrolls
 * across, or what says by `touch-action` that it takes a finger's moves across itself (the map's board). */
function taken(target: Element, page: Element): boolean {
  if (typed(target)) return true;
  for (let at: Element | null = target; at && at !== page; at = at.parentElement) {
    const { overflowX, touchAction } = getComputedStyle(at);
    if ((at.scrollWidth > at.clientWidth && /auto|scroll/.test(overflowX))
        || !/auto|pan-x|manipulation/.test(touchAction)) return true;
  }
  return false;
}

/** A page swiped sideways to the tab beside it, as a phone's own apps do (owner, 2026-12-12: "switching from tab to
 * tab a swipe to the side just like instagram or tiktok"): drawn left, the next tab; right, the one before. The page
 * follows the finger, and let go past `TURN` of the screen, or flicked, goes on out that way at the finger's speed
 * with the next tab's page beside it, coming in (`turnTo`); else it glides back. `next(way)` opens the tab that way
 * at once, or is null at either end, where the page only gives a little. Left to the page: a finger going more down
 * than across (a scroll), at the screen's sides (the phone's own Back), or on what takes it (`taken`). With less
 * motion asked for, the page does not move: let go far enough, the next tab is simply there. `element` is the page's
 * frame, given as it is drawn: the app draws it only once somebody is signed in. */
export function useSwipe(element: HTMLElement | null, next: (way: 1 | -1) => (() => void) | null): void {
  const latest = useRef(next);
  useEffect(() => {
    latest.current = next;
  });
  useEffect(() => {
    if (!element) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    let from: [x: number, y: number] | null = null;
    let across = false;
    let shown = 0;
    let track: [number, number][] = [];
    const put = (dx: number) => {
      shown = still.matches ? 0 : Math.round(dx);
      element.style.translate = shown ? `${shown}px 0` : "";
    };
    const start = (event: TouchEvent) => {
      const touch = event.touches[0];
      from = null;
      if (event.touches.length !== 1 || !touch || getComputedStyle(element).getPropertyValue("--swipe").trim() !== "1"
          || touch.clientX < EDGE || touch.clientX > innerWidth - EDGE || taken(event.target as Element, element)) {
        return;
      }
      [from, across, track] = [[touch.clientX, touch.clientY], false, [[event.timeStamp, touch.clientX]]];
    };
    // Decided on the first move past a tap, before the browser takes the finger for a scroll of its own.
    const move = (event: TouchEvent) => {
      const touch = event.touches[0];
      if (!from || !touch) return;
      const [dx, dy] = [touch.clientX - from[0], touch.clientY - from[1]];
      if (!across) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) < SLOP) return;
        if (Math.abs(dx) <= Math.abs(dy) || !event.cancelable) {
          from = null;
          return;
        }
        across = true;
      }
      event.preventDefault();
      track.push([event.timeStamp, touch.clientX]);
      while (track.length > 2 && event.timeStamp - track[0]![0] > 100) track.shift();
      put(latest.current(dx < 0 ? 1 : -1) ? dx : dx * GIVE);
    };
    const end = (event: TouchEvent) => {
      const touch = event.changedTouches[0];
      const began = from;
      from = null;
      if (!began || !across || !touch) return;
      const dx = touch.clientX - began[0];
      const [then, at] = track[0]!;
      const speed = event.timeStamp > then ? (touch.clientX - at) / (event.timeStamp - then) : 0;
      const way = dx < 0 ? 1 : -1;
      const open = event.type === "touchend" ? latest.current(way) : null;
      const left = shown;
      if (!open || !(Math.abs(dx) > innerWidth * TURN || speed * -way > FLICK)) {
        put(0);
        if (left) {
          element.animate([{ translate: `${left}px 0` }, { translate: "0 0" }], { duration: 200, easing: "ease-out" });
        }
        return;
      }
      turnTo(element, () => {
        put(0);
        open();
      }, left, way, speed, !still.matches);
    };
    element.addEventListener("touchstart", start, { passive: true });
    element.addEventListener("touchmove", move, { passive: false });
    element.addEventListener("touchend", end);
    element.addEventListener("touchcancel", end);
    return () => {
      element.removeEventListener("touchstart", start);
      element.removeEventListener("touchmove", move);
      element.removeEventListener("touchend", end);
      element.removeEventListener("touchcancel", end);
    };
  }, [element]);
}

/** `page`, let go `left` px across, turned to the next tab by `open`: both on the screen at once, side by side, the
 * one let go carrying on out the way the finger went (`way`, 1 to the left) at its speed, the next coming in beside
 * it. Each as the screen shows it (`startViewTransition`): the next is drawn under the picture of the one let go,
 * and nothing went blank between them, as it did when one went out and then the other came in (owner, 2026-12-16:
 * "make the swiping to a new page faster ... a lot smoother"; 2026-11-03: no fade between places). What is fixed to
 * the screen beside it, the bar of places, stays where it is. Without `moving`, or a browser without the pictures,
 * the next is simply there. */
function turnTo(page: HTMLElement, open: () => void, left: number, way: 1 | -1, speed: number, moving: boolean) {
  if (!moving || !document.startViewTransition) {
    open();
    return;
  }
  const fixed = [...page.parentElement!.children].filter((each): each is HTMLElement =>
    each !== page && each instanceof HTMLElement && getComputedStyle(each).position === "fixed");
  fixed.forEach((each, n) => each.style.setProperty("view-transition-name", `fixed-${n}`));
  const turning = document.startViewTransition(open);
  const width = innerWidth;
  const glide = { duration: Math.min(220, Math.max(150, (width - Math.abs(left)) / Math.max(Math.abs(speed), 1))),
                  easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" };
  const root = document.documentElement;
  void turning.ready.then(() => {
    // The picture of the one let go has it where the finger left it.
    root.animate({ translate: ["0 0", `${-way * width - left}px 0`] },
                 { ...glide, pseudoElement: "::view-transition-old(root)" });
    root.animate({ translate: [`${left + way * width}px 0`, "0 0"] },
                 { ...glide, pseudoElement: "::view-transition-new(root)" });
  }, () => undefined);
  const done = () => fixed.forEach((each) => each.style.removeProperty("view-transition-name"));
  void turning.finished.then(done, done);
}
