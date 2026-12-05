/** Letters falling down the board in the purple (owner, 2026-12-05: "like the matrix ... a dark background with
 * green lights flowing down", in the site's purple): a column every few letters, each a bright head leaving a
 * trail that fades. Drawn on a canvas of its own, under the map, some twenty times a second; nothing for
 * somebody who asked for less motion, and nothing while asleep. */
import { useEffect, useRef } from "react";

const GLYPHS = "01ABCDEF23456789#$%&*+<>/=?";
/** A letter's size, and how often they fall a step. */
const SIZE = 14;
const STEP = 55;

export function Rain({ awake }: { awake: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const element = canvas.current!;
    if (!awake || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const c = element.getContext("2d")!;
    let drops: number[] = [];
    const sized = new ResizeObserver(([entry]) => {
      if (!entry) return;
      element.width = Math.round(entry.contentRect.width);
      element.height = Math.round(entry.contentRect.height);
      const rows = element.height / SIZE;
      drops = Array.from({ length: Math.ceil(element.width / SIZE) }, () => -Math.random() * rows);
    });
    sized.observe(element);
    let frame = 0;
    let last = 0;
    const fall = (now: number) => {
      frame = requestAnimationFrame(fall);
      if (now - last < STEP) return;
      last = now;
      // The trails fade to nothing, not to a colour: the board's own dark is under them.
      c.globalCompositeOperation = "destination-out";
      c.fillStyle = "rgba(0, 0, 0, 0.13)";
      c.fillRect(0, 0, element.width, element.height);
      c.globalCompositeOperation = "source-over";
      c.font = `${SIZE - 2}px ui-monospace, Menlo, Consolas, monospace`;
      c.textAlign = "center";
      drops.forEach((row, column) => {
        if (row >= 0) {
          c.fillStyle = Math.random() < 0.12 ? "rgba(238, 228, 255, 0.95)" : "rgba(160, 104, 255, 0.85)";
          c.fillText(GLYPHS[Math.floor(Math.random() * GLYPHS.length)]!, column * SIZE + SIZE / 2, row * SIZE);
        }
        drops[column] = row * SIZE > element.height && Math.random() > 0.97 ? -Math.random() * 8 : row + 1;
      });
    };
    frame = requestAnimationFrame(fall);
    return () => {
      cancelAnimationFrame(frame);
      sized.disconnect();
    };
  }, [awake]);

  return <canvas ref={canvas} className="intel-rain" aria-hidden="true" />;
}
