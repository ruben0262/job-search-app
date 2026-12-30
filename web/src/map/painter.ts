/** What stays put on the map, painted: the grid, the countries, the towns' lights, the names, and the edges of the
 * places a tap goes into. On a thread of its own (`painting.ts`), so the page never waits for a paint and the
 * map never stops under a finger (2026-12-30: with production's 27,862 towns a paint was 750 ms of a slowed phone's
 * page, and a drag was one after another); on the page's own where a browser cannot. It hands over a picture, which
 * `IntelMap.tsx` shows and moves. */
import type { Box, World } from "./world";

/** The point of the map at `ox`, `oy` of the board is `x`, `y`, and `k` px show a unit of it. */
export type Camera = { x: number; y: number; k: number; ox: number; oy: number };
/** The board's colours, each "r, g, b", as the stylesheet sets them where it is (`map.css`). */
export type Tones = { purple: string; line: string; hot: string; ink: string; grid: string };
/** What the map shows beside its towns. `said` is what is written under the country picked and the one pointed at:
 * nothing is named without `named`. */
export type Look = {
  tones: Tones;
  counts: Record<string, number>;
  picked: string | null;
  continent: string | null;
  hover: string | null;
  named: boolean;
  said: Record<string, string>;
};
/** A picture asked for: `w` by `h` of the board's px, `dpr` of the device's to each, as `cam` shows it. */
export type Ask = { layer: "map" | "edges"; cam: Camera; w: number; h: number; dpr: number; look: Look };
/** What the painter is told: the world once, the towns as they are counted, [x, y, jobs] after another, busiest
 * first, and each picture as it is wanted. */
export type Told = { world: World } | { spots: Float32Array } | Ask;

// The device's own letters, as the page's (`--font-body` in styles.css).
export const FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, system-ui, "Helvetica Neue", Arial, sans-serif';
/** A town's light: a glow, a body and a core, each a strength and a share of the light's size, the wider under. */
const GLOW = [0.2, 2] as const;
const BODY = [0.55, 1] as const;
const CORE = [0.9, 0.32] as const;
/** The towns in a square this many of the board's pixels across are one light, the busiest's: as many lights as the
 * board has room for, however many towns have jobs (2026-12-06). */
const MERGE = 4;
/** The lights are put together a strip this many of the device's pixels high at a time. */
const STRIP = 256;

/** Whether two boxes overlap. */
export const crosses = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

/** A light's size by its jobs, a quarter of a pixel at a time from the smallest, a town of one job (owner,
 * 2026-12-05: "make the dots a little smaller"). */
const lightStep = (jobs: number) => Math.max(0, Math.round((Math.min(8, 0.8 + Math.log2(1 + jobs)) - 1.8) * 4));

/** Every size of light at `dpr`: each a square of the device's pixels, and how strongly it lights each, 85 for its
 * glow, 85 more for its body over it and 85 more for its core. */
type Disc = { size: number; lit: Uint8Array };
function discsOf(dpr: number): Disc[] {
  return Array.from({ length: lightStep(Infinity) + 1 }, (_, step) => {
    const radius = 1.8 + step / 4;
    const size = Math.ceil((radius * GLOW[1] * 2 + 2) * dpr);
    const lit = new Uint8Array(size * size);
    for (let at = 0; at < lit.length; at++) {
      const off = Math.hypot((at % size) + 0.5 - size / 2, Math.floor(at / size) + 0.5 - size / 2);
      const covered = [GLOW, BODY, CORE].map(([, share]) =>
        Math.min(1, Math.max(0, Math.max(0.6, radius * share) * dpr - off + 0.5)));
      lit[at] = Math.round(85 * covered.reduce((sum, each) => sum + each, 0));
    }
    return { size, lit };
  });
}

/** The colour of each strength of light (`Disc`), as the canvas keeps a pixel: the purple faint in the glow, the
 * lines' added in the body, what arrived in the core. */
function coloursOf({ purple, line, hot }: Tones): Uint32Array {
  const bytes = new Uint8ClampedArray(256 * 4);
  const added = [[purple, GLOW[0]], [line, BODY[0]], [hot, CORE[0]]] as const;
  for (let strength = 1; strength < 256; strength++) {
    const share = added.map((_, layer) => Math.min(1, Math.max(0, strength / 85 - layer)));
    const alpha = GLOW[0] * share[0]! + (1 - GLOW[0]) * share[1]!;
    for (const channel of [0, 1, 2]) {
      const light = added.reduce((sum, [colour, much], layer) =>
        sum + Number(colour.split(",")[channel]) * much * share[layer]!, 0);
      bytes[strength * 4 + channel] = Math.min(255, light) / alpha;
    }
    bytes[strength * 4 + 3] = alpha * 255;
  }
  return new Uint32Array(bytes.buffer);
}

type Shaped = World["countries"][number] & { shape: Path2D; coarse: Path2D };
type Canvas = OffscreenCanvas | HTMLCanvasElement;
/** Painted by the processor, on the painter's thread, and handed to the graphics chip done: painted by the chip, a
 * picture held up every frame the screen was to show for as long as it took, 100 ms and more (2026-12-30). */
const board = (canvas: Canvas) =>
  canvas.getContext("2d", { willReadFrequently: true }) as OffscreenCanvasRenderingContext2D;

class Painter {
  /** Where a picture is painted, and where a strip of its lights is put together. */
  readonly canvas: Canvas;
  readonly strip: Canvas;
  readonly s: OffscreenCanvasRenderingContext2D;
  readonly countries: Shaped[];
  /** Every country's outline in one: one stroke draws them all, a border two of them share once. */
  readonly outline = new Path2D();
  spots: Float32Array = new Float32Array();
  discs: { dpr: number; each: Disc[] } = { dpr: 0, each: [] };

  constructor(blank: () => Canvas, readonly world: World) {
    [this.canvas, this.strip] = [blank(), blank()];
    this.s = board(this.canvas);
    this.countries = world.countries.map((each) => ({ ...each, shape: new Path2D(each.path), coarse: new Path2D(each.far) }));
    for (const each of this.countries) this.outline.addPath(each.shape);
  }

  paint(ask: Ask) {
    const { canvas, s } = this;
    const [w, h] = [Math.round(ask.w * ask.dpr), Math.round(ask.h * ask.dpr)];
    if (canvas.width !== w || canvas.height !== h) [canvas.width, canvas.height] = [w, h];
    s.setTransform(1, 0, 0, 1, 0, 0);
    s.clearRect(0, 0, w, h);
    if (ask.layer === "edges") this.edges(ask);
    else this.map(ask);
  }

  /** The board moved to show the map in its own units. */
  units({ cam, dpr }: Ask) {
    this.s.setTransform(cam.k * dpr, 0, 0, cam.k * dpr, (cam.ox - cam.x * cam.k) * dpr, (cam.oy - cam.y * cam.k) * dpr);
  }

  map(ask: Ask) {
    const { s, world } = this;
    const { cam, w, h, dpr, look } = ask;
    const { counts, picked, continent } = look;
    const { purple: PURPLE, line: LINE, hot: HOT, ink: INK, grid } = look.tones;
    const toScreen = (x: number, y: number): [number, number] => [(x - cam.x) * cam.k + cam.ox, (y - cam.y) * cam.k + cam.oy];
    const px = 1 / cam.k;
    // What of the map is in the picture, in its units.
    const view: Box = [cam.x - cam.ox * px, cam.y - cam.oy * px, cam.x + (w - cam.ox) * px, cam.y + (h - cam.oy) * px];
    this.units(ask);

    // Each line from where it comes into the picture, and at a dash's start wherever that is.
    const dash = 8 * px;
    const [left, top] = [Math.max(0, Math.floor(view[0] / dash) * dash), Math.max(0, Math.floor(view[1] / dash) * dash)];
    s.beginPath();
    for (const x of world.grid.x) {
      if (x < view[0] || x > view[2]) continue;
      s.moveTo(x, top);
      s.lineTo(x, Math.min(world.height, view[3]));
    }
    for (const y of world.grid.y) {
      if (y < view[1] || y > view[3]) continue;
      s.moveTo(left, y);
      s.lineTo(Math.min(world.width, view[2]), y);
    }
    s.setLineDash([2 * px, 6 * px]);
    s.lineWidth = px;
    s.strokeStyle = `rgba(${LINE}, ${grid})`;
    s.stroke();
    s.setLineDash([]);

    const most = Math.max(1, ...Object.values(counts));
    const hover = this.countries.find((country) => country.id && country.id === look.hover);
    for (const country of this.countries) {
      const jobs = counts[country.id] ?? 0;
      let a = jobs ? 0.06 + 0.3 * Math.sqrt(jobs / most) : 0.025;
      if (hover && country.continent === hover.continent) a += 0.04;
      if (country.id === picked || (continent && country.continent === continent)) a += 0.06;
      if (country === hover) a += 0.14;
      s.fillStyle = `rgba(${PURPLE}, ${a})`;
      s.fill(country.shape);
    }
    s.lineJoin = "round";
    s.lineWidth = 0.7 * px;
    s.strokeStyle = `rgba(${LINE}, 0.45)`;
    s.stroke(this.outline);
    const target = this.countries.find((country) => country.id && country.id === picked);
    const lit = [...new Set([hover, target])].filter((country) => country !== undefined);
    for (const country of lit) {
      s.lineWidth = 3 * px;
      s.strokeStyle = `rgba(${PURPLE}, 0.55)`;
      s.stroke(country.shape);
      s.lineWidth = 1.1 * px;
      s.strokeStyle = `rgba(${HOT}, 0.9)`;
      s.stroke(country.shape);
    }

    this.lights(ask);
    s.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Brackets round the country picked: the target.
    if (target) {
      const [x0, y0] = toScreen(target.box[0], target.box[1]);
      const [x1, y1] = toScreen(target.box[2], target.box[3]);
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
    if (!look.named) return;

    // The names, in the board's own pixels: the continents' when the whole world is in view, else every
    // country's that fits inside it, the busiest first; the picked one and the one pointed at always, with
    // their count.
    s.textAlign = "center";
    s.textBaseline = "middle";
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
      for (const each of world.continents) {
        write(each.name.toUpperCase(), ...toScreen((each.box[0] + each.box[2]) / 2, (each.box[1] + each.box[3]) / 2),
              `rgba(${LINE}, 0.55)`);
      }
    }
    s.font = `600 10px ${FONT}`;
    s.letterSpacing = "0.14em";
    const taken: Box[] = [];
    const order = this.countries.filter((country) => country.id).sort((a, b) => (counts[b.id] ?? 0) - (counts[a.id] ?? 0));
    for (const country of [...lit, ...order]) {
      const named = lit.includes(country);
      if (!named && far) break;
      const text = country.name.toUpperCase();
      const wide = s.measureText(text).width;
      if (!named && (country.box[2] - country.box[0]) * cam.k < wide * 1.15) continue;
      const [x, y] = toScreen(...country.label);
      const box: Box = [x - wide / 2 - 4, y - 8, x + wide / 2 + 4, y + (named ? 22 : 8)];
      if (taken.some((other) => crosses(box, other))) continue;
      taken.push(box);
      write(text, x, y, named ? `rgba(${HOT}, 0.98)` : `rgba(${LINE}, 0.7)`);
      if (named) write(look.said[country.id] ?? "", x, y + 14, `rgba(${LINE}, 0.9)`);
    }
    s.letterSpacing = "0px";
  }

  /** The towns in the picture, as lights, added to the map under them. Where two meet the brighter shows, never
   * both, so a crowd of them stays a crowd and not a white mass: each pixel keeps the most any light gives it, and is
   * coloured by that. Put together here and not by the canvas: its copies out of a sheet, one a light a layer, were
   * twice the time, and most of a paint (2026-12-30). */
  lights({ cam, w, h, dpr, look }: Ask) {
    const { s, spots, strip } = this;
    if (!spots.length) return;
    if (this.discs.dpr !== dpr) this.discs = { dpr, each: discsOf(dpr) };
    const discs = this.discs.each;
    const [width, height] = [Math.round(w * dpr), Math.round(h * dpr)];
    const across = Math.ceil((w + 32) / MERGE);
    const taken = new Uint8Array(across * Math.ceil((h + 32) / MERGE));
    const lit: [step: number, x: number, y: number][] = [];
    for (let at = 0; at < spots.length; at += 3) {
      const x = (spots[at]! - cam.x) * cam.k + cam.ox;
      const y = (spots[at + 1]! - cam.y) * cam.k + cam.oy;
      if (x < -16 || y < -16 || x >= w + 16 || y >= h + 16) continue;
      const square = Math.floor((y + 16) / MERGE) * across + Math.floor((x + 16) / MERGE);
      if (taken[square]) continue;
      taken[square] = 1;
      const step = lightStep(spots[at + 2]!);
      const half = discs[step]!.size / 2;
      lit.push([step, Math.round(x * dpr - half), Math.round(y * dpr - half)]);
    }
    const colours = coloursOf(look.tones);
    [strip.width, strip.height] = [width, STRIP];
    const g = board(strip);
    const image = g.createImageData(width, STRIP);
    const pixels = new Uint32Array(image.data.buffer);
    const most = new Uint8Array(width * STRIP);
    s.setTransform(1, 0, 0, 1, 0, 0);
    s.globalCompositeOperation = "lighter";
    for (let top = 0; top < height; top += STRIP) {
      const here = lit.filter(([step, , y]) => y < top + STRIP && y + discs[step]!.size > top);
      if (!here.length) continue;
      most.fill(0);
      for (const [step, x, y] of here) {
        const { size, lit: disc } = discs[step]!;
        const [from, to] = [Math.max(0, -x), Math.min(size, width - x)];
        const last = Math.min(size, top + STRIP - y);
        for (let row = Math.max(0, top - y); row < last; row++) {
          const line = (y + row - top) * width + x;
          for (let col = from; col < to; col++) {
            const strength = disc[row * size + col]!;
            if (strength > most[line + col]!) most[line + col] = strength;
          }
        }
      }
      for (let at = 0; at < pixels.length; at++) pixels[at] = colours[most[at]!]!;
      g.putImageData(image, 0, 0);
      s.drawImage(strip, 0, top);
    }
    s.globalCompositeOperation = "source-over";
  }

  /** The places a tap goes into, lit round their edges (owner, 2026-12-07: "users probably can't percieve or know
   * its interactable ... continents on the whole map ... pulsing on the outline"): from the world, the continents with
   * jobs, each one shape, its edge just outside its coast; from a continent, its countries with jobs, each its own. */
  edges(ask: Ask) {
    const { s } = this;
    const { counts, continent, tones } = ask.look;
    const busy = new Set(this.countries.filter((each) => counts[each.id]).map((each) => each.continent));
    const lit = this.countries.filter((each) => (continent ? each.continent === continent && counts[each.id]
      : busy.has(each.continent)));
    this.units(ask);
    // One line, not a glow round it as well: a wide stroke of every outline was three times the map's own paint
    // (2026-12-07). The world's view draws the coarse outlines, for a line five pixels wide.
    const shapes = lit.map((each) => continent ? each.shape : each.coarse);
    s.lineJoin = "round";
    s.lineWidth = (continent ? 2.5 : 5) / ask.cam.k;
    s.strokeStyle = `rgba(${tones.hot}, 0.95)`;
    for (const shape of shapes) s.stroke(shape);
    if (continent) return;
    // A continent's countries' own borders inside it rubbed out, and the inner half of its coast: one edge.
    s.globalCompositeOperation = "destination-out";
    for (const shape of shapes) s.fill(shape);
    s.globalCompositeOperation = "source-over";
  }
}

/** A painter that does as it is told, `done` getting the canvas each time a picture is on it. */
export function painting(blank: () => Canvas, done: (canvas: Canvas) => void): (told: Told) => void {
  let painter: Painter;
  return (told) => {
    if ("world" in told) painter = new Painter(blank, told.world);
    else if ("spots" in told) painter.spots = told.spots;
    else {
      painter.paint(told);
      done(painter.canvas);
    }
  };
}
