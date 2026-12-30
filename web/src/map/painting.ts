/** The map's painter (`painter.ts`), one a visit, on a thread of its own: started as the world is asked for, so it is up
 * by the time there is one, and told the world as that comes, so a map opened has only its lights left to paint
 * (2026-12-30: started by the map, it kept a phone's first map 200 ms). On the page's thread where the browser gives it
 * none (Safari before 16.4), or where its thread stops or its file does not come, as after a deploy: slower, and never a
 * map left blank. */
import { painting, type Ask, type Told } from "./painter";
import type { World } from "./world";

let tell: ((told: Told) => void) | null = null;
/** Said again to a painter that takes over: the world, the towns, and the pictures not painted yet, in turn. */
let [world, towns]: (Told | null)[] = [null, null];
const wanted: { ask: Ask; done: (picture: ImageBitmap) => void }[] = [];
const painted = (picture: ImageBitmap) => wanted.shift()?.done(picture);

function here(): (told: Told) => void {
  return painting(() => document.createElement("canvas"), (canvas) => void createImageBitmap(canvas).then(painted));
}

function thread(): (told: Told) => void {
  const worker = new Worker(new URL("./painter.worker.ts", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }: MessageEvent<ImageBitmap>) => painted(data);
  worker.onerror = (error) => {
    console.warn("the map's painter stopped, so the page paints it:", error.message);
    worker.terminate();
    tell = here();
    for (const told of [world, towns, ...wanted.map(({ ask }) => ask)]) if (told) tell(told);
  };
  return (told) => worker.postMessage(told);
}

export function startPainter() {
  tell ??= "OffscreenCanvas" in window ? thread() : here();
}

export function paintWorld(read: World) {
  tell!(world = { world: read });
}

export function paintTowns(spots: Float32Array) {
  tell!(towns = { spots });
}

export function paint(ask: Ask): Promise<ImageBitmap> {
  return new Promise((done) => {
    wanted.push({ ask, done });
    tell!(ask);
  });
}
