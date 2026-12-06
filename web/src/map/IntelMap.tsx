/** The map on the intel board (owner, 2026-12-05: "like in a spy movie or in a secret army facility ... use the
 * purple as the outlines of the map, countries, continents and labels"): the countries outlined in the purple on
 * a board that is always dark, each filled by how many of the jobs it has, the towns they are in as
 * lights, and each new job arriving as a ring with its words scrambling into place, flown in from the pipeline
 * where it has one. One canvas: what stays put is drawn into a layer of its own only when it changes (the
 * camera, the counts, the country under the pointer), and each frame lays that layer down and draws what
 * moves over it. Asleep, it draws nothing. */
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, type Ref } from "react";

import { count, t } from "../i18n";
import type { MapView, Ping } from "./live";
import type { Box, Country, World } from "./world";

export type MapHandle = { plot: (ping: Ping, from?: DOMRect) => void };
/** What the panels over the board cover, so a place is fitted into the rest: top, right, bottom, left (px). */
export type Inset = [number, number, number, number];

type Props = {
  world: World;
  view: MapView | null;
  /** The box the camera glides to: a country's, a continent's, the world's. */
  aim: Box;
  inset?: Inset;
  /** Fill the board with the box rather than fit it whole: the landing page's backdrop. */
  cover?: boolean;
  /** The country picked, or the continent: apart, as Asia and American Samoa are both "AS". */
  country?: string | null;
  continent?: string | null;
  /** Whether the map's words are written, the places' names and each new job's, or it is lines and lights alone:
   * the landing page's, faint behind its hero. */
  named?: boolean;
  fps?: number;
  awake: boolean;
  /** Without it the map is a picture: nothing to point at, drag or tap. */
  onPick?: (country: Country | null) => void;
  onHover?: (country: Country | null) => void;
  handle?: Ref<MapHandle>;
};

type Camera = { x: number; y: number; k: number; ox: number; oy: number };
type Arrival = { ping: Ping; at: number; named: boolean; from?: [number, number] };

const PURPLE = "139, 61, 255";
const LINE = "186, 140, 255";
const HOT = "238, 228, 255";
const INK = "7, 5, 16";
const MONO = '"Cascadia Code", "SF Mono", Consolas, "Liberation Mono", monospace';
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&@/<>*+=";
/** A new job's ring, its words, the flight in from the pipeline and the scan down the board, in ms. */
const RING = 2400;
const WORDS = 4200;
const FLIGHT = 800;
const SWEEP = 7000;
/** The most new jobs named on the board at once: more is a pile of words. */
const NAMED = 3;
/** Closest in: a unit is some 40 km, so a small country fills a phone. */
const NEAREST = 90;

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Some of a text in random letters, fewer as `done` goes from 0 to 1: words decrypting. */
export function scramble(text: string, done: number): string {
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
  w = 0;
  h = 0;
  dpr = 1;
  layer = document.createElement("canvas");
  hit = document.createElement("canvas").getContext("2d")!;
  arrivals: Arrival[] = [];
  hover: Country | null = null;
  pointer: [number, number] | null = null;
  dirty = true;
  widths = new Map<string, number>();

  constructor(readonly canvas: HTMLCanvasElement, readonly props: { current: Props }) {}

  get world() {
    return this.props.current.world;
  }

  size(w: number, h: number) {
    this.w = w;
    this.h = h;
    this.dpr = Math.min(2, devicePixelRatio || 1);
    for (const canvas of [this.canvas, this.layer]) {
      canvas.width = Math.round(w * this.dpr);
      canvas.height = Math.round(h * this.dpr);
    }
    this.cam = this.fit();
    this.goal = null;
    this.dirty = true;
  }

  /** The camera that shows the box the page aims at, in the room the panels leave. */
  fit(): Camera {
    const { aim, inset = [0, 0, 0, 0], cover } = this.props.current;
    const [top, right, bottom, left] = inset;
    const w = Math.max(1, this.w - left - right);
    const h = Math.max(1, this.h - top - bottom);
    const k = (cover ? Math.max : Math.min)(w / (aim[2] - aim[0]), h / (aim[3] - aim[1])) * (cover ? 1 : 0.92);
    return { x: (aim[0] + aim[2]) / 2, y: (aim[1] + aim[3]) / 2, k: this.within(k), ox: left + w / 2, oy: top + h / 2 };
  }

  /** As far out as the whole world, as far in as `NEAREST`. */
  within(k: number): number {
    return Math.min(NEAREST, Math.max(Math.min(this.w / this.world.width, this.h / this.world.height) * 0.9, k));
  }

  toScreen(x: number, y: number): [number, number] {
    const { cam } = this;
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
    this.dirty = true;
  }

  /** Zoom by `by` round a point of the board, which stays where it is. */
  zoom(by: number, sx: number, sy: number) {
    const [x, y] = this.toWorld(sx, sy);
    const k = this.within(this.cam.k * by);
    this.move(x - (sx - this.cam.ox) / k, y - (sy - this.cam.oy) / k, k);
  }

  width(text: string, context: CanvasRenderingContext2D): number {
    const key = `${context.font}|${text}`;
    let width = this.widths.get(key);
    if (width === undefined) this.widths.set(key, (width = context.measureText(text).width));
    return width;
  }

  /** What stays put, into the layer: the grid, the countries, the towns and the names. */
  paint() {
    const { view, country: picked = null, continent = null, named: words } = this.props.current;
    const { world, cam, dpr, hover } = this;
    const s = this.layer.getContext("2d")!;
    s.setTransform(1, 0, 0, 1, 0, 0);
    s.clearRect(0, 0, this.layer.width, this.layer.height);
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
    s.strokeStyle = `rgba(${LINE}, 0.1)`;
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

    // The towns, as lights: a glow, a body and a core, each one path for all of them. Two thirds of the size
    // they were (owner, 2026-12-05: "make the dots a little smaller"), every town now drawn.
    const spots = view?.spots ?? [];
    s.globalCompositeOperation = "lighter";
    for (const [colour, grow] of [[`rgba(${PURPLE}, 0.2)`, 2], [`rgba(${LINE}, 0.55)`, 1], [`rgba(${HOT}, 0.9)`, 0.32]] as const) {
      s.beginPath();
      for (const [x, y, jobs] of spots) {
        const r = Math.max(0.6 * px, Math.min(8, 0.8 + Math.log2(1 + jobs)) * px * grow);
        s.moveTo(x + r, y);
        s.arc(x, y, r, 0, Math.PI * 2);
      }
      s.fillStyle = colour;
      s.fill();
    }
    s.globalCompositeOperation = "source-over";
    if (!words) return;

    // The names, in the board's own pixels: the continents' when the whole world is in view, else every
    // country's that fits inside it, the busiest first; the picked one and the one pointed at always, with
    // their count.
    s.setTransform(dpr, 0, 0, dpr, 0, 0);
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
      s.font = `600 11px ${MONO}`;
      s.letterSpacing = "0.4em";
      for (const continent of world.continents) {
        const [x, y] = this.toScreen((continent.box[0] + continent.box[2]) / 2, (continent.box[1] + continent.box[3]) / 2);
        write(continent.name.toUpperCase(), x, y, `rgba(${LINE}, 0.55)`);
      }
    }
    s.font = `600 10px ${MONO}`;
    s.letterSpacing = "0.14em";
    const taken: Box[] = [];
    const order = world.countries.filter((country) => country.id)
      .sort((a, b) => (counts[b.id] ?? 0) - (counts[a.id] ?? 0));
    for (const country of [...lit.filter((each): each is Country => !!each), ...order]) {
      const named = country === hover || country.id === picked;
      const text = country.name.toUpperCase();
      const wide = this.width(text, s);
      if (!named && (far || (country.box[2] - country.box[0]) * cam.k < wide * 1.15)) continue;
      const [x, y] = this.toScreen(...country.label);
      const box: Box = [x - wide / 2 - 4, y - 8, x + wide / 2 + 4, y + (named ? 22 : 8)];
      if (taken.some((other) => box[0] < other[2] && other[0] < box[2] && box[1] < other[3] && other[1] < box[3])) {
        continue;
      }
      taken.push(box);
      write(text, x, y, named ? `rgba(${HOT}, 0.98)` : `rgba(${LINE}, 0.7)`);
      if (named) write(t.map.jobsHere(count(counts[country.id] ?? 0)), x, y + 14, `rgba(${LINE}, 0.9)`);
    }
    s.letterSpacing = "0px";
  }

  /** One frame: the layer, then what moves over it. */
  frame(now: number, gap: number) {
    const { goal } = this;
    if (goal) {
      const e = 1 - 0.84 ** Math.min(6, gap / 16.7);
      const { cam } = this;
      const next = { x: cam.x + (goal.x - cam.x) * e, y: cam.y + (goal.y - cam.y) * e, k: cam.k * (goal.k / cam.k) ** e,
                     ox: cam.ox + (goal.ox - cam.ox) * e, oy: cam.oy + (goal.oy - cam.oy) * e };
      const there = Math.abs(goal.k / next.k - 1) < 0.002 && Math.hypot((goal.x - next.x) * next.k,
        (goal.y - next.y) * next.k, goal.ox - next.ox, goal.oy - next.oy) < 0.4;
      this.cam = there ? goal : next;
      if (there) this.goal = null;
      this.dirty = true;
    }
    if (this.dirty) {
      this.paint();
      this.dirty = false;
    }
    const c = this.canvas.getContext("2d")!;
    const { w, h, dpr } = this;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, this.canvas.width, this.canvas.height);
    c.drawImage(this.layer, 0, 0);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const motion = !still();

    // The scan, going down the board.
    if (motion) {
      const y = ((now % SWEEP) / SWEEP) * (h + 120) - 20;
      const trail = c.createLinearGradient(0, y - 100, 0, y);
      trail.addColorStop(0, `rgba(${PURPLE}, 0)`);
      trail.addColorStop(1, `rgba(${PURPLE}, 0.09)`);
      c.fillStyle = trail;
      c.fillRect(0, y - 100, w, 100);
      c.fillStyle = `rgba(${LINE}, 0.25)`;
      c.fillRect(0, y, w, 1);
    }

    // Brackets round the country picked: the target.
    const { country: picked } = this.props.current;
    const target = picked ? this.world.countries.find((country) => country.id === picked) : null;
    if (target) {
      const [x0, y0] = this.toScreen(target.box[0], target.box[1]);
      const [x1, y1] = this.toScreen(target.box[2], target.box[3]);
      const arm = Math.min(14, (x1 - x0) / 3, (y1 - y0) / 3);
      c.beginPath();
      const corners: [number, number, number, number][] = [[x0 - 6, y0 - 6, 1, 1], [x1 + 6, y0 - 6, -1, 1],
                                                           [x0 - 6, y1 + 6, 1, -1], [x1 + 6, y1 + 6, -1, -1]];
      for (const [x, y, dx, dy] of corners) {
        c.moveTo(x + dx * arm, y);
        c.lineTo(x, y);
        c.lineTo(x, y + dy * arm);
      }
      c.lineWidth = 1.4;
      c.strokeStyle = `rgba(${HOT}, 0.85)`;
      c.stroke();
    }

    // Crosshairs on the pointer, with where it is.
    if (this.pointer) {
      const [px, py] = this.pointer;
      c.fillStyle = `rgba(${LINE}, 0.14)`;
      c.fillRect(0, py, w, 1);
      c.fillRect(px, 0, 1, h);
      const [x, y] = this.toWorld(px, py);
      const lat = latitude(this.world, y);
      const lon = (x / this.world.width) * 360 - 180;
      c.font = `500 10px ${MONO}`;
      c.textAlign = "left";
      c.textBaseline = "top";
      c.fillStyle = `rgba(${LINE}, 0.8)`;
      c.fillText(`${Math.abs(lat).toFixed(2)}°${lat < 0 ? "S" : "N"} ${Math.abs(lon).toFixed(2)}°${lon < 0 ? "W" : "E"}`,
                 px + 10, py + 10);
    }

    // New jobs: flown in from the pipeline, then a ring going out, a core fading, and the words.
    this.arrivals = this.arrivals.filter((arrival) => now - arrival.at < (arrival.named ? WORDS : RING));
    c.font = `600 10px ${MONO}`;
    c.letterSpacing = "0.08em";
    c.textAlign = "left";
    c.textBaseline = "middle";
    for (const arrival of this.arrivals) {
      const [x, y] = this.toScreen(arrival.ping.x, arrival.ping.y);
      const age = now - arrival.at;
      if (age < 0) {
        if (!arrival.from) continue;
        const [fx, fy] = arrival.from;
        const t = 1 + age / FLIGHT;
        const lift = Math.min(160, Math.hypot(x - fx, y - fy) * 0.35);
        const along = (u: number): [number, number] => {
          const cx = (fx + x) / 2;
          const cy = (fy + y) / 2 - lift;
          return [(1 - u) ** 2 * fx + 2 * (1 - u) * u * cx + u * u * x, (1 - u) ** 2 * fy + 2 * (1 - u) * u * cy + u * u * y];
        };
        const head = along(t);
        const tail = along(Math.max(0, t - 0.35));
        const streak = c.createLinearGradient(tail[0], tail[1], head[0], head[1]);
        streak.addColorStop(0, `rgba(${LINE}, 0)`);
        streak.addColorStop(1, `rgba(${HOT}, 0.95)`);
        c.beginPath();
        for (let step = 0; step <= 12; step++) {
          const [sx, sy] = along(Math.max(0, t - 0.35) + (Math.min(t, 0.35) * step) / 12);
          if (step) c.lineTo(sx, sy);
          else c.moveTo(sx, sy);
        }
        c.lineWidth = 1.6;
        c.strokeStyle = streak;
        c.stroke();
        c.fillStyle = `rgba(${HOT}, 1)`;
        c.fillRect(head[0] - 1.5, head[1] - 1.5, 3, 3);
        continue;
      }
      // Somewhere off the board: flown to, past its edge, but nothing to ring or name here.
      if (x < 0 || x > w || y < 0 || y > h) continue;
      for (const lag of [0, 420]) {
        const t = (age - lag) / 1500;
        if (t < 0 || t > 1) continue;
        c.beginPath();
        c.arc(x, y, 3 + 26 * (1 - (1 - t) ** 3), 0, Math.PI * 2);
        c.lineWidth = 1.3;
        c.strokeStyle = `rgba(${HOT}, ${0.9 * (1 - t)})`;
        c.stroke();
      }
      const fade = Math.max(0, 1 - age / RING);
      c.beginPath();
      c.arc(x, y, 2.8, 0, Math.PI * 2);
      c.fillStyle = `rgba(${HOT}, ${fade})`;
      c.fill();
      if (!arrival.named) continue;
      const text = scramble(called(arrival.ping), age / 450);
      const wide = c.measureText(text).width + 14;
      const left = x + 18 + wide > w - 8;
      const bx = Math.max(8, Math.min(w - 8 - wide, left ? x - 18 - wide : x + 18));
      c.globalAlpha = Math.min(1, age / 120, (WORDS - age) / 600);
      c.beginPath();
      c.moveTo(x + (left ? -4 : 4), y - 4);
      c.lineTo(x + (left ? -12 : 12), y - 14);
      c.lineTo(left ? bx + wide : bx, y - 14);
      c.lineWidth = 1;
      c.strokeStyle = `rgba(${LINE}, 0.8)`;
      c.stroke();
      c.fillStyle = `rgba(${INK}, 0.88)`;
      c.fillRect(bx, y - 23, wide, 18);
      c.strokeStyle = `rgba(${PURPLE}, 0.9)`;
      c.strokeRect(bx + 0.5, y - 22.5, wide - 1, 17);
      c.fillStyle = `rgba(${HOT}, 1)`;
      c.fillText(text, bx + 7, y - 14);
      c.globalAlpha = 1;
    }
    c.letterSpacing = "0px";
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
  const { aim, inset, awake, fps = 60, handle } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const current = useRef(props);
  const board = useRef<Board | null>(null);
  useLayoutEffect(() => {
    current.current = props;
  });

  // The board, its size, and what a pointer, a finger and a wheel do on it.
  useEffect(() => {
    const element = canvas.current!;
    const it = (board.current = new Board(element, current));
    const sized = new ResizeObserver(([entry]) => {
      if (entry) it.size(entry.contentRect.width, entry.contentRect.height);
    });
    sized.observe(element);
    if (!current.current.onPick) return () => sized.disconnect();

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
      if (event.pointerType === "mouse") it.pointer = [x, y];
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
      sized.disconnect();
      element.removeEventListener("pointerdown", press);
      element.removeEventListener("pointermove", drag);
      element.removeEventListener("pointerup", lift);
      element.removeEventListener("pointercancel", lift);
      element.removeEventListener("pointerleave", leave);
      element.removeEventListener("wheel", wheel);
    };
  }, []);

  // A new place to show: glided to, or there at once for somebody who asked for less motion.
  const aimed = [...aim, ...(inset ?? [])].join();
  useEffect(() => {
    const it = board.current;
    if (!it?.w) return;
    it.goal = it.fit();
    if (still()) it.cam = it.goal;
    it.dirty = true;
  }, [aimed]);

  // The counts, the world and what is picked change what stays put.
  const { view, world, country, continent, named } = props;
  useEffect(() => {
    if (board.current) board.current.dirty = true;
  }, [view, world, country, continent, named]);

  // Frames while awake: every frame, or `fps` of them a second; one when anything changes for somebody who asked
  // for less motion.
  useEffect(() => {
    if (!awake) return;
    let frame = 0;
    let last = 0;
    const each = 1000 / fps - 2;
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      const it = board.current;
      if (!it?.w || now - last < each) return;
      if (still() && !it.dirty && !it.goal && !it.pointer) return;
      it.frame(now, last ? now - last : 16.7);
      last = now;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [awake, fps]);

  useImperativeHandle(handle, () => ({
    plot(ping, from) {
      const it = board.current;
      if (!it || still()) return;
      const box = canvas.current!.getBoundingClientRect();
      const now = performance.now();
      const named = !!current.current.named && it.arrivals.filter((each) => each.named).length < NAMED;
      it.arrivals.push(from
        ? { ping, named, at: now + FLIGHT, from: [from.x + from.width / 2 - box.left, from.y + from.height / 2 - box.top] }
        : { ping, named, at: now });
    },
  }), []);

  return <canvas ref={canvas} className="intel-map" aria-hidden="true" />;
}
