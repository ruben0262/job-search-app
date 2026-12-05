/** The live map on the landing page (owner, 2026-12-05: "below the hero section we have this map after we scroll
 * down, and it comes out from the background ... as we scroll down more away from the map section it moves back
 * in to the background. Or it can end when we leave the section"; picked that day: faint behind the hero, risen
 * in its own section, gone after it). For a visitor, what anybody may see: the lights, the count, and each new
 * job's title and town (owner: "dots, counts, title and city"). The scroll is written onto the section as
 * `--rise` (how far the board has come forward) and `--shown` (how much of it is left), and `map.css` does the
 * rest. Loaded after the page, in a file of its own (`Landing.tsx`). */
import { useEffect, useRef, useState } from "react";

import { Credit, IntelMap, called, type MapHandle } from "../map/IntelMap";
import { useLive, type Ping } from "../map/live";
import { Pipeline, type PipeHandle } from "../map/Pipeline";
import { Rain } from "../map/Rain";
import { useWorld } from "../map/world";
import "../map/map.css";

const clamp = (value: number) => Math.min(1, Math.max(0, value));

export default function LandingMap() {
  const world = useWorld();
  const section = useRef<HTMLElement>(null);
  const map = useRef<MapHandle>(null);
  const pipe = useRef<PipeHandle>(null);
  // Whether any of the board is left on the screen, whether it has come forward, and whether the tab is shown.
  const [shown, setShown] = useState(true);
  const [risen, setRisen] = useState(false);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const [log, setLog] = useState<Ping[]>([]);
  const awake = shown && visible;
  // Behind the hero a new job is a ring alone; risen, it runs along the pipeline first and is named.
  const view = useLive("", awake, (ping) => (risen ? pipe.current?.add(ping) : map.current?.plot(ping)));

  useEffect(() => {
    const element = section.current!;
    let queued = false;
    const draw = () => {
      queued = false;
      const { top, bottom } = element.getBoundingClientRect();
      // It sinks over the last of the section, while it is still pinned: gone before the next section comes.
      const leave = clamp((bottom - innerHeight) / (innerHeight * 0.6));
      const rise = Math.min(clamp((innerHeight - top) / (innerHeight * 0.85)), leave);
      element.style.setProperty("--rise", rise.toFixed(3));
      element.style.setProperty("--shown", leave.toFixed(3));
      setShown(leave > 0);
      setRisen(rise > 0.4);
    };
    const queue = () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(draw);
    };
    const seen = () => setVisible(document.visibilityState === "visible");
    addEventListener("scroll", queue, { passive: true });
    addEventListener("resize", queue);
    document.addEventListener("visibilitychange", seen);
    queue();
    return () => {
      removeEventListener("scroll", queue);
      removeEventListener("resize", queue);
      document.removeEventListener("visibilitychange", seen);
    };
  }, []);

  const europe = world?.continents.find((each) => each.id === "EU");
  return (
    <section id="map" className="lp-map" ref={section} aria-labelledby="map-title">
      <div className="lp-board" aria-hidden="true">
        <Rain awake={awake && risen} />
        {world ? (
          <IntelMap world={world} view={view} aim={europe?.box ?? [0, 0, world.width, world.height]} awake={awake}
                    named={risen} fps={risen ? 60 : 30} handle={map} />
        ) : null}
      </div>
      <div className="lp-map-stage">
        {/* The words are flagged to the owner (2026-12-05) and in `docs/saas/MESSAGING.md`'s voice: what they
            get, in a line. */}
        <div className="lp-map-copy">
          <p className="lp-map-live"><i />Live</p>
          <h2 id="map-title">Every new job, the moment it lands.</h2>
          {view ? (
            <p className="lp-map-count">
              <strong>{view.total.toLocaleString()}</strong> new jobs in the last {view.hours} hours, on the map as
              they're found.
            </p>
          ) : null}
        </div>
        <div className="lp-map-ops">
          <Pipeline handle={pipe} onPlot={(ping, from) => {
            map.current?.plot(ping, from);
            setLog((last) => [ping, ...last].slice(0, 4));
          }} />
          <ol className="map-log">
            {log.map((ping) => <li key={ping.id}><time>{ping.at.slice(11, 16)}</time> {called(ping)}</li>)}
          </ol>
          <Credit />
        </div>
      </div>
    </section>
  );
}
