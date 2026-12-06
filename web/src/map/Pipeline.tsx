/** The pipeline on the board (owner, 2026-12-05: "some operations of the jobs moving through the pipeline, where
 * we are not giving any backend info away, we just make up something"): five made-up stages each new job runs
 * along before it is plotted, a light on the line, and under each stage what it made of the last job to reach it,
 * decrypting into place. Nothing here is how Mahoraga reads a job; the job is real. */
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";

import { t } from "../i18n";
import { scramble } from "./IntelMap";
import type { Ping } from "./live";

export type PipeHandle = { add: (ping: Ping) => void };

/** Each stage, and what it says of a job: its code, its title, a check that means nothing, its town, its
 * country. */
const STAGES: [name: string, says: (ping: Ping) => string][] = [
  [t.map.stages[0], (ping) => `#${ping.id.toString(16).slice(-5).toUpperCase()}`],
  [t.map.stages[1], (ping) => ping.title.toUpperCase()],
  [t.map.stages[2], (ping) => `OK ${((ping.id * 2654435761) >>> 0).toString(16).slice(0, 4).toUpperCase()}`],
  [t.map.stages[3], (ping) => (ping.city ?? ping.country ?? "").toUpperCase()],
  [t.map.stages[4], (ping) => `+1 ${ping.country ?? ""}`],
];
/** How long a job takes along the line, and when it reaches each stage, as a share of that. */
const RUN = 3600;
const AT = [0, 0.15, 0.4, 0.65, 0.9];
/** How long it waits at a stage before moving on. */
const WAIT = 0.1;
/** Its moves, from `AT`: in, to each stage and a wait there, and out at the last. A share of its own width,
 * which is the line's. */
const MOVES: Keyframe[] = [
  { offset: 0, opacity: 0, translate: "0 0" },
  { offset: 0.04, opacity: 1 },
  ...AT.slice(1, -1).flatMap((at, stage) => {
    const there = `${((stage + 1) * 100) / (AT.length - 1)}% 0`;
    return [{ offset: at, translate: there }, { offset: at + WAIT, translate: there }];
  }),
  { offset: AT[AT.length - 1]!, opacity: 1, translate: "100% 0" },
  { offset: 1, opacity: 0, translate: "100% 0" },
];
/** The most on the line at once: as many as a run holds at the quickest the harvests hand them on (`live.ts`). */
const ON_LINE = 15;

/** A job on the line: a light, moved along it, and done at its end. Gone from the line first (more came than
 * it holds), it is not done. */
function Run({ onDone }: { onDone: () => void }) {
  const light = useRef<HTMLSpanElement>(null);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => {
    const run = light.current!.animate(MOVES, { duration: RUN, fill: "both" });
    run.finished.then(() => done.current(), () => undefined);
    return () => run.cancel();
  }, []);
  return <span ref={light} className="pipeline-job" />;
}

export function Pipeline({ handle, onPlot }: {
  handle: Ref<PipeHandle>;
  /** A job at the end of the line, and where the end is. */
  onPlot: (ping: Ping, from: DOMRect) => void;
}) {
  const [line, setLine] = useState<{ key: number; ping: Ping }[]>([]);
  const stages = useRef<(HTMLElement | null)[]>([]);
  const said = useRef<(HTMLElement | null)[]>([]);
  const made = useRef(0);
  const plot = useRef(onPlot);
  const timers = useRef(new Set<number>());
  useEffect(() => {
    plot.current = onPlot;
  });
  useEffect(() => {
    const all = timers.current;
    return () => all.forEach((timer) => clearTimeout(timer));
  }, []);
  const end = () => stages.current[STAGES.length - 1]?.getBoundingClientRect() ?? new DOMRect();
  /** Words into a stage's line, in random letters settling as they are decrypted. */
  const tell = (where: HTMLElement, text: string) => {
    const start = performance.now();
    const timer = window.setInterval(() => {
      const done = (performance.now() - start) / 420;
      where.textContent = scramble(text, done);
      if (done >= 1) {
        clearInterval(timer);
        timers.current.delete(timer);
      }
    }, 50);
    timers.current.add(timer);
  };

  useImperativeHandle(handle, () => ({
    add(ping) {
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
        plot.current(ping, end());
        return;
      }
      const key = ++made.current;
      setLine((now) => [...now.slice(1 - ON_LINE), { key, ping }]);
      // Each stage, as the job reaches it: lit for a moment, and what it made of the job.
      STAGES.forEach(([, says], at) => {
        const timer = window.setTimeout(() => {
          timers.current.delete(timer);
          stages.current[at]?.animate([{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(2.6)" }],
                                      { duration: 700, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
          const where = said.current[at];
          if (where) tell(where, says(ping));
        }, AT[at]! * RUN);
        timers.current.add(timer);
      });
    },
  }), []);

  return (
    <div className="pipeline" aria-hidden="true">
      <ol>
        {STAGES.map(([name], at) => (
          <li key={name}>
            <i><s ref={(element) => { stages.current[at] = element; }} /></i>
            <span>{name}</span>
            <output ref={(element) => { said.current[at] = element; }}>—</output>
          </li>
        ))}
      </ol>
      <div className="pipeline-line">
        {line.map(({ key, ping }) => (
          <Run key={key} onDone={() => {
            setLine((now) => now.filter((each) => each.key !== key));
            plot.current(ping, end());
          }} />
        ))}
      </div>
    </div>
  );
}
