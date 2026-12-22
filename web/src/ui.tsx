/** The handful of pieces every page needs. */
import type { ReactNode, RefObject } from "react";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import { ApiError } from "./api";
import { sink, useSheetDrag } from "./drag";
import { said, t } from "./i18n";
import { useBack } from "./route";
import { redrawToasts } from "./toast";

/** A small question mark after a line that says more about it, pointed at, tapped or reached by keyboard
 * (owner, 2026-11-16: "a small hovering question mark and if users hover over it they can read it"). A tap
 * opens and closes it, since a phone has nothing to point with. Named after the line it explains (`about`):
 * eleven buttons all called "What this means" told a screen reader or an agent nothing (SEO audit, 2026-11-25). */
export function Explain({ text, about }: { text: string; about: string }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <span className={open ? "explain open" : "explain"} onMouseLeave={() => setOpen(false)}>
      <button type="button" className="explain-mark" aria-label={`${about}: what this means`} aria-describedby={id}
              aria-expanded={open} onClick={() => setOpen(!open)} onBlur={() => setOpen(false)}>?</button>
      <span className="explain-text" role="tooltip" id={id}>{text}</span>
    </span>
  );
}

/** Runs an async action, keeping its pending and error state. */
export function useAction<A extends unknown[]>(fn: (...args: A) => Promise<unknown>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (...args: A) => {
    setBusy(true);
    setError(null);
    try {
      await fn(...args);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.detail : t.common.wrong);
    } finally {
      setBusy(false);
    }
  };
  return { run, busy, error };
}

/** How long after the last change a form keeps it by itself. */
const AUTOSAVE_MS = 800;

/** A form kept by itself a moment after the last change, as a phone's own settings are: no Save button to find
 * and none to forget, and no "Save your changes?" on the way out (2026-12-04). `value` is kept by `save` while
 * `armed`: changed, and whole enough for the server to take (a form says what is missing meanwhile). One still
 * waiting as the page closes is kept at once, and `now` keeps it sooner (a box left). Saves go one after another,
 * so the last change is the one kept. `wait`: longer for a box the server takes only so often. */
export function useAutosave<T>(value: T, armed: boolean, save: (value: T) => Promise<unknown>, wait = AUTOSAVE_MS) {
  const [state, setState] = useState<"saving" | "saved" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef({ value, save });
  latest.current = { value, save };
  const waiting = useRef(false);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const now = useCallback(() => {
    if (!waiting.current) return queue.current;
    waiting.current = false;
    const { value: kept, save: keep } = latest.current;
    setState("saving");
    queue.current = queue.current.then(() => keep(kept)).then(() => {
      setState("saved");
      setError(null);
    }, (caught: unknown) => {
      setState(null);
      setError(caught instanceof ApiError ? caught.detail : t.app.notSaved);
    });
    return queue.current;
  }, []);
  const key = JSON.stringify(value);
  useEffect(() => {
    waiting.current = armed;
    if (!armed) return;
    const timer = window.setTimeout(() => void now(), wait);
    return () => window.clearTimeout(timer);
  }, [key, armed, now, wait]);
  useEffect(() => () => void now(), [now]);
  return { state, error, now };
}

/** What `useAutosave` has done, in a line: said to a screen reader as it changes. */
export function Autosaved({ state, error }: { state: "saving" | "saved" | null; error: string | null }) {
  if (error) return <p className="error" role="alert">{error}</p>;
  return <p className="saved-flash" role="status">{state === "saving" ? t.common.saving : state === "saved" ? t.common.saved : ""}</p>;
}

export function Error({ children }: { children: ReactNode }) {
  return children ? <p className="error">{children}</p> : null;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span className="label">{label}</span>
      {hint ? <span className="hint">{hint}</span> : null}
      {children}
    </label>
  );
}

/** A section's tips, folded under one line until it is tapped: a hover is not there on a phone. */
export function Tips({ tips }: { tips?: string[] }) {
  return tips?.length ? (
    <details className="tips">
      <summary>{t.app.tips}</summary>
      <ul>{tips.map((tip) => <li key={tip}>{tip}</li>)}</ul>
    </details>
  ) : null;
}

/** A new password and the same again, for each form that sets one (owner, 2026-11-12): a slip in a field
 * nobody can read would lock its owner out. `check` is the password, or throws for `useAction` to show. */
export function useNewPassword(label = t.auth.password) {
  const [value, setValue] = useState("");
  const [again, setAgain] = useState("");
  const fields = (
    <>
      <Field label={label} hint={t.auth.atLeast}>
        <input type="password" value={value} autoComplete="new-password" required
               onChange={(event) => setValue(event.target.value)} />
      </Field>
      <Field label={t.auth.confirm(label)}>
        <input type="password" value={again} autoComplete="new-password" required
               onChange={(event) => setAgain(event.target.value)} />
      </Field>
    </>
  );
  const check = () => {
    if (value !== again) throw new ApiError(0, t.auth.notSame);
    return value;
  };
  return { fields, check, filled: value !== "" && again !== "" };
}

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="card">
      {title ? <h2>{title}</h2> : null}
      {children}
    </section>
  );
}

/** A `div`, so it can hold the button that fixes what it says. */
export function Banner({ level, children }: { level: "error" | "warning" | "info"; children: ReactNode }) {
  return <div className={`banner ${level}`}>{children}</div>;
}

/** On a phone a sheet or a question goes back down as it rose, however it shuts: its ×, Escape, a tap outside,
 * Back, an answer, a row of More (owner, 2026-12-11: "it lags when it closes ... It should always be smooth"); it
 * was taken away with nothing moving. Taken away at once it still is, so the page under it and Back's history move
 * on as they did, and a copy that nothing can touch goes down out of sight from where it was, drawn by the
 * compositor while the page is drawn under it (`sink`). One let go to shut has gone already (`drag.ts`). */
function useSink(dialog: RefObject<HTMLDialogElement | null>): void {
  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element) return;
    // How far what is in it is scrolled, kept as it scrolls: read as it was taken away, the page was laid out
    // again in the middle of being changed, and once more to be drawn (2026-12-11).
    const scrolled = new Map<Element, number>();
    const kept = (event: Event) => scrolled.set(event.target as Element, (event.target as Element).scrollTop);
    element.addEventListener("scroll", kept, { capture: true, passive: true });
    return () => {
      element.removeEventListener("scroll", kept, { capture: true });
      if (!element.open || element.classList.contains("shutting") || !("showPopover" in element)) return;
      queueMicrotask(() => {
        if (element.isConnected) return; // development's StrictMode, which takes it away and puts it back
        // As it was, where a finger left it (its `translate`) and all, but nothing in it found, sent or pressed.
        const copy = element.cloneNode(true) as HTMLDialogElement;
        copy.removeAttribute("open");
        copy.querySelectorAll("[id], [name]").forEach((each) => {
          each.removeAttribute("id");
          each.removeAttribute("name");
        });
        copy.inert = true;
        copy.popover = "manual";
        copy.classList.add("shutting");
        document.body.append(copy);
        copy.showPopover();
        const inside = [...element.querySelectorAll("*")];
        const copied = copy.querySelectorAll("*");
        scrolled.forEach((top, each) => {
          const twin = copied[inside.indexOf(each)];
          if (twin) twin.scrollTop = top;
        });
        void sink(copy, parseFloat(element.style.translate.split(" ")[1] ?? "") || 0).then(() => copy.remove());
      });
    };
  }, [dialog]);
}

/** A question over the page that needs an answer before anything else: the browser's own dialog, which
 * sits above everything. A box positioned by hand inside the page sat under the bar at the top, held
 * there by the page's fade-in. Escape or a tap outside it is `onClose`, the answer that changes nothing (but not
 * the second click of a double click on the button that opened it, which lands outside it and shut it again). Its
 * answers are its last `.row`, the one that does it first: on a phone, one under another at the foot of the
 * screen; wider, in a small box in the middle, the one that does it at the right. Only for what cannot be taken
 * back (a delete), or only with a password (signing out), and for what a plan lacks (owner, 2026-12-22: "a popup
 * ... when users click buttons or pages that they have no access too"): anything else is asked in its place on the
 * page. */
export function Prompt({ title, onClose, dismissable = true, children }: {
  title: string;
  onClose: () => void;
  /** False for one that must be answered with its own buttons: Escape and a tap outside do nothing. */
  dismissable?: boolean;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    // Gone, it takes any notice drawn inside it along: drawn again outside (`toast.tsx`).
    return redrawToasts;
  }, []);
  useSink(dialog);
  // Back is the answer that changes nothing, as Escape is; one that must be answered stays (`route.ts`).
  useBack(() => (dismissable ? onClose() : false));
  return (
    <dialog ref={dialog} className="prompt" aria-label={title} onClose={onClose}
            onCancel={(event) => {
              if (!dismissable) event.preventDefault();
            }}
            onClick={(event) => {
              if (dismissable && event.target === dialog.current && event.detail < 2) dialog.current?.close();
            }}>
      <div className="prompt-body">
        <h2>{title}</h2>
        {children}
      </div>
    </dialog>
  );
}

/** A page's worth over the page: its title and Close in a bar that stays while the rest scrolls, and the
 * buttons that finish it (`foot`) in one that stays at its foot. Closed by Close, Escape, Back or a tap outside.
 * On a phone it rises from the foot of the screen, and its title bar drags it down shut or up to all of it, as
 * does a finger drawn down what is in it while that is at its top (`drag.ts`); wider, it is a panel down the right
 * (`styles.css`). The whole job opens in one, and so do Filters and an alert. `wide` is for a document
 * (`docview.tsx`): a page's width where there is room, and all of a phone's screen, not dragged. `whole` is for a
 * menu (More): on a phone it opens all of it, where a tall sheet opens part way. `onClose` answering false keeps it
 * open: what is in it has changes nobody has kept. */
export function Sheet({ title, onClose, foot, wide = false, whole = false, children }: {
  title: string;
  onClose: () => boolean | void;
  foot?: ReactNode;
  wide?: boolean;
  whole?: boolean;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  // Open before it is first drawn, so it is measured open (`useSheetDrag`).
  useLayoutEffect(() => {
    dialog.current?.showModal();
    // Gone, it takes any notice drawn inside it along: drawn again outside (`toast.tsx`).
    return redrawToasts;
  }, []);
  useSheetDrag(dialog, head, body, onClose, whole);
  useSink(dialog);
  // Back closes it and stays on the page (`route.ts`).
  useBack(onClose);
  return (
    // ×, Escape and a tap outside close it themselves: the page that opened it takes it away, and an open
    // dialog taken out of the page is closed. Through the browser's own `close` event, the page was
    // not always told: after a CV was made in it, the sheet shut and stayed mounted, so tapping the
    // job again opened nothing (2026-11-03). Escape is asked here too, before the browser shuts it: one with
    // changes in it may stay. Shut by the browser all the same (a second Escape with nothing done between, which it
    // does not ask about), one that is to stay is opened again.
    <dialog ref={dialog} className={wide ? "sheet wide" : "sheet"} aria-label={title}
            onCancel={(event) => {
              event.preventDefault();
              onClose();
            }}
            onClose={() => {
              if (onClose() === false) dialog.current?.showModal();
            }}
            // The dialog itself is only hit outside its content: that is a tap on the backdrop. A click goes on up:
            // a link in a sheet is the site's own change of page (`route.ts`), where stopped here it was the
            // browser's, the whole site loaded again from More (2026-12-08); a card under one asks `closest("dialog")`.
            onClick={(event) => {
              if (event.target === dialog.current) onClose();
            }}>
      <div className="sheet-head" ref={head}>
        <h2>{title}</h2>
        <button type="button" className="close" aria-label={t.common.close} onClick={onClose}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" /></svg>
        </button>
      </div>
      <div className="sheet-body" ref={body}>{children}</div>
      {foot ? <div className="sheet-foot">{foot}</div> : null}
    </dialog>
  );
}

/** Green shows jobs, red hides them, plain is anything else built one item at a time (links). */
type Tone = "green" | "red" | "plain";

/** One suggested word: tap it to take it. The reason is said, so nobody has to guess why. */
export function Suggested({ tone, term, reason, onTake, onDismiss }: {
  tone: Tone;
  term: string;
  reason: string;
  onTake: () => void;
  onDismiss?: () => void;
}) {
  return (
    <li className="suggestion">
      <button type="button" className={`word ${tone} offer`} onClick={onTake}>
        {tone === "green" ? "+" : "−"} {term}
      </button>
      <span className="reason">{reason}</span>
      {onDismiss ? (
        <button type="button" className="dismiss" aria-label={t.app.noThanks(term)} onClick={onDismiss}>
          ×
        </button>
      ) : null}
    </li>
  );
}

/** Green words show jobs, red words hide them: the chips, the words worth adding, and a box. */
export function Words({ tone, label, hint, tips, values, onChange, suggested = [], suggestedTitle,
                        placeholder = t.app.typeWord, chipClass = "", display = (value) => value,
                        warnLong = false, limits }: {
  tone: Tone;
  label: string;
  hint: string;
  tips?: string[];
  values: string[];
  onChange: (values: string[]) => void;
  suggested?: { term: string; reason: string }[];
  /** What the suggestions are, said above them; they are offers, not words already chosen. */
  suggestedTitle?: string;
  placeholder?: string;
  chipClass?: string;
  /** How a value is shown, when that differs from what is stored (a link without its https://). */
  display?: (value: string) => string;
  /** Say so when a word is a long phrase: a board searches it as one thing and finds little. */
  warnLong?: boolean;
  /** What the server keeps (`libs.contracts.config`): a word outside them is refused here, said why, and never
   * shown as a chip that the server then refuses with every change after it. */
  limits?: { most: number; shortest: number; longest: number };
}) {
  const [draft, setDraft] = useState("");
  const [refused, setRefused] = useState<string | null>(null);
  const box = useRef<HTMLInputElement>(null);
  // Case-insensitive: "Nurse" and "nurse" are the same word to the matcher.
  const has = (word: string) => values.some((each) => each.toLowerCase() === word.toLowerCase());
  const add = (word: string) => {
    const clean = word.trim().replace(/,$/, "").trim();
    const length = clean.replace(/\s+/g, " ").length;
    const refusal = !clean || has(clean) || !limits ? null : length < limits.shortest ? t.app.tooShort(limits.shortest)
      : length > limits.longest ? t.app.tooLong(limits.longest) : values.length >= limits.most ? t.app.tooMany(limits.most)
        : null;
    setRefused(refusal);
    if (refusal) return;
    if (clean && !has(clean)) onChange([...values, clean]);
    setDraft("");
  };
  // The suggestions not taken yet.
  const offered = suggested.filter((each) => !has(each.term));

  return (
    <div className="field">
      <span className="label">{label}</span>
      <span className="hint">{hint}</span>
      <Tips tips={tips} />
      <div className="chips">
        {values.map((value) => (
          <span key={value} className={`word ${tone} ${chipClass}`.trim()} title={value}>
            {display(value)}
            <button type="button" aria-label={t.app.removeWord(value)}
                    onClick={() => onChange(values.filter((each) => each !== value))}>
              ×
            </button>
          </span>
        ))}
      </div>
      {warnLong && values.some((value) => value.trim().split(/\s+/).length > 2) ? (
        <p className="small long-words" role="note">
          {t.app.longWords(values.filter((value) => value.trim().split(/\s+/).length > 2).map((value) => `“${value}”`)
            .join(", "))}
        </p>
      ) : null}
      {/* Folded under their title, which stays in sight (owner, 2026-11-24: "keeping 'Suggested for you — tap one
          to add it' visible but collapsing suggested words"): opened, each is a tap from being taken. */}
      {offered.length ? (
        <details className="suggested-box">
          <summary className="suggested-title">
            {suggestedTitle ?? (tone === "red" ? t.app.suggestedHide : t.app.suggestedAdd)}
            <span className="suggested-count">{offered.length}</span>
          </summary>
          <ul className="suggestions">
            {offered.map((each) => (
              <Suggested key={each.term} tone={tone} term={each.term} reason={said(each.reason)}
                         onTake={() => add(each.term)} />
            ))}
          </ul>
        </details>
      ) : null}
      <div className="row add-word">
        <input
          ref={box}
          value={draft}
          aria-label={t.app.addTo(label)}
          placeholder={placeholder}
          onChange={(event) => {
            setDraft(event.target.value);
            setRefused(null);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === ",") {
              event.preventDefault();
              add(draft);
            }
          }}
        />
        {/* Never greyed out: a button that looks dead does not say "you can add your own". Empty, it
            puts the cursor in the box. */}
        <button type="button" className={`add ${tone}`}
                onClick={() => (draft.trim() ? add(draft) : box.current?.focus())}>
          {t.app.add}
        </button>
      </div>
      {refused ? <p className="small error" role="alert">{refused}</p> : null}
    </div>
  );
}

/** How many matches are offered under a box at once: a few, so the right one is seen at a glance. */
const CHOOSE_MATCHES = 8;

/** Picking from a long list by typing (a country, a language): each one picked a chip, and the ones that match
 * what is typed offered under the box, a tap from being taken. The site's own, not the browser's `<datalist>`,
 * which a computer drew as a plain list of its own and an iPhone hardly at all (owner, 2026-12-10: "looks weird").
 * A page of buttons with "Show 54 more" under it was the other way, and the longer one. `most`: how many may be
 * picked. */
export function Choose({ label, hint, tips, options, values, onChange, placeholder = t.app.typeToFind, most }: {
  label: string;
  hint?: string;
  tips?: string[];
  options: { value: string; label: string }[];
  values: string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  most?: number;
}) {
  const [draft, setDraft] = useState("");
  const named = (value: string) => options.find((option) => option.value === value)?.label ?? value;
  const full = most !== undefined && values.length >= most;
  const typed = draft.trim().toLowerCase();
  // The ones not picked yet that have what is typed, those that start with it first.
  const matches = typed ? options.filter((option) => !values.includes(option.value)
                                         && option.label.toLowerCase().includes(typed))
    .sort((a, b) => Number(!a.label.toLowerCase().startsWith(typed)) - Number(!b.label.toLowerCase().startsWith(typed)))
    .slice(0, CHOOSE_MATCHES) : [];
  // Enter or "+ Add": the one named exactly, else the best match.
  const add = (value?: string) => {
    const found = value ?? (options.find((option) => option.label.toLowerCase() === typed) ?? matches[0])?.value;
    if (found && !full && !values.includes(found)) onChange([...values, found]);
    if (found) setDraft("");
  };
  return (
    <div className="field">
      <span className="label">{label}</span>
      {hint ? <span className="hint">{hint}</span> : null}
      <Tips tips={tips} />
      <div className="chips">
        {values.map((value) => (
          <span key={value} className="word plain">
            {named(value)}
            <button type="button" aria-label={t.app.removeWord(named(value))}
                    onClick={() => onChange(values.filter((each) => each !== value))}>×</button>
          </span>
        ))}
      </div>
      {full ? <p className="picker-hint">{t.app.mostPicked(most)}</p> : (
        <>
          <div className="row add-word">
            <input value={draft} aria-label={t.app.addTo(label)} placeholder={placeholder} autoComplete="off"
                   onChange={(event) => setDraft(event.target.value)}
                   onKeyDown={(event) => {
                     if (event.key === "Enter") {
                       event.preventDefault();
                       add();
                     }
                   }} />
            <button type="button" className="add plain" onClick={() => add()}>{t.app.add}</button>
          </div>
          {matches.length ? (
            <ul className="choose-matches" aria-label={t.app.matching}>
              {matches.map((option) => (
                <li key={option.value}>
                  <button type="button" className="word plain offer" onClick={() => add(option.value)}>
                    {option.label}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
    </div>
  );
}

/** One big button that takes a file, tapped or dropped on. Quiet when it is not the page's main thing. */
export function UploadButton({ label, busy, accept, quiet = false, onFile }: {
  label: string;
  busy: boolean;
  /** The file types the server reads, as it lists them. */
  accept: string[];
  quiet?: boolean;
  onFile: (file: File) => void;
}) {
  const [over, setOver] = useState(false);
  return (
    <label
      className={["drop", over && "over", quiet && "quiet"].filter(Boolean).join(" ")}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        const file = event.dataTransfer.files[0];
        if (file && !busy) onFile(file);
      }}
    >
      <input
        type="file"
        accept={accept.join(",")}
        disabled={busy}
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onFile(file);
          event.target.value = "";
        }}
      />
      <span className="drop-button">{busy ? t.app.readingFile : label}</span>
      <span className="drop-hint">{t.app.dropHint}</span>
    </label>
  );
}

/** A bin: delete. Drawn once, for every button that deletes (the bell, Admin, My documents). */
export function BinIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M4 7h16" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      <path d="M9 7V5.5A1.5 1.5 0 0110.5 4h3A1.5 1.5 0 0115 5.5V7"
            stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
      <path d="M6 7l.8 11.2A2 2 0 008.8 20h6.4a2 2 0 002-1.8L18 7"
            stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
    </svg>
  );
}

/** A pencil: change it. */
export function EditIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M4.5 19.5l.9-3.9L16.2 4.8a1.6 1.6 0 012.3 0l.7.7a1.6 1.6 0 010 2.3L8.4 18.6l-3.9.9zM14.5 6.5l3 3"
            stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** An arrow into a tray: download. */
export function DownloadIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M12 4v11M7 10l5 5 5-5M5 20h14" stroke="currentColor" strokeWidth="1.7"
            strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
