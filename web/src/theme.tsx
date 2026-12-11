/** Dark by default, light by choice. */
import { useSyncExternalStore, type MouseEvent } from "react";
import { flushSync } from "react-dom";

import { t } from "./i18n";

const KEY = "theme";
type Choice = "light" | "dark";

// Who draws the theme: told when it changes, so the circle and the menu's switch never disagree. Each kept its own
// copy at first, and the circle switched to the theme the row had just switched to.
const drawers = new Set<() => void>();

/** The theme in use, and a switch to the other that grows it from what was tapped: the circle button, or Light or
 * Dark in the menu (`menu.tsx`). Read from the page itself, where `index.html` set it before the first paint. */
export function useTheme() {
  const choice = useSyncExternalStore<Choice>((drawn) => {
    drawers.add(drawn);
    return () => void drawers.delete(drawn);
  }, () => (document.documentElement.dataset.theme === "light" ? "light" : "dark"));
  const next = choice === "dark" ? "light" : "dark";

  // The new theme grows from the button as a circle where the browser can draw one; at once elsewhere.
  const toggle = (event: MouseEvent<HTMLElement>) => {
    const apply = () => {
      document.documentElement.dataset.theme = next;
      try {
        localStorage.setItem(KEY, next);
      } catch {
        // Storage refused (a private window): switched for this visit. It threw here, and the switch stopped
        // half made, the page in the new theme and its button still offering it.
      }
      flushSync(() => drawers.forEach((drawn) => drawn()));
      paintBars();
    };
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      apply();
      return;
    }
    const box = event.currentTarget.getBoundingClientRect();
    const x = box.left + box.width / 2;
    const y = box.top + box.height / 2;
    const end = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    // The circle is the change: the colours' own fades (`styles.css`) repainted the whole page under it on every
    // frame, and on a phone a frame in twenty was late (2026-11-18). Held off until it has grown.
    const root = document.documentElement;
    root.classList.add("theming");
    const growing = document.startViewTransition(apply);
    // At one speed: eased in and out, it took a third of its time to start and its last corner another third,
    // the rest of the screen switched and waiting (owner, 2026-12-11: "sometimes lags at the end").
    void growing.ready.then(() => root.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${end}px at ${x}px ${y}px)`] },
      { duration: 450, easing: "linear", pseudoElement: "::view-transition-new(root)" }));
    const grown = () => root.classList.remove("theming");
    void growing.finished.then(grown, grown);
  };
  return { choice, next, toggle };
}

/** The phone's own bars (the browser's, or the status bar of the app once installed) in the page's background,
 * so the page runs to the edge of the screen: read from the stylesheet's `--bg`, never a second copy of it. */
export function paintBars(): void {
  const background = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  if (background) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", background);
}

export function ThemeToggle() {
  const { choice, next, toggle } = useTheme();
  return (
    <button
      type="button"
      className="theme-toggle"
      // Both labels exist because the icon alone is ambiguous to a screen reader.
      aria-label={t.app.switchTo(next === "dark")}
      title={t.app.switchTo(next === "dark")}
      onClick={toggle}
    >
      {choice === "dark" ? <Sun /> : <Moon />}
    </button>
  );
}

/* The sun and the moon, solid, in the colour of what is round them (owner, 2026-12-11: "the sun is better quality
   and so is the moon, but still simple, so users can recognise" them): a disc with eight short rays, and a
   crescent. Outlined at a stroke and a half, both read thin and the sun as a cog at 16px. Inline rather than an
   emoji, which most platforms draw as a colour picture. Here and in the menu's switch (`menu.tsx`). */

export function Sun() {
  return (
    <svg className="theme-icon" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="4.25" fill="currentColor" />
      <path
        d="M12 4.6V2.4M17.23 6.77l1.56-1.56M19.4 12h2.2M17.23 17.23l1.56 1.56M12 19.4v2.2M6.77 17.23l-1.56 1.56M4.6 12H2.4M6.77 6.77L5.21 5.21"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Moon() {
  return (
    <svg className="theme-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        d="M19.46 13.55A8.25 8.25 0 1 1 10.77 4.51A6.6 6.6 0 0 0 19.46 13.55Z"
        fill="currentColor"
        stroke="currentColor"
        strokeWidth="1"
        strokeLinejoin="round"
      />
    </svg>
  );
}
