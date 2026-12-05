/** The map's day (`map_routes.py`): the last day's jobs by country and town, and each new one handed on as it
 * comes, one at a time. */
import { useEffect, useRef, useState } from "react";

import { api, type Schema } from "../api";

export type Ping = Schema<"Ping">;
export type MapView = Schema<"MapView">;

/** How often the newest are asked for. A day's harvests read some twenty jobs a minute, so a look finds a few. */
const LOOK = 8_000;
/** How often the whole day is counted again: the count kept up by each new job never sees one leave the day. */
const RECOUNT = 300_000;
/** The most waiting to be shown: of a sweep that reads hundreds at once, the newest. */
const WAITING = 90;

/** The day with one more job in it, where it is. */
function counted(day: MapView, ping: Ping): MapView {
  const spots = [...day.spots];
  const at = spots.findIndex(([x, y]) => x === ping.x && y === ping.y);
  spots[at < 0 ? spots.length : at] = [ping.x, ping.y, (spots[at]?.[2] ?? 0) + 1];
  const countries = ping.country ? { ...day.countries, [ping.country]: (day.countries[ping.country] ?? 0) + 1 }
    : day.countries;
  return { ...day, total: day.total + 1, countries, spots };
}

/** The last day's jobs with these words in their title, and each new one passed to `onPing` in turn, spread over
 * the time to the next look, so the map neither stands still nor floods; counted into the day as it is shown.
 * The day's newest come first, as the map opens. Nothing is asked while `awake` is false (off the screen, or
 * the tab not shown), and a day older than `RECOUNT` is asked for whole on waking. */
export function useLive(q: string, awake: boolean, onPing: (ping: Ping) => void): MapView | null {
  const [view, setView] = useState<MapView | null>(null);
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
    const waiting: { ping: Ping; count: boolean }[] = [];
    const show = () => {
      const next = waiting.shift();
      showing = 0;
      if (!next || !on) return;
      if (next.count) setView((day) => day && counted(day, next.ping));
      hand.current(next.ping);
      showing = window.setTimeout(show, Math.min(2500, Math.max(250, LOOK / (waiting.length + 1))));
    };
    const wait = (pings: Ping[], count: boolean) => {
      waiting.push(...pings.map((ping) => ({ ping, count })));
      waiting.splice(0, Math.max(0, waiting.length - WAITING));
      if (!showing) show();
    };
    const look = async () => {
      const before = last.current;
      try {
        if (!before || before.q !== q || Date.now() - before.at > RECOUNT) {
          const day = await api.get<MapView>(`/map${q ? `?q=${encodeURIComponent(q)}` : ""}`);
          if (!on) return;
          last.current = { q, at: Date.now(), since: day.as_of };
          setView(day);
          // Counted already: the day's newest as the map opens, or those since the last look.
          wait(before?.q === q ? day.pings.filter((ping) => Date.parse(ping.at) > Date.parse(before.since)) : day.pings, false);
        } else {
          const read = await api.get<Schema<"Pings">>(
            `/map/pings?since=${encodeURIComponent(before.since)}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
          if (!on) return;
          last.current = { ...before, since: read.as_of };
          wait(read.pings, true);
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

  return view;
}
