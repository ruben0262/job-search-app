/** The map on the landing page (owner, 2026-12-05: "below the hero section we have this map after we scroll
 * down, and it comes out from the background ... as we scroll down more away from the map section it moves back
 * in to the background. Or it can end when we leave the section"; picked that day: faint behind the hero, risen
 * in its own section, gone after it). A picture, not the jobs (owner, 2026-12-06: "not including the backend jobs
 * being displayed its just a simple animation"): the outlines, and lights landing on them once it has risen, none
 * of them a job's, each named by a job anybody might do (owner, 2026-12-07: "we see the spots appear more
 * frequently and we see the actual job title as well, just a general title is enough"), so it asks the server for
 * nothing but the outlines. The jobs themselves are the app's map. The
 * scroll is written onto the section as `--rise` (how far the board has come forward) and `--shown` (how much of
 * it is left), and `map.css` does the rest. Loaded after the page, in a file of its own (`Landing.tsx`), and
 * started once the page has been drawn and the browser has nothing else to do: its outlines and its first
 * painting are the most work the page has, and nobody is looking at a faint map while the page opens. */
import { useEffect, useRef, useState } from "react";

import { t } from "../i18n";
import { IntelMap, type MapHandle } from "../map/IntelMap";
import { useWorld } from "../map/world";
import "../map/map.css";

const clamp = (value: number) => Math.min(1, Math.max(0, value));
/** How often a light is tried on the risen map, in ms, and as many as `NAMED` at once, each with its name for 4.2 s:
 * one lands only where its name has room, and a light is never without one (owner, 2026-12-07: "we should have dots
 * with jobs appearing that's it"). */
const PULSE = 600;
const NAMED = 5;

/** Whether the page has opened and the browser is idle: at the latest `IDLE` ms on, and where a browser cannot say
 * (Safari), that long. */
const IDLE = 1500;
function useIdle(): boolean {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    const go = () => setIdle(true);
    if (!("requestIdleCallback" in window)) {
      const wait = setTimeout(go, IDLE);
      return () => clearTimeout(wait);
    }
    const wait = requestIdleCallback(go, { timeout: IDLE });
    return () => cancelIdleCallback(wait);
  }, []);
  return idle;
}

export default function LandingMap() {
  const idle = useIdle();
  const world = useWorld(idle);
  const section = useRef<HTMLElement>(null);
  const map = useRef<MapHandle>(null);
  // Whether any of the board is left on the screen, whether it has come forward, and whether the tab is shown.
  const [shown, setShown] = useState(true);
  const [risen, setRisen] = useState(false);
  const [visible, setVisible] = useState(() => document.visibilityState === "visible");
  const awake = idle && shown && visible;

  // Risen, lights land on it. Behind the hero it stands still: faint there, a ring on it was the most work the
  // page did while it is read (2026-12-06).
  useEffect(() => {
    if (!awake || !risen) return;
    const titles = t.landing.map.titles;
    const pulse = window.setInterval(() => map.current?.pulse(titles[Math.floor(Math.random() * titles.length)]!),
                                     PULSE);
    return () => clearInterval(pulse);
  }, [awake, risen]);

  // Asked for from a section's own page (`/#map`), it is scrolled to once it is here, which is after the page.
  useEffect(() => {
    if (location.hash === "#map") section.current?.scrollIntoView();
  }, []);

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
        {world ? (
          <IntelMap world={world} view={null} aim={europe?.box ?? [0, 0, world.width, world.height]}
                    continent={europe?.id} awake={awake} named={risen ? NAMED : 0} handle={map} />
        ) : null}
      </div>
      <div className="lp-map-stage">
        {/* The words are flagged to the owner (2026-12-05) and in `docs/saas/MESSAGING.md`'s voice: what they
            get, in a line. */}
        <h2 id="map-title">{t.landing.map.title}</h2>
      </div>
    </section>
  );
}
