/** The map on the intel board (owner, 2026-12-05: "like in a spy movie or in a secret army facility ... use the
 * purple as the outlines of the map, countries, continents and labels"): the countries outlined in the purple on
 * a board that is always dark, each filled by how many of the jobs it has, the towns they are in as
 * lights, and each new job arriving as a ring with its words scrambling into place, flown in from the pipeline
 * where it has one. What stays put is one picture, wider than the board and painted by a thread of its own
 * (`painting.ts`): the page only ever moves it after the camera, which the compositor does, and puts the next one
 * in its place when that is painted, so the map moves as smoothly as the screen can whatever is on it
 * (2026-12-30). What moves on it is elements the compositor moves. Asleep, or with nothing moving, it draws
 * nothing. */
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, type Ref } from "react";

import { count, t } from "../i18n";
import { useTheme } from "../theme";
import type { MapView, Ping } from "./live";
import { FONT, crosses, type Ask, type Camera, type Look, type Tones } from "./painter";
import { paint, paintTowns } from "./painting";
import { shapeOf, type Box, type Country, type World } from "./world";

type Point = { x: number; y: number };
/** `plot`: a new job, at its town, named by `words` where the map names jobs, flown in from `from`. `pulse`: a
 * light landing somewhere on the land in view, no job's, named by `title` and the country it lands in: the landing
 * page's picture of jobs coming. */
export type MapHandle = {
  plot: (at: Point, words?: string, from?: DOMRect) => void;
  pulse: (title: string) => void;
};
/** What the panels over the board cover, so a place is fitted into the rest: top, right, bottom, left (px). */
export type Inset = [number, number, number, number];

type Props = {
  world: World;
  view: MapView | null;
  /** The box the camera glides to: a country's, a continent's, the world's. */
  aim: Box;
  inset?: Inset;
  /** The country picked, or the continent: apart, as Asia and American Samoa are both "AS". */
  country?: string | null;
  continent?: string | null;
  /** How many new jobs are named on the board at once, more being a pile of words; with none, the places are not
   * named either, and it is lines and lights alone: the landing page's, faint behind its hero. */
  named?: number;
  awake: boolean;
  /** Without it the map is a picture: nothing to point at, drag or tap. */
  onPick?: (country: Country | null) => void;
  onHover?: (country: Country | null) => void;
  handle?: Ref<MapHandle>;
};

/** `box`: where its words are on the screen, once they are. */
type Arrival = { at: Point; words?: string; named: boolean; element: HTMLElement; box?: Box };

/** The board's colours, read from the stylesheet where it is, never typed here as well: the map page's board is
 * dark in either theme, the landing page's light in the light one (owner, 2026-12-23: "the map is still dark"). */
function tonesOf(element: Element): Tones {
  const style = getComputedStyle(element);
  const tone = (name: string) => style.getPropertyValue(name).trim();
  return { purple: tone("--accent-rgb"), line: tone("--m-line"), hot: tone("--m-hot"), ink: tone("--m-ink"),
           grid: tone("--m-grid") || "0.1" };
}
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&@/<>*+=";
/** A new job's flight in from the pipeline, in ms; its ring and its words are `map.css`'s. */
const FLIGHT = 800;
/** How far past the board its picture is painted on every side, in px: a finger moves the map that far before its
 * edge shows. */
const PAST = 256;
/** The most of the device's pixels in a picture: a phone's holds no more in one, and a screen that would need more
 * has its picture a little less sharp. */
const MOST = 16_000_000;
/** The most in the first one, so the map is there the sooner: a phone's whole screen, sharp. */
const FIRST = 1_500_000;
/** How many times the size it was painted a picture is shown before the next is wanted; `BLUR` on the way out, where a
 * wider one covers the board sooner and is soon its own size. */
const SHARP = 1.35;
const BLUR = 3;
/** Where a sharp picture takes longer than this, in ms, as on a slow phone, those painted on the move are rough. */
const LONG = 500;
/** Still for this long, in ms, a map moved by hand is painted where it is. */
const SETTLE = 150;
/** What is left of the way after each 60th of a second: to a place picked or a zoom, and after a flick, which carries
 * on for `COAST` ms of its speed (in px a ms), as a phone's own lists do. Off to a place, the map is at its full speed
 * after `START` ms: it sets off gently, and its next picture is there before the one shown runs out. */
const GLIDE = 0.84;
const FLICK = 0.95;
const COAST = 325;
const START = 240;
/** A finger's speed is over this many ms, and slower than this, in px a ms, it was put down and not flicked. */
const LATELY = 80;
const SLOW = 0.15;
/** Closest in: a unit is some 40 km, so a small country fills a phone. */
const NEAREST = 90;

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A camera `e` of the way from `a` to `b`: along it evenly, and in by the same ratio each step. */
function toward(a: Camera, b: Camera, e: number): Camera {
  return { x: a.x + (b.x - a.x) * e, y: a.y + (b.y - a.y) * e, k: a.k * (b.k / a.k) ** e,
           ox: a.ox + (b.ox - a.ox) * e, oy: a.oy + (b.oy - a.oy) * e };
}

/** Words into an element, in random letters settling as they are decrypted, over some 420 ms. The timer is kept
 * in `timers` while it runs, so whoever owns the element can stop it. */
export function tell(where: HTMLElement, text: string, timers: Set<number>) {
  const start = performance.now();
  where.textContent = scramble(text, 0);
  const timer = window.setInterval(() => {
    const done = (performance.now() - start) / 420;
    where.textContent = scramble(text, done);
    if (done >= 1) {
      clearInterval(timer);
      timers.delete(timer);
    }
  }, 50);
  timers.add(timer);
}

/** Some of a text in random letters, fewer as `done` goes from 0 to 1: words decrypting. */
function scramble(text: string, done: number): string {
  if (done >= 1) return text;
  const shown = Math.floor(text.length * Math.max(0, done));
  return [...text].map((char, at) => (at < shown || char === " " ? char
    : GLYPHS[Math.floor(Math.random() * GLYPHS.length)])).join("");
}

/** What a new job is called on the board: its title and its town, in capitals, short. */
export function called(ping: Ping): string {
  const words = `${ping.title} · ${ping.city ?? ping.country ?? ""}`.toUpperCase();
  return words.length > 40 ? `${words.slice(0, 39)}…` : words;
}

/** Miller's projection undone, for the pointer's latitude: `libs/corpus/worldmap.py` is the one that projects. */
function latitude(world: World, y: number): number {
  const miller = (lat: number) => 1.25 * Math.log(Math.tan(Math.PI / 4 + 0.4 * (lat * Math.PI) / 180));
  const m = miller(84) - (y * 2 * Math.PI) / world.width;
  return ((Math.atan(Math.exp(m / 1.25)) - Math.PI / 4) / 0.4) * (180 / Math.PI);
}

type Speed = [across: number, down: number, closer: number];
/** A painted picture, or one asked for: what it shows, with `PAST` round it, and the camera it was painted at. One that
 * is to be there soon is painted in a quarter of the time, and a whole one comes after it: a `rough` one, at the page's
 * own pixels, or the `first`, no wider than the board and of `FIRST` pixels at most. `counted`: with the towns' lights,
 * where it has any. */
type Picture = Omit<Ask, "look"> & { at: Camera; soon?: "rough" | "first"; counted: boolean };

class Board {
  cam: Camera = { x: 500, y: 250, k: 1, ox: 0, oy: 0 };
  /** Where the camera is going, and what is left of the way after each 60th of a second (`GLIDE`, `FLICK`). */
  goal: Camera | null = null;
  keep = GLIDE;
  /** How long the glide takes to its full speed, in ms, and how long it has gone. */
  start = 0;
  gone = 0;
  /** When a finger last moved the camera, and how fast: across and down, in px a ms, and closer, as `k`'s logarithm. */
  touched = -Infinity;
  speed: Speed = [0, 0, 0];
  /** The picture on each layer, and the one being painted: one at a time, the next asked for as it is wanted then. */
  shown: Record<Ask["layer"], Picture | null> = { map: null, edges: null };
  asked: Picture | null = null;
  /** When it was asked for, and how long the last sharp one took, in ms. */
  since = 0;
  took = 0;
  w = 0;
  h = 0;
  tones: Tones;
  hit = document.createElement("canvas").getContext("2d")!;
  arrivals = new Set<Arrival>();
  timers = new Set<number>();
  hover: Country | null = null;
  pointer: [number, number] | null = null;
  /** What the map shows has changed: the counts, the place picked, the country pointed at. */
  dirty = true;
  /** Asks for frames again, after a time with nothing moving: set by the map while it is awake. */
  wake: () => void = () => undefined;
  /** The places a tap goes into, lit round their edges on a layer of their own: from when a level is shown until they
   * have pulsed. */
  lit = false;
  glowing: Animation | null = null;

  /** The map, the edges of the places a tap goes into over it, the new jobs over them and the crosshairs. */
  constructor(readonly under: HTMLCanvasElement, readonly glow: HTMLCanvasElement | null, readonly moves: HTMLElement,
              readonly cross: HTMLElement, readonly props: { current: Props }) {
    this.tones = tonesOf(under);
  }

  /** The theme changed: its colours read again, and the map painted in them. */
  retone() {
    this.tones = tonesOf(this.under);
    this.dirty = true;
    this.wake();
  }

  get world() {
    return this.props.current.world;
  }

  size(w: number, h: number) {
    this.w = w;
    this.h = h;
    this.cam = this.fit();
    this.goal = null;
    this.dirty = true;
    this.wake();
  }

  /** The camera that shows the box the page aims at, in the room the panels leave. */
  fit(): Camera {
    const { aim, inset = [0, 0, 0, 0] } = this.props.current;
    const [top, right, bottom, left] = inset;
    const w = Math.max(1, this.w - left - right);
    const h = Math.max(1, this.h - top - bottom);
    const k = Math.min(w / (aim[2] - aim[0]), h / (aim[3] - aim[1])) * 0.92;
    return { x: (aim[0] + aim[2]) / 2, y: (aim[1] + aim[3]) / 2, k: this.within(k), ox: left + w / 2, oy: top + h / 2 };
  }

  /** As far out as the whole world, as far in as `NEAREST`. */
  within(k: number): number {
    return Math.min(NEAREST, Math.max(Math.min(this.w / this.world.width, this.h / this.world.height) * 0.9, k));
  }

  toScreen(x: number, y: number, cam = this.cam): [number, number] {
    return [(x - cam.x) * cam.k + cam.ox, (y - cam.y) * cam.k + cam.oy];
  }

  toWorld(sx: number, sy: number, cam = this.cam): [number, number] {
    return [(sx - cam.ox) / cam.k + cam.x, (sy - cam.oy) / cam.k + cam.y];
  }

  /** The country at this point of the board, if any. */
  at(sx: number, sy: number): Country | null {
    const [x, y] = this.toWorld(sx, sy);
    return this.world.countries.find((country) => country.id && country.box[0] <= x && x <= country.box[2]
      && country.box[1] <= y && y <= country.box[3] && this.hit.isPointInPath(shapeOf(country), x, y)) ?? null;
  }

  /** The same view held by the board's middle, which stays on the map. */
  kept(cam: Camera): Camera {
    const { w, h, world } = this;
    const [x, y] = this.toWorld(w / 2, h / 2, cam);
    return { x: Math.min(world.width, Math.max(0, x)), y: Math.min(world.height, Math.max(0, y)), k: cam.k,
             ox: w / 2, oy: h / 2 };
  }

  /** The map moved by hand: what is at `from` on the board is at `to`, `by` times as big. A finger's drag, and two
   * fingers', which move it and zoom it at once. */
  hold(from: [number, number], to: [number, number], by: number) {
    const [x, y] = this.toWorld(...from);
    this.cam = this.kept({ x, y, k: this.within(this.cam.k * by), ox: to[0], oy: to[1] });
    this.goal = null;
    this.touched = performance.now();
    this.wake();
  }

  /** Off to `goal`, a step a frame; there at once for somebody who asked for less motion. */
  glide(goal: Camera, keep = GLIDE, start = 0) {
    [this.goal, this.keep, this.start, this.gone] = [goal, keep, start, 0];
    if (still()) [this.cam, this.goal] = [goal, null];
    this.wake();
  }

  /** Let go: carried on the way it was going, slower and slower. */
  coast() {
    const way = this.way();
    const fast = Math.hypot(this.speed[0], this.speed[1]);
    this.speed = [0, 0, 0];
    if (!still() && fast > SLOW) this.glide(way, FLICK);
  }

  /** Where the camera is going: the end of its glide, or, under a finger, where it would be let go now. */
  way(): Camera {
    const { cam, speed: [across, down, closer] } = this;
    if (this.goal || performance.now() - this.touched > SETTLE) return this.goal ?? cam;
    return this.kept({ ...cam, x: cam.x - (across * COAST) / cam.k, y: cam.y - (down * COAST) / cam.k,
                       k: this.within(cam.k * Math.exp(closer * COAST)) });
  }

  /** A finger put down on a map still carried on by a flick: it stops there. Whether it was. */
  halt(): boolean {
    if (!this.goal || this.keep !== FLICK) return false;
    this.goal = null;
    return true;
  }

  /** Zoom by `by`, glided to, round a point of the board, which stays where it is: each turn of a wheel adds to the
   * last. */
  zoom(by: number, [ox, oy]: [number, number]) {
    const [x, y] = this.toWorld(ox, oy);
    const k = this.within((this.goal ?? this.cam).k * by);
    this.cam = { x, y, k: this.cam.k, ox, oy };
    const goal = { ...this.cam, k };
    const { x: mx, y: my } = this.kept(goal);
    const [sx, sy] = this.toScreen(mx, my, goal);
    // Held by the pointer, unless that would take the board's middle off the map.
    this.glide(Math.hypot(sx - this.w / 2, sy - this.h / 2) < 1 ? goal : this.kept(goal));
  }

  /** What the map shows now, for its painter. */
  look(): Look {
    const { view, country: picked = null, continent = null, named } = this.props.current;
    const counts = view?.countries ?? {};
    const hover = this.hover?.id ?? null;
    const said = [picked, hover].flatMap((id) => (id ? [[id, t.map.jobsHere(count(counts[id] ?? 0))]] : []));
    return { tones: this.tones, counts, picked, continent, hover, named: !!named, said: Object.fromEntries(said) };
  }

  /** The picture a layer would have at the camera `at`: the board, and `PAST` round it where a hand can move it. */
  picture(layer: Ask["layer"], at: Camera, soon?: Picture["soon"]): Picture {
    const { onPick, view } = this.props.current;
    const past = onPick && soon !== "first" ? PAST : 0;
    const [w, h] = [Math.ceil(this.w) + 2 * past, Math.ceil(this.h) + 2 * past];
    const most = Math.sqrt((soon === "first" ? FIRST : MOST) / (w * h));
    const dpr = soon === "rough" ? 1 : Math.min(2, devicePixelRatio || 1, most);
    return { layer, at, soon, counted: !!view || !onPick, cam: { ...at, ox: at.ox + past, oy: at.oy + past }, w, h, dpr };
  }

  ask(picture: Picture) {
    this.asked = picture;
    this.since = performance.now();
    if (picture.layer === "map") this.dirty = false;
    void paint({ ...picture, look: this.look() }).then((painted) => this.show(picture, painted));
  }

  /** The picture asked for, painted: put on its layer and moved to where the camera is by now, in one go. */
  show(picture: Picture, painted: ImageBitmap) {
    const { glow } = this;
    this.asked = null;
    if (!picture.soon) this.took = performance.now() - this.since;
    const canvas = picture.layer === "edges" ? this.lit && glow : this.under;
    if (!canvas) painted.close();
    else {
      this.shown[picture.layer] = picture;
      canvas.style.width = `${picture.w}px`;
      canvas.style.height = `${picture.h}px`;
      canvas.getContext("bitmaprenderer")!.transferFromImageBitmap(painted);
      this.follow(canvas, picture);
      if (canvas === glow) this.pulsed(glow);
    }
    this.wake();
  }

  /** The edges pulse a few times as a level is shown, and are then let go; for somebody who asked for less motion they
   * stay lit, still. */
  pulsed(glow: HTMLCanvasElement) {
    if (still()) glow.style.opacity = "0.6";
    else if (!this.glowing) {
      this.glowing = glow.animate([{ opacity: 0 }, { opacity: 0.9, offset: 0.35 }, { opacity: 0 }],
                                  { duration: 1500, iterations: 3, easing: "ease-in-out" });
      this.glowing.onfinish = () => this.unlight();
    }
  }

  /** A level shown: the places a tap goes into from it lit, once the camera is still. */
  light() {
    this.unlight();
    this.lit = true;
    this.wake();
  }

  /** Their edges let go: done pulsing, or another level shown. */
  unlight() {
    const { glow } = this;
    this.glowing?.cancel();
    this.glowing = null;
    this.lit = false;
    if (!glow || !this.shown.edges) return;
    this.shown.edges = null;
    glow.style.opacity = "";
    glow.getContext("bitmaprenderer")!.transferFromImageBitmap(null);
  }

  /** Where a picture is on the board as a camera shows it, and how many times the size it was painted. */
  placed({ cam: p }: Picture, cam = this.cam): [x: number, y: number, r: number] {
    const r = cam.k / p.k;
    return [(p.x - cam.x) * cam.k + cam.ox - r * p.ox, (p.y - cam.y) * cam.k + cam.oy - r * p.oy, r];
  }

  /** A layer moved after the camera, by the compositor. */
  follow(layer: HTMLElement, picture: Picture) {
    const [x, y, r] = this.placed(picture);
    layer.style.transform = `translate(${x}px, ${y}px) scale(${r})`;
  }

  /** Whether a picture covers the board as a camera shows it, at no more than `most` times its size. Past the world's
   * own edge there is nothing to cover. */
  covers(picture: Picture, cam: Camera, most = SHARP): boolean {
    const [x, y, r] = this.placed(picture, cam);
    const [left, top] = this.toScreen(0, 0, cam);
    const [right, bottom] = this.toScreen(this.world.width, this.world.height, cam);
    return r <= most && x <= Math.max(0, left) && y <= Math.max(0, top)
      && x + r * picture.w >= Math.min(this.w, right) && y + r * picture.h >= Math.min(this.h, bottom);
  }

  /** The next picture while the camera moves: as far along its way as still covers the board now, so it is right when
   * it is painted and for as long after as can be. */
  ahead(way: Camera): Picture {
    const { cam } = this;
    // On the way out the board fills with what no picture has yet: a rough one, shown big, and the sooner for it.
    const out = way.k < cam.k * 0.99;
    const soon = out || this.took > LONG ? "rough" : undefined;
    for (const far of [1, 0.7, 0.45, 0.25, 0.1]) {
      const picture = this.picture("map", toward(cam, way, far), soon);
      if (this.covers(picture, cam, out ? BLUR : SHARP)) return picture;
    }
    return this.picture("map", cam, soon);
  }

  /** One frame: the camera a step along its glide, the pictures moved after it, and what is on them; and the next
   * picture asked for where it is time. Whether the camera is still moving, and so wants the next frame. */
  frame(now: number, gap: number): boolean {
    const { goal, shown, under, glow } = this;
    if (goal) {
      this.gone += gap;
      const pace = Math.min(1, this.gone / Math.max(1, this.start));
      const next = toward(this.cam, goal, 1 - this.keep ** (pace * Math.min(6, gap / 16.7)));
      const there = Math.abs(goal.k / next.k - 1) < 0.002 && Math.hypot((goal.x - next.x) * next.k,
        (goal.y - next.y) * next.k, goal.ox - next.ox, goal.oy - next.oy) < 0.4;
      this.cam = there ? goal : next;
      if (there) this.goal = null;
    }
    const moving = !!this.goal || now - this.touched < SETTLE;
    if (this.asked) {
      // One at a time.
    } else if (moving) {
      // As soon as the one shown will not do where the camera is going.
      const way = this.way();
      if (!shown.map || !this.covers(shown.map, way)) this.ask(this.ahead(way));
    } else if (this.dirty || shown.map?.at !== this.cam || (shown.map.soon && shown.map.counted)) {
      // The first with its lights is quick as well, and nothing is painted while they are on their way.
      this.ask(this.picture("map", this.cam, shown.map?.counted ? undefined : "first"));
    } else if (this.lit && shown.edges?.at !== this.cam) {
      // A line of light needs no more.
      this.ask(this.picture("edges", this.cam, "rough"));
    }
    if (shown.map) this.follow(under, shown.map);
    if (glow && shown.edges) this.follow(glow, shown.edges);

    for (const arrival of this.arrivals) this.put(arrival);
    this.point();
    return moving;
  }

  /** A new job's element where its town is on the board. */
  put({ at, element }: Arrival) {
    const [x, y] = this.toScreen(at.x, at.y);
    element.style.transform = `translate(${x}px, ${y}px)`;
  }

  /** The crosshairs on the pointer, with where it is, or none. */
  point() {
    const { pointer, cross } = this;
    cross.hidden = !pointer;
    if (!pointer) return;
    const [px, py] = pointer;
    const [across, down, label] = cross.children as HTMLCollectionOf<HTMLElement>;
    across!.style.transform = `translateY(${py}px)`;
    down!.style.transform = `translateX(${px}px)`;
    label!.style.transform = `translate(${px + 10}px, ${py + 10}px)`;
    const [x, y] = this.toWorld(px, py);
    const lat = latitude(this.world, y);
    const lon = (x / this.world.width) * 360 - 180;
    label!.textContent = `${Math.abs(lat).toFixed(2)}°${lat < 0 ? "S" : "N"} ${Math.abs(lon).toFixed(2)}°${lon < 0 ? "W" : "E"}`;
  }

  /** A new job: flown in from the pipeline where it comes from there, then a ring going out twice, a core fading,
   * and its words; each a few elements of its own, moved by the compositor (`map.css`), and gone when done. */
  plot(at: Point, words?: string, from?: [number, number]) {
    const named = !!words && !this.full();
    const element = document.createElement("div");
    element.className = "map-new";
    const arrival = { at, words, named, element };
    this.arrivals.add(arrival);
    this.put(arrival);
    this.moves.append(element);
    const gone = () => {
      element.remove();
      this.arrivals.delete(arrival);
    };
    const land = () => {
      // Somewhere off the board: flown to, past its edge, but nothing to ring or name here.
      const [x, y] = this.toScreen(at.x, at.y);
      if (x < 0 || x > this.w || y < 0 || y > this.h) return gone();
      element.replaceChildren(document.createElement("b"));
      element.classList.add("on");
      if (named) this.words(arrival);
      // Gone when the last of it is: its words, or else its core.
      element.addEventListener("animationend", (event) => event.target === element.lastElementChild && gone());
    };
    if (!from) return land();
    // Along a curve up from the pipeline's end to the town, a light with its trail behind it.
    const [x, y] = this.toScreen(at.x, at.y);
    const [fx, fy] = [from[0] - x, from[1] - y];
    const lift = Math.min(160, Math.hypot(fx, fy) * 0.35);
    const [cx, cy] = [fx / 2, fy / 2 - lift];
    const path = Array.from({ length: 13 }, (_, step) => {
      const u = step / 12;
      return { transform: `translate(${(1 - u) ** 2 * fx + 2 * (1 - u) * u * cx}px, ${(1 - u) ** 2 * fy + 2 * (1 - u) * u * cy}px)` };
    });
    for (const [lag, alpha] of [[0, 1], [45, 0.6], [90, 0.35], [135, 0.15]] as const) {
      const light = document.createElement("i");
      light.style.opacity = `${alpha}`;
      element.append(light);
      light.animate(path, { duration: FLIGHT, delay: lag, fill: "both" });
    }
    this.later(land, FLIGHT);
  }

  /** Whether as many new jobs are named on the board as it names at once. */
  full() {
    return [...this.arrivals].filter((each) => each.named).length >= (this.props.current.named ?? 0);
  }

  /** Where a new job's words would go by it, `at`: to its right, or its left by the board's edge. None where they
   * would cover another's words or light, or its light another's words: two read as neither (2026-12-07). */
  room(at: Point, text: string) {
    const [x, y] = this.toScreen(at.x, at.y);
    this.hit.font = `600 10px ${FONT}`;
    this.hit.letterSpacing = "0.08em";
    const wide = this.hit.measureText(text).width + 14;
    const left = x + 18 + wide > this.w - 8;
    const bx = Math.max(8, Math.min(this.w - 8 - wide, left ? x - 18 - wide : x + 18)) - x;
    const box: Box = [x + bx, y - 27, x + bx + wide, y - 1];
    const light = (point: Point): Box => {
      const [px, py] = this.toScreen(point.x, point.y);
      return [px - 6, py - 6, px + 6, py + 6];
    };
    const taken = [...this.arrivals].some((each) => each.at !== at && (crosses(box, light(each.at))
      || (each.box && (crosses(each.box, box) || crosses(each.box, light(at))))));
    return taken ? null : { box, bx, left, wide };
  }

  /** A new job's title and town by it in a box, decrypting into place, and its light lasting as long as they do;
   * where they have no room, it lands as a light. */
  words(arrival: Arrival) {
    const { at, words: text = "", element } = arrival;
    const room = this.room(at, text);
    if (!room) {
      arrival.named = false;
      return;
    }
    const { box: taken, bx, left, wide } = room;
    arrival.box = taken;
    element.classList.add("named");
    const [sx, ex] = [left ? -4 : 4, left ? bx + wide : bx];
    const words = document.createElement("div");
    words.className = "map-words";
    words.style.cssText = `--x: ${bx}px; --from: ${sx}px; --lead: ${Math.hypot(ex - sx, 10)}px;`
      + ` --tilt: ${Math.atan2(-10, ex - sx)}rad`;
    const box = document.createElement("span");
    words.append(box);
    element.append(words);
    tell(box, text, this.timers);
  }

  /** A light landing on the land of the place the map is aimed at, of its continent where one is picked: tried a
   * few times, as much of a place's box is sea. Named, as a new job is, by `title` and the country it lands in, and
   * only where it can be: a light with no name is no job (owner, 2026-12-07: "we should have dots with jobs
   * appearing that's it"). */
  pulse(title: string) {
    const { aim, continent } = this.props.current;
    if (this.full()) return;
    for (let tries = 0; tries < 12; tries++) {
      const at = { x: aim[0] + Math.random() * (aim[2] - aim[0]), y: aim[1] + Math.random() * (aim[3] - aim[1]) };
      const country = this.at(...this.toScreen(at.x, at.y));
      if (!country || (continent && country.continent !== continent)) continue;
      const words = `${title} · ${country.name}`.toUpperCase();
      if (this.room(at, words)) return this.plot(at, words);
    }
  }

  /** `run` in `ms`, unless the map has gone first. */
  later(run: () => void, ms: number) {
    const timer = window.setTimeout(() => {
      this.timers.delete(timer);
      run();
    }, ms);
    this.timers.add(timer);
  }
}

/** Whose the map's data is, under it: the towns are GeoNames', whose licence (CC BY 4.0) asks for the credit
 * where they are shown; the outlines Natural Earth's, free of any. */
export function Credit() {
  return (
    <p className="map-credit">
      {t.map.places} <a href="https://www.geonames.org/" target="_blank" rel="noreferrer">GeoNames</a>
      {" "}(<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>)
      {" · "}{t.map.outlines} <a href="https://www.naturalearthdata.com/" target="_blank" rel="noreferrer">Natural Earth</a>
    </p>
  );
}

export function IntelMap(props: Props) {
  const { aim, inset, awake, handle } = props;
  const root = useRef<HTMLDivElement>(null);
  const under = useRef<HTMLCanvasElement>(null);
  const glow = useRef<HTMLCanvasElement>(null);
  const moves = useRef<HTMLDivElement>(null);
  const cross = useRef<HTMLDivElement>(null);
  const current = useRef(props);
  const board = useRef<Board | null>(null);
  useLayoutEffect(() => {
    current.current = props;
  });

  // The board, its size, and what a pointer, a finger and a wheel do on it.
  useEffect(() => {
    const element = root.current!;
    const it = (board.current = new Board(under.current!, glow.current, moves.current!, cross.current!, current));
    const sized = new ResizeObserver(([entry]) => {
      if (entry) it.size(entry.contentRect.width, entry.contentRect.height);
    });
    sized.observe(element);
    const gone = () => {
      sized.disconnect();
      it.timers.forEach((timer) => clearTimeout(timer));
    };
    if (!current.current.onPick) return gone;

    const down = new Map<number, [number, number]>();
    let moved = 0;
    let lately: [at: number, x: number, y: number, closer: number][] = [];
    const local = (event: PointerEvent | WheelEvent): [number, number] => {
      const box = element.getBoundingClientRect();
      return [event.clientX - box.left, event.clientY - box.top];
    };
    const hover = (country: Country | null) => {
      if (country === it.hover) return;
      it.hover = country;
      it.dirty = true;
      it.wake();
      element.style.cursor = country ? "pointer" : "";
      current.current.onHover?.(country);
    };
    /** The middle of the fingers down, and how far apart the first two are: one is its own middle. */
    const grip = (): [middle: [number, number], wide: number] => {
      const [a, b = a] = [...down.values()] as [[number, number], [number, number]?];
      return [[(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], Math.hypot(a[0] - b[0], a[1] - b[1])];
    };
    /** How fast the fingers have moved the map lately: not at all, once they have stopped. */
    const speed = (now: number): Speed => {
      lately = lately.filter(([at]) => now - at < LATELY);
      const [first, last] = [lately[0], lately[lately.length - 1]];
      if (!first || !last || now <= first[0]) return [0, 0, 0];
      return [1, 2, 3].map((each) => (last[each]! - first[each]!) / (now - first[0])) as Speed;
    };
    const press = (event: PointerEvent) => {
      element.setPointerCapture(event.pointerId);
      down.set(event.pointerId, local(event));
      // One that stops a map carried on by a flick is no tap, nor is a second finger.
      moved = it.halt() || down.size > 1 ? 99 : 0;
      lately = [];
    };
    const drag = (event: PointerEvent) => {
      const [x, y] = local(event);
      if (event.pointerType === "mouse") {
        it.pointer = [x, y];
        it.point();
      }
      if (!down.has(event.pointerId)) {
        if (event.pointerType === "mouse") hover(it.at(x, y));
        return;
      }
      const [from, wide] = grip();
      down.set(event.pointerId, [x, y]);
      const [to, wider] = grip();
      moved += down.size > 1 ? 99 : Math.hypot(to[0] - from[0], to[1] - from[1]);
      if (moved <= 5) return;
      it.hold(from, to, wide && wider ? wider / wide : 1);
      lately.push([event.timeStamp, ...to, Math.log(it.cam.k)]);
      it.speed = speed(event.timeStamp);
    };
    const lift = (event: PointerEvent) => {
      if (!down.delete(event.pointerId)) return;
      it.speed = speed(event.timeStamp);
      lately = [];
      if (event.type !== "pointerup") return;
      if (moved <= 5) current.current.onPick?.(it.at(...local(event)));
      else if (!down.size) it.coast();
    };
    const leave = () => {
      it.pointer = null;
      it.point();
      hover(null);
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      // Two fingers spread on a trackpad come as a wheel with Ctrl held, a few px at a time.
      it.zoom(Math.exp(-event.deltaY * (event.deltaMode ? 0.05 : event.ctrlKey ? 0.01 : 0.0016)), local(event));
    };
    element.addEventListener("pointerdown", press);
    element.addEventListener("pointermove", drag);
    element.addEventListener("pointerup", lift);
    element.addEventListener("pointercancel", lift);
    element.addEventListener("pointerleave", leave);
    element.addEventListener("wheel", wheel, { passive: false });
    return () => {
      gone();
      element.removeEventListener("pointerdown", press);
      element.removeEventListener("pointermove", drag);
      element.removeEventListener("pointerup", lift);
      element.removeEventListener("pointercancel", lift);
      element.removeEventListener("pointerleave", leave);
      element.removeEventListener("wheel", wheel);
    };
  }, []);

  // Another theme: the board in its colours, where the stylesheet gives it others (the landing page's).
  const { choice } = useTheme();
  const toned = useRef(choice);
  useEffect(() => {
    if (toned.current === choice) return;
    toned.current = choice;
    board.current?.retone();
  }, [choice]);

  // A new place to show: glided to, or there at once for somebody who asked for less motion.
  const aimed = [...aim, ...(inset ?? [])].join();
  useEffect(() => {
    const it = board.current;
    if (!it?.w) return;
    // Not yet seen, as while the panels over it are measured, it is simply there.
    if (it.shown.map) it.glide(it.fit(), GLIDE, START);
    else it.size(it.w, it.h);
  }, [aimed]);

  // The places a tap goes into from here pulse three times as a level is shown, once its counts are in, and are
  // then let go; for somebody who asked for less motion they stay lit, still.
  const { view, country, continent, named, onPick } = props;
  const counted = !!view;
  useEffect(() => {
    const it = board.current;
    if (!it?.glow || !counted || country) return;
    it.light();
    return () => it.unlight();
  }, [country, continent, counted]);

  // What is picked and the counts change what stays put.
  useEffect(() => {
    const it = board.current;
    if (!it) return;
    it.dirty = true;
    it.wake();
  }, [country, continent, named]);
  useEffect(() => {
    const it = board.current;
    if (!it) return;
    // None as well: the painter is the visit's, and may have another map's.
    const spots = new Float32Array((view?.spots.length ?? 0) * 3);
    view?.spots.forEach((spot, at) => spots.set(spot, at * 3));
    paintTowns(spots);
    it.dirty = true;
    it.wake();
  }, [view]);

  // Frames while awake and the camera moves or the map has changed; none once it is still, until something wakes
  // it. What moves on it is the compositor's.
  useEffect(() => {
    const it = board.current;
    if (!it || !awake) return;
    let frame = 0;
    let last = 0;
    const tick = (now: number) => {
      frame = 0;
      if (!it.w || !it.frame(now, last ? now - last : 16.7)) {
        last = 0;
        return;
      }
      last = now;
      frame = requestAnimationFrame(tick);
    };
    it.wake = () => {
      frame ||= requestAnimationFrame(tick);
    };
    it.wake();
    return () => {
      cancelAnimationFrame(frame);
      it.wake = () => undefined;
    };
  }, [awake]);

  useImperativeHandle(handle, () => ({
    plot(at, words, from) {
      const it = board.current;
      if (!it?.w || still()) return;
      const box = root.current!.getBoundingClientRect();
      it.plot(at, words, from && [from.x + from.width / 2 - box.left, from.y + from.height / 2 - box.top]);
    },
    pulse(title) {
      const it = board.current;
      if (it?.w && !still()) it.pulse(title);
    },
  }), []);

  // The map; the scan going down it, where its words are; the new jobs; and the crosshairs.
  return (
    <div ref={root} className="intel-map" aria-hidden="true">
      <canvas ref={under} />
      {onPick ? <canvas ref={glow} className="map-edges" /> : null}
      {named ? <i className="map-scan" /> : null}
      <div ref={moves} />
      <div ref={cross} className="map-cross" hidden><i /><i /><span /></div>
    </div>
  );
}
