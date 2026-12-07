/** The map's jobs (`map_routes.py`): every job a Jobs page can show, by country and town, and each new one handed
 * on as it comes, one at a time. */
import { useEffect, useRef, useState } from "react";

import { api, type Schema } from "../api";

export type Ping = Schema<"Ping">;
export type MapView = Schema<"MapView">;

/** How often the newest are asked for. The harvests read some fifty jobs a minute, so a look finds a few. */
const LOOK = 8_000;
/** How often the counts are asked for again: the server counts them at most once a harvest run. */
const RECOUNT = 300_000;
/** The most waiting to be shown: of a sweep that reads hundreds at once, the newest. */
const WAITING = 90;

/** Every job the map is narrowed to (`q`, the question for `map_routes.narrowed`: "" for every one), and each new
 * one passed to `onPing` in turn, spread over the time to the next look, so the map neither stands still nor
 * floods. The newest come first, as the map opens. A new job is shown arriving and is in the counts from the next
 * count on. Nothing is asked while `awake` is false (off the screen, or the tab not shown), and counts older than
 * `RECOUNT` are asked for again on waking. `asking` is whether the counts shown are of another question than this
 * one: over every open job, a search is seconds. */
export function useLive(q: string, awake: boolean, onPing: (ping: Ping) => void):
    { view: MapView | null; asking: boolean } {
  const [view, setView] = useState<{ q: string; counted: MapView } | null>(null);
  const hand = useRef(onPing);
  useEffect(() => {
    hand.current = onPing;
  });
  const last = useRef<{ q: string; at: number; since: string } | null>(null);

  useEffect(() => {
    if (!awake) return;
    let on = true;
    let showing = 0;
    let asking = 0;
    const waiting: Ping[] = [];
    const show = () => {
      const next = waiting.shift();
      showing = 0;
      if (!next || !on) return;
      hand.current(next);
      showing = window.setTimeout(show, Math.min(2500, Math.max(250, LOOK / (waiting.length + 1))));
    };
    const wait = (pings: Ping[]) => {
      waiting.push(...pings);
      waiting.splice(0, Math.max(0, waiting.length - WAITING));
      if (!showing) show();
    };
    const look = async () => {
      const before = last.current;
      try {
        if (!before || before.q !== q || Date.now() - before.at > RECOUNT) {
          const counted = await api.get<MapView>(`/map${q ? `?${q}` : ""}`);
          if (!on) return;
          last.current = { q, at: Date.now(), since: counted.as_of };
          setView({ q, counted });
          // The newest as the map opens, or those since the last look.
          wait(before?.q === q ? counted.pings.filter((ping) => Date.parse(ping.at) > Date.parse(before.since)) : counted.pings);
        } else {
          const read = await api.get<Schema<"Pings">>(
            `/map/pings?since=${encodeURIComponent(before.since)}${q ? `&${q}` : ""}`);
          if (!on) return;
          last.current = { ...before, since: read.as_of };
          wait(read.pings);
        }
      } catch {
        // Offline or the server down: the next look asks again, and the map keeps what it has.
      }
      if (on) asking = window.setTimeout(look, LOOK);
    };
    void look();
    return () => {
      on = false;
      clearTimeout(showing);
      clearTimeout(asking);
    };
  }, [q, awake]);

  return { view: view?.counted ?? null, asking: view !== null && view.q !== q };
}
