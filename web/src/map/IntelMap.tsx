/** The map on the intel board (owner, 2026-12-05: "like in a spy movie or in a secret army facility ... use the
 * purple as the outlines of the map, countries, continents and labels"): the countries outlined in the purple on
 * a board that is always dark, each filled by how many of the jobs it has, the towns they are in as
 * lights, and each new job arriving as a ring with its words scrambling into place, flown in from the pipeline
 * where it has one. What stays put is one canvas, painted only when it changes (2026-12-06, when the map was most
 * of a phone's main thread): while the camera moves it is moved after it by the compositor, and painted again
 * where it no longer covers the board sharply. What moves on it is elements the compositor moves. Asleep, or
 * with nothing moving, it draws nothing. */
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, type Ref } from "react";

import { count, t } from "../i18n";
import { useTheme } from "../theme";
import type { MapView, Ping } from "./live";
import type { Box, Country, World } from "./world";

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

type Camera = { x: number; y: number; k: number; ox: number; oy: number };
/** `box`: where its words are on the screen, once they are. */
type Arrival = { at: Point; words?: string; named: boolean; element: HTMLElement; box?: Box };

/** The board's colours, each "r, g, b", as the stylesheet sets them where it is (`map.css`): the purple, the
 * lines and names drawn in it, what has just arrived, and the edge round a name. Read from there, never typed here
 * as well: the map page's board is dark in either theme, the landing page's light in the light one (owner,
 * 2026-12-23: "the map is still dark"). */
type Tones = { purple: string; line: string; hot: string; ink: string; grid: string };
function tonesOf(element: Element): Tones {
  const style = getComputedStyle(element);
  const tone = (name: string) => style.getPropertyValue(name).trim();
  return { purple: tone("--accent-rgb"), line: tone("--m-line"), hot: tone("--m-hot"), ink: tone("--m-ink"),
           grid: tone("--m-grid") || "0.1" };
}
// The device's own letters, as the page's (`--font-body` in styles.css).
const FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, system-ui, "Helvetica Neue", Arial, sans-serif';
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&@/<>*+=";
/** A new job's flight in from the pipeline, in ms; its ring and its words are `map.css`'s. */
const FLIGHT = 800;
/** The towns' lights: a glow, a body and a core, each a colour (the purple, the lines', what arrived) at a
 * strength and a share of the light's size, each laid over the map once however many towns' it covers, and added
 * to the others. */
const GLOW = [0.2, 2] as const;
const BODY = [0.55, 1] as const;
const CORE = [0.9, 0.32] as const;
/** The painted map, moved after the camera, is painted again once it is this much bigger than it was painted,
 * or no longer covers the board, but no sooner than `REPAINT` ms after the last; and once the camera has been still
 * for `SETTLE` ms. */
const SHARP = 1.5;
const REPAINT = 120;
const SETTLE = 150;
/** Closest in: a unit is some 40 km, so a small country fills a phone. */
const NEAREST = 90;
/** The towns in a square this many of the board's pixels across are one light: as many lights as the board has
 * room for, however many towns have jobs (2026-12-06). */
const MERGE = 4;

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A light's size by its jobs, in the board's pixels: two thirds of what it was (owner, 2026-12-05: "make the
 * dots a little smaller"). The sheet holds it in quarter pixels from the smallest, a town of one job. */
const lightStep = (jobs: number) => Math.max(0, Math.round((Math.min(8, 0.8 + Math.log2(1 + jobs)) - 1.8) * 4));

/** Every size of light drawn once, solid, side by side, at the board's pixel ratio, in two rows: its glow, and its
 * body with its core inside it, each already at its strength over the glow's. A town is then two copies out of it,
 * where three circles each were most of what a repaint cost (2026-12-06). */
function lightSheet(dpr: number, tones: Tones): { sheet: HTMLCanvasElement; from: number[]; cell: number[] } {
  const sizes = Array.from({ length: lightStep(Infinity) + 1 }, (_, step) => 1.8 + step / 4);
  const cell = sizes.map((size) => Math.ceil((4 * size + 2) * dpr));
  const from = cell.map((_, step) => cell.slice(0, step).reduce((sum, each) => sum + each, 0));
  const sheet = document.createElement("canvas");
  sheet.width = from[from.length - 1]! + cell[cell.length - 1]!;
  sheet.height = cell[cell.length - 1]! * 2;
  const s = sheet.getContext("2d")!;
  const added = (...layers: (readonly [string, number])[]) => `rgb(${[0, 1, 2].map((at) => Math.min(255,
    layers.reduce((sum, [colour, alpha]) => sum + Number(colour.split(",")[at]) * alpha, 0))).join()})`;
  const body = [tones.line, BODY[0]] as const;
  const core = [tones.hot, CORE[0]] as const;
  const discs: [number, string, number][] = [[0, `rgb(${tones.purple})`, GLOW[1]], [1, added(body), BODY[1]],
                                             [1, added(body, core), CORE[1]]];
  for (const [row, colour, grow] of discs) {
    s.fillStyle = colour;
    sizes.forEach((size, step) => {
      s.beginPath();
      s.arc(from[step]! + cell[step]! / 2, (row + 0.5) * sheet.height / 2, Math.max(0.6, size * grow) * dpr, 0, Math.PI * 2);
      s.fill();
    });
  }
  return { sheet, from, cell };
}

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

/** Whether two boxes on the screen overlap. */
const crosses = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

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

class Board {
  cam: Camera = { x: 500, y: 250, k: 1, ox: 0, oy: 0 };
  goal: Camera | null = null;
  /** The camera the map below was painted at, and when. */
  painted: Camera | null = null;
  paintedAt = -Infinity;
  /** When a drag, a pinch or the wheel last moved the camera. */
  touched = -Infinity;
  w = 0;
  h = 0;
  dpr = 1;
  tones: Tones;
  lights: ReturnType<typeof lightSheet>;
  /** Where a layer of the lights is put together before it is laid over the map. */
  scratch = document.createElement("canvas");
  hit = document.createElement("canvas").getContext("2d")!;
  arrivals = new Set<Arrival>();
  timers = new Set<number>();
  hover: Country | null = null;
  pointer: [number, number] | null = null;
  /** What the map shows has changed: the counts, the place picked, the country pointed at. */
  dirty = true;
  widths = new Map<string, number>();
  /** Asks for frames again, after a time with nothing moving: set by the map while it is awake. */
  wake: () => void = () => undefined;
  /** The places a tap goes into, lit round their edges on a layer of their own (`edges`): from when a level is
   * shown until they have pulsed; painted once the camera is still, at the camera `edged`, and moved after it by
   * the compositor after that. */
  lit = false;
  edged: Camera | null = null;
  glowing: Animation | null = null;

  /** The map, the edges of the places a tap goes into over it, the new jobs over them and the crosshairs. */
  constructor(readonly under: HTMLCanvasElement, readonly glow: HTMLCanvasElement | null, readonly moves: HTMLElement,
              readonly cross: HTMLElement, readonly props: { current: Props }) {
    this.tones = tonesOf(under);
    this.lights = lightSheet(1, this.tones);
  }

  /** The theme changed: its colours read again, and the map painted in them. */
  retone() {
    this.tones = tonesOf(this.under);
    this.lights = lightSheet(this.dpr, this.tones);
    this.dirty = true;
    this.wake();
  }

  get world() {
    return this.props.current.world;
  }

  size(w: number, h: number) {
    this.w = w;
    this.h = h;
    const dpr = Math.min(2, devicePixelRatio || 1);
    if (dpr !== this.dpr) this.lights = lightSheet(dpr, this.tones);
    this.dpr = dpr;
    for (const canvas of [this.under, this.scratch]) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    // The edges at the page's own pixels: a line of light needs no more, and at the device's it cost a slowed
    // phone 113 ms at the world's view, at the page's 82 (2026-12-07).
    if (this.glow) [this.glow.width, this.glow.height] = [Math.round(w), Math.round(h)];
    this.cam = this.fit();
    this.goal = null;
    this.painted = null;
    this.edged = null;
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

  toWorld(sx: number, sy: number): [number, number] {
    const { cam } = this;
    return [(sx - cam.ox) / cam.k + cam.x, (sy - cam.oy) / cam.k + cam.y];
  }

  /** The country at this point of the board, if any. */
  at(sx: number, sy: number): Country | null {
    const [x, y] = this.toWorld(sx, sy);
    return this.world.countries.find((country) => country.id && country.box[0] <= x && x <= country.box[2]
      && country.box[1] <= y && y <= country.box[3] && this.hit.isPointInPath(country.shape, x, y)) ?? null;
  }

  /** Move the camera now, kept on the map: a drag, a wheel, a pinch. */
  move(x: number, y: number, k: number) {
    this.cam = { ...this.cam, x: Math.min(this.world.width, Math.max(0, x)),
                 y: Math.min(this.world.height, Math.max(0, y)), k: this.within(k) };
    this.goal = null;
    this.touched = performance.now();
    this.wake();
  }

  /** Zoom by `by` round a point of the board, which stays where it is. */
  zoom(by: number, sx: number, sy: number) {
    const [x, y] = this.toWorld(sx, sy);
    const k = this.within(this.cam.k * by);
    this.move(x - (sx - this.cam.ox) / k, y - (sy - this.cam.oy) / k, k);
  }

  width(text: string, context: CanvasRenderingContext2D): number {
    const key = `${context.font}|${context.letterSpacing}|${text}`;
    let width = this.widths.get(key);
    if (width === undefined) this.widths.set(key, (width = context.measureText(text).width));
    return width;
  }

  /** What stays put, painted below as the camera `cam` shows it: the grid, the countries, the towns, the target
   * and the names. */
  paint(cam: Camera) {
    const { view, country: picked = null, continent = null, named: words } = this.props.current;
    const { world, dpr, hover, w, h } = this;
    const { purple: PURPLE, line: LINE, hot: HOT, ink: INK } = this.tones;
    this.painted = cam;
    this.paintedAt = performance.now();
    this.dirty = false;
    this.under.style.transform = "";
    const s = this.under.getContext("2d")!;
    s.setTransform(1, 0, 0, 1, 0, 0);
    s.clearRect(0, 0, this.under.width, this.under.height);
    const px = 1 / cam.k;
    s.setTransform(cam.k * dpr, 0, 0, cam.k * dpr, (cam.ox - cam.x * cam.k) * dpr, (cam.oy - cam.y * cam.k) * dpr);

    s.beginPath();
    for (const x of world.grid.x) {
      s.moveTo(x, 0);
      s.lineTo(x, world.height);
    }
    for (const y of world.grid.y) {
      s.moveTo(0, y);
      s.lineTo(world.width, y);
    }
    s.setLineDash([2 * px, 6 * px]);
    s.lineWidth = px;
    s.strokeStyle = `rgba(${LINE}, ${this.tones.grid})`;
    s.stroke();
    s.setLineDash([]);

    const counts = view?.countries ?? {};
    const most = Math.max(1, ...Object.values(counts));
    for (const country of world.countries) {
      const jobs = counts[country.id] ?? 0;
      let a = jobs ? 0.06 + 0.3 * Math.sqrt(jobs / most) : 0.025;
      if (hover?.continent && country.continent === hover.continent) a += 0.04;
      if (country.id === picked || (continent && country.continent === continent)) a += 0.06;
      if (country === hover) a += 0.14;
      s.fillStyle = `rgba(${PURPLE}, ${a})`;
      s.fill(country.shape);
    }
    s.lineWidth = 0.7 * px;
    s.strokeStyle = `rgba(${LINE}, 0.45)`;
    s.stroke(world.outline);
    const lit = [hover, world.countries.find((country) => country.id === picked)];
    for (const country of new Set(lit)) {
      if (!country) continue;
      s.lineWidth = 3 * px;
      s.strokeStyle = `rgba(${PURPLE}, 0.55)`;
      s.stroke(country.shape);
      s.lineWidth = 1.1 * px;
      s.strokeStyle = `rgba(${HOT}, 0.9)`;
      s.stroke(country.shape);
    }

    // The towns on the board, as lights: the glows put together, and laid over the map at their strength; then the
    // bodies and cores, the brighter kept where they meet, laid over it as they are. Each disc a copy from the
    // sheet, to the device's pixel. The towns in one `MERGE` square are one light, at the busiest (the first: the
    // server sends them busiest first), of all their jobs: a paint is the board's size, not the jobs' count, where
    // 6,000 towns in Europe were 6,000 copies a layer on a phone and are 1,500 (2026-12-06).
    const { sheet, from, cell } = this.lights;
    const row = sheet.height / 2;
    const merged = new Map<number, [number, number, number]>();
    for (const [x, y, jobs] of view?.spots ?? []) {
      const [sx, sy] = this.toScreen(x, y, cam);
      if (sx < -16 || sy < -16 || sx > w + 16 || sy > h + 16) continue;
      const square = Math.floor((sy + 16) / MERGE) * 4096 + Math.floor((sx + 16) / MERGE);
      if (!merged.has(square)) merged.set(square, [sx, sy, jobs]);
    }
    const spots = [...merged.values()].map(([sx, sy, jobs]): [number, number, number] => {
      const step = lightStep(jobs);
      const size = cell[step]!;
      return [step, Math.round(sx * dpr - size / 2), Math.round(sy * dpr - row / 2 + Math.floor((row - size) / 2))];
    });
    const g = this.scratch.getContext("2d")!;
    s.setTransform(1, 0, 0, 1, 0, 0);
    s.globalCompositeOperation = "lighter";
    [GLOW[0], 1].forEach((alpha, layer) => {
      g.clearRect(0, 0, this.scratch.width, this.scratch.height);
      g.globalCompositeOperation = layer ? "lighten" : "source-over";
      for (const [step, dx, dy] of spots) {
        const size = cell[step]!;
        g.drawImage(sheet, from[step]!, layer * row + Math.floor((row - size) / 2), size, size, dx, dy, size, size);
      }
      s.globalAlpha = alpha;
      s.drawImage(this.scratch, 0, 0);
    });
    s.globalAlpha = 1;
    s.globalCompositeOperation = "source-over";
    s.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Brackets round the country picked: the target.
    const target = picked ? world.countries.find((country) => country.id === picked) : null;
    if (target) {
      const [x0, y0] = this.toScreen(target.box[0], target.box[1], cam);
      const [x1, y1] = this.toScreen(target.box[2], target.box[3], cam);
      const arm = Math.min(14, (x1 - x0) / 3, (y1 - y0) / 3);
      s.beginPath();
      const corners: [number, number, number, number][] = [[x0 - 6, y0 - 6, 1, 1], [x1 + 6, y0 - 6, -1, 1],
                                                           [x0 - 6, y1 + 6, 1, -1], [x1 + 6, y1 + 6, -1, -1]];
      for (const [x, y, dx, dy] of corners) {
        s.moveTo(x + dx * arm, y);
        s.lineTo(x, y);
        s.lineTo(x, y + dy * arm);
      }
      s.lineWidth = 1.4;
      s.strokeStyle = `rgba(${HOT}, 0.85)`;
      s.stroke();
    }
    if (!words) return;

    // The names, in the board's own pixels: the continents' when the whole world is in view, else every
    // country's that fits inside it, the busiest first; the picked one and the one pointed at always, with
    // their count.
    s.textAlign = "center";
    s.textBaseline = "middle";
    s.lineJoin = "round";
    const far = cam.k * world.width < 1800;
    const write = (text: string, x: number, y: number, colour: string) => {
      s.lineWidth = 3;
      s.strokeStyle = `rgba(${INK}, 0.85)`;
      s.strokeText(text, x, y);
      s.fillStyle = colour;
      s.fillText(text, x, y);
    };
    if (far) {
      s.font = `600 11px ${FONT}`;
      s.letterSpacing = "0.4em";
      for (const continent of world.continents) {
        const [x, y] = this.toScreen((continent.box[0] + continent.box[2]) / 2, (continent.box[1] + continent.box[3]) / 2,
                                     cam);
        write(continent.name.toUpperCase(), x, y, `rgba(${LINE}, 0.55)`);
      }
    }
    s.font = `600 10px ${FONT}`;
    s.letterSpacing = "0.14em";
    const taken: Box[] = [];
    const order = world.countries.filter((country) => country.id)
      .sort((a, b) => (counts[b.id] ?? 0) - (counts[a.id] ?? 0));
    for (const country of [...lit.filter((each): each is Country => !!each), ...order]) {
      const named = country === hover || country.id === picked;
      const text = country.name.toUpperCase();
      const wide = this.width(text, s);
      if (!named && (far || (country.box[2] - country.box[0]) * cam.k < wide * 1.15)) continue;
      const [x, y] = this.toScreen(...country.label, cam);
      const box: Box = [x - wide / 2 - 4, y - 8, x + wide / 2 + 4, y + (named ? 22 : 8)];
      if (taken.some((other) => crosses(box, other))) continue;
      taken.push(box);
      write(text, x, y, named ? `rgba(${HOT}, 0.98)` : `rgba(${LINE}, 0.7)`);
      if (named) write(t.map.jobsHere(count(counts[country.id] ?? 0)), x, y + 14, `rgba(${LINE}, 0.9)`);
    }
    s.letterSpacing = "0px";
  }

  /** The places a tap goes into from here, lit round their edges on a layer of their own, which pulses a few
   * times as a level is shown (owner, 2026-12-07: "users probably can't percieve or know its interactable ...
   * continents on the whole map ... pulsing on the outline"): from the world, the continents with jobs, each one
   * shape, its edge just outside its coast; from a continent, its countries with jobs, each its own. Painted with
   * the map while it pulses, and not at all after. */
  edges() {
    const { glow, world, cam } = this;
    const { view, country: picked = null, continent = null } = this.props.current;
    if (!glow || !view) return;
    this.edged = cam;
    glow.style.transform = "";
    const g = glow.getContext("2d")!;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, glow.width, glow.height);
    if (still()) glow.style.opacity = "0.6";
    else if (!this.glowing) {
      this.glowing = glow.animate([{ opacity: 0 }, { opacity: 0.9, offset: 0.35 }, { opacity: 0 }],
                                  { duration: 1500, iterations: 3, easing: "ease-in-out" });
      this.glowing.onfinish = () => this.unlight();
    }
    const counts = view.countries;
    const busy = new Set(world.countries.filter((each) => counts[each.id]).map((each) => each.continent));
    const lit = picked ? [] : world.countries.filter((each) => (continent
      ? each.continent === continent && counts[each.id] : busy.has(each.continent)));
    g.setTransform(cam.k, 0, 0, cam.k, cam.ox - cam.x * cam.k, cam.oy - cam.y * cam.k);
    // One line, not a glow round it as well: a wide stroke of every outline was 295 ms on a slowed phone, three
    // times the map's own paint (2026-12-07). The world's view draws the coarse outlines: the fine ones were 80 ms
    // more as the map opened, for a line five pixels wide.
    const shapes = lit.map((each) => continent ? each.shape : each.far);
    g.lineJoin = "round";
    g.lineWidth = (continent ? 2.5 : 5) / cam.k;
    g.strokeStyle = `rgba(${this.tones.hot}, 0.95)`;
    for (const shape of shapes) g.stroke(shape);
    if (continent) return;
    // A continent's countries' own borders inside it rubbed out, and the inner half of its coast: one edge.
    g.globalCompositeOperation = "destination-out";
    for (const shape of shapes) g.fill(shape);
    g.globalCompositeOperation = "source-over";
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
    if (!glow || !this.edged) return;
    this.edged = null;
    glow.style.opacity = "";
    glow.getContext("2d")!.clearRect(0, 0, glow.width, glow.height);
  }

  /** The map below moved and scaled by the compositor to show the camera: whether it then covers the board, no
   * more than `SHARP` times the size it was painted at. */
  place(): boolean {
    const { painted: p, w, h } = this;
    if (!p) return false;
    const [x, y, r] = this.moved(this.under, p);
    return r <= SHARP * 1.01 && x <= 1 && y <= 1 && x + r * w >= w - 1 && y + r * h >= h - 1;
  }

  /** A layer painted at the camera `p` moved and scaled by the compositor to show this one: by how much. */
  moved(layer: HTMLElement, p: Camera): [number, number, number] {
    const { cam } = this;
    const r = cam.k / p.k;
    const x = (p.x - cam.x) * cam.k + cam.ox - r * p.ox;
    const y = (p.y - cam.y) * cam.k + cam.oy - r * p.oy;
    layer.style.transform = `translate(${x}px, ${y}px) scale(${r})`;
    return [x, y, r];
  }

  /** Where to paint while the camera moves: on a glide out, where it will be once it shows half as much again, or
   * its end, so the map covers the board until it is there; else where it is, and a glide in stays covered. */
  ahead(): Camera {
    const { cam, goal } = this;
    if (!goal || goal.k >= cam.k) return cam;
    const e = Math.log(SHARP) / Math.log(cam.k / goal.k);
    return e >= 1 ? goal : toward(cam, goal, e);
  }

  /** One frame: the camera a step along its glide, the map moved after it or painted again, and what is on it
   * moved with it. Whether the camera is still moving, and so wants the next frame. */
  frame(now: number, gap: number): boolean {
    const { goal } = this;
    if (goal) {
      const next = toward(this.cam, goal, 1 - 0.84 ** Math.min(6, gap / 16.7));
      const there = Math.abs(goal.k / next.k - 1) < 0.002 && Math.hypot((goal.x - next.x) * next.k,
        (goal.y - next.y) * next.k, goal.ox - next.ox, goal.oy - next.oy) < 0.4;
      this.cam = there ? goal : next;
      if (there) this.goal = null;
    }
    const moving = !!this.goal || now - this.touched < SETTLE;
    let painted = false;
    if (!moving) {
      if ((painted = this.dirty || this.painted !== this.cam)) this.paint(this.cam);
    } else if (!this.place() && now - this.paintedAt >= REPAINT) {
      this.paint(this.ahead());
      this.place();
    }
    // The edges: never painted while the camera moves, only moved after it, and painted once it is still, in a
    // frame of their own (2026-12-07: painted with the map, a glide on a slowed phone went from 42 frames a
    // second to 32).
    if (this.glow && this.edged && this.edged !== this.cam) this.moved(this.glow, this.edged);
    const edging = this.lit && !moving && this.edged !== this.cam;
    if (edging && !painted) this.edges();

    for (const arrival of this.arrivals) this.put(arrival);
    this.point();
    return moving || (edging && painted);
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
    const wide = this.width(text, this.hit) + 14;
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
    const press = (event: PointerEvent) => {
      element.setPointerCapture(event.pointerId);
      down.set(event.pointerId, local(event));
      moved = 0;
    };
    const drag = (event: PointerEvent) => {
      const [x, y] = local(event);
      if (event.pointerType === "mouse") {
        it.pointer = [x, y];
        it.point();
      }
      const before = down.get(event.pointerId);
      if (!before) {
        if (event.pointerType === "mouse") hover(it.at(x, y));
        return;
      }
      if (down.size === 2) {
        const [[ax, ay], [bx, by]] = [...down.values()] as [[number, number], [number, number]];
        down.set(event.pointerId, [x, y]);
        const [[cx, cy], [dx, dy]] = [...down.values()] as [[number, number], [number, number]];
        it.zoom(Math.hypot(cx - dx, cy - dy) / Math.max(1, Math.hypot(ax - bx, ay - by)), (cx + dx) / 2, (cy + dy) / 2);
        moved = 99;
        return;
      }
      down.set(event.pointerId, [x, y]);
      moved += Math.hypot(x - before[0], y - before[1]);
      if (moved > 5) it.move(it.cam.x - (x - before[0]) / it.cam.k, it.cam.y - (y - before[1]) / it.cam.k, it.cam.k);
    };
    const lift = (event: PointerEvent) => {
      const was = down.delete(event.pointerId);
      if (was && moved <= 5 && event.type === "pointerup") current.current.onPick?.(it.at(...local(event)));
    };
    const leave = () => {
      it.pointer = null;
      it.point();
      hover(null);
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      it.zoom(Math.exp(-event.deltaY * (event.deltaMode ? 0.05 : 0.0016)), ...local(event));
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
    it.goal = it.fit();
    if (still()) [it.cam, it.goal] = [it.goal, null];
    it.wake();
  }, [aimed]);

  // The places a tap goes into from here pulse three times as a level is shown, once its counts are in, and are
  // then let go; for somebody who asked for less motion they stay lit, still.
  const { view, world, country, continent, named, onPick } = props;
  const counted = !!view;
  useEffect(() => {
    const it = board.current;
    if (!it?.glow || !counted || country) return;
    it.light();
    return () => it.unlight();
  }, [country, continent, counted]);

  // The counts, the world and what is picked change what stays put.
  useEffect(() => {
    const it = board.current;
    if (!it) return;
    it.dirty = true;
    it.wake();
  }, [view, world, country, continent, named]);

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
