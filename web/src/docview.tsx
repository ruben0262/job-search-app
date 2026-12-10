/** A made CV or cover letter, opened (owner, 2026-12-09: "view and edit cv and cover letters before they download
 * it"): the page its PDF was printed from, drawn as a sheet of A4 at whatever size the screen has room for, so a
 * phone shows it too, where a PDF is only a download. Edit makes the page itself the thing typed in: its words
 * change and nothing else can (what is pasted comes in as plain text, and the server keeps only the markup a look
 * lays out). Save asks first, then sends the page's body back: a worker prints it again, and the page and its PDF
 * are replaced together (`saved_routes.change_page`). Download is that PDF.
 *
 * It is drawn as its pages (owner, 2026-12-09: "see the pages just like we do with word or google doc"): the
 * sheet is as tall as the pages its words take, and where one ends is marked in its margins (`pagesOf`), so a line
 * typed in that starts another page is seen to. Nothing of the file's markup is ever shown.
 *
 * The page is the server's own, cleaned as it was made and again as it is saved (`build.clean`), and parsed into an
 * `<html>` of its own inside a shadow root, as a look's picture is (`templates.tsx`): its stylesheet applies as in
 * a page of its own and the site's cannot reach it. The fonts it is printed in come with this file (`docfonts/`,
 * `web/scripts/docfonts.py`): no phone has them, and in another font every line breaks somewhere else. They are
 * the site's under names of their own (`FACE`), which only a page drawn here asks for.
 *
 * A CV made with a box for their photo shows the photo kept on this device in it, and downloads with it
 * (`photo.tsx`); with none on this device, it says so over the page, with the button that adds one.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import "./docfonts/faces.css";
import { ApiError, api, type Schema } from "./api";
import { said, t } from "./i18n";
import { useKept } from "./kept";
import { type Opened, pageOf } from "./opened";
import { PhotoButton, photoStyle, usePhoto, withPhotoOnClick } from "./photo";
import { toast } from "./toast";
import { Banner, Prompt, Sheet, useAction } from "./ui";

type Page = Schema<"DocumentPage">;
type Change = Schema<"EditStatus">;

/** Shown at under this much of its size, a page's words are too small to read or to type in. On a screen that
 * small a tap on the page, or changing it, lays it out again as wide as the screen, its words `READ` times their
 * printed size, and more where a look's are small: never under `TYPED` pixels, under which an iPhone zooms in on
 * whatever is typed in (a look printed in 9.5pt came to 15.8, measured at 600px, 2026-12-09). */
const SMALL = 0.75;
const READ = 1.25;
const TYPED = 16;
/** How often a change being saved is asked about: it is one print, about a second. */
const POLL_MS = 400;
/** Before a look's word for a font, the name `docfonts/faces.css` has it under (`PREFIX` in the script that
 * writes it). */
const FACE = "Doc ";

/** The page's fonts as this file carries them, each before the look's own word for it: "Doc Lato", then Lato and
 * the rest as the look lists them. A look names its fonts once, on its `<body>`. */
function inOurFonts(body: HTMLElement): void {
  body.style.fontFamily = getComputedStyle(body).fontFamily.split(",")
    .flatMap((family) => [`"${FACE}${family.trim().replace(/["']/g, "")}"`, family]).join(",");
}

const padding = (page: HTMLElement, side: "Left" | "Right") => getComputedStyle(page)[`padding${side}`];

/** The pages a sheet's words take, and where each ends, down from the sheet's top: a printed page holds the sheet's
 * height less its top and bottom margins, which a screen draws once, as the padding of the page. Whether there is
 * a second page is exact. An end after the first can fall a few lines late: a part its look never splits (a job
 * and its points) moves to the next page whole, and only the printer knows which. `scale` is what the sheet is
 * drawn at, which a measured height has in it. */
function pagesOf(host: HTMLElement, page: HTMLElement, scale: number): { tall: number | null; ends: number[] } {
  const padding = getComputedStyle(page);
  const [top, bottom] = [parseFloat(padding.paddingTop), parseFloat(padding.paddingBottom)];
  const holds = parseFloat(getComputedStyle(host).minHeight) - top - bottom;
  if (!(holds > 0)) return { tall: null, ends: [] };
  const words = page.getBoundingClientRect().height / scale - top - bottom;
  // Half a pixel of rounding is not a page.
  const pages = Math.max(1, Math.ceil((words - 0.5) / holds));
  return {
    tall: pages > 1 ? top + pages * holds + bottom : null,
    ends: Array.from({ length: pages - 1 }, (_, at) => top + (at + 1) * holds),
  };
}

/** The page's own tree, apart from the site's. A link in it goes nowhere: the document is read and changed here,
 * and a tap on its email address would have left the site. */
function rootOf(host: HTMLElement): ShadowRoot {
  if (host.shadowRoot) return host.shadowRoot;
  const root = host.attachShadow({ mode: "open" });
  root.addEventListener("click", (event) => {
    if ((event.target as Element | null)?.closest?.("a")) event.preventDefault();
  });
  return root;
}

export function DocumentView({ id, kind, title, edit = false, onClose }: Opened & { onClose: () => void }) {
  const path = pageOf(id);
  const { data, set, failed } = useKept<Page>(path);
  const stage = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const html = data?.html ?? null;
  const margin = data?.margin ?? "";
  const [wanted, setEditing] = useState(edit);
  const editing = wanted && html !== null;
  const [dirty, setDirty] = useState(false);
  // What is asked before a change is kept or lost: on Save, and on the way out of typing or out of the document
  // with changes nobody kept.
  const [asking, setAsking] = useState<"save" | "cancel" | "close" | null>(null);
  // On a screen too small to read the whole page on: whether it is one, and whether the page was tapped to be
  // read bigger.
  const [small, setSmall] = useState(false);
  const [big, setBig] = useState(false);
  const name = title ? `${t.card.label[kind]} · ${title}` : t.card.label[kind];
  const photo = usePhoto();
  const boxed = html?.includes('class="cv-photo"') ?? false;

  /** The page at the size there is room for: all of its width in sight, never bigger than printed; or, read
   * bigger or changed on a small screen, laid out again at the screen's width. Its printed margins are the padding
   * of its `<html>`: a screen has no `@page`, and without them a line breaks somewhere else. */
  const fit = useCallback(() => {
    const [room, host] = [stage.current, paper.current];
    const root = host?.shadowRoot;
    const page = root?.firstElementChild as HTMLElement | null | undefined;
    if (!room || !host || !root || !page) return;
    host.classList.remove("reflow");
    host.style.width = "";
    host.style.minHeight = "";
    const [whole, width] = [host.offsetWidth, room.clientWidth];
    const reflow = (editing || big) && width < whole * SMALL;
    const words = getComputedStyle(page.querySelector("body")!);
    const read = Math.max(READ, TYPED / (parseFloat(words.fontSize) * (Number(words.zoom) || 1)));
    if (reflow) {
      host.classList.add("reflow");
      host.style.width = `${width / read}px`;
    }
    page.style.padding = reflow ? "0" : margin;
    const scale = reflow ? read : Math.min(1, width / whole);
    host.style.transform = `scale(${scale})`;
    // Its pages, where it is laid out as it prints: the marks beside the page in its tree, never in what is
    // typed in or sent back, and drawn again only where they moved (the page itself is never taken out of the
    // tree: that would take the caret from whoever is typing).
    const { tall, ends } = reflow ? { tall: null, ends: [] } : pagesOf(host, page, scale);
    host.style.minHeight = tall ? `${tall}px` : "";
    const marks = [...root.children].slice(1) as HTMLElement[];
    if (marks.length !== ends.length || marks.some((mark, at) => mark.style.top !== `${ends[at]}px`)) {
      marks.forEach((mark) => mark.remove());
      root.append(...ends.map((end, at) => {
        const mark = document.createElement("div");
        mark.setAttribute("part", "page-end");
        mark.style.top = `${end}px`;
        mark.style.setProperty("--left", padding(page, "Left"));
        mark.style.setProperty("--right", padding(page, "Right"));
        mark.textContent = t.docview.page(at + 2);
        return mark;
      }));
    }
    room.style.height = `${Math.ceil(host.offsetHeight * scale)}px`;
    setSmall(width < whole * SMALL);
  }, [editing, big, margin]);

  // Drawn from what the server keeps, and again once a change is saved or given up; never while it is typed in,
  // or what was typed would go.
  useLayoutEffect(() => {
    const host = paper.current;
    if (!host || html === null) return;
    const root = rootOf(host);
    if (!editing || !root.firstChild) {
      const page = document.createElement("html");
      page.innerHTML = html;
      // Laid out by the fonts' own widths, as a printer does: a screen's rounding of them moved line breaks.
      page.style.textRendering = "geometricPrecision";
      root.replaceChildren(page);
      inOurFonts(page.querySelector("body")!);
    }
    fit();
  }, [html, editing, fit]);

  // The photo on this device in the page's box, from the page's head: its body is what a change sends back. The box
  // itself is not typed in, so a key pressed beside it cannot take it out.
  useLayoutEffect(() => {
    const page = paper.current?.shadowRoot?.firstElementChild;
    const box = page?.querySelector(".cv-photo");
    if (!page || !box) return;
    box.setAttribute("contenteditable", "false");
    let style = page.querySelector("head style.photo");
    if (!style) {
      style = Object.assign(document.createElement("style"), { className: "photo" });
      page.querySelector("head")?.append(style);
    }
    style.textContent = photo ? photoStyle(photo) : "";
  }, [photo, html, editing]);

  // Fitted again as the room changes (a phone turned, a window dragged) and as the page does (its fonts arriving,
  // a line typed or taken out: the page and not its sheet, which stays as tall as its pages while the words on the
  // last one go). A frame later, not inside the observer: a size changed there is one it reports again.
  useEffect(() => {
    const page = paper.current?.shadowRoot?.firstElementChild;
    if (!stage.current || !page) return;
    let frame = 0;
    const watch = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(fit);
    });
    watch.observe(stage.current);
    watch.observe(page);
    return () => {
      cancelAnimationFrame(frame);
      watch.disconnect();
    };
  }, [fit, html]);

  const save = useAction(async (then: "stay" | "close") => {
    const body = paper.current?.shadowRoot?.querySelector("body")?.innerHTML ?? "";
    let change = await api.post<Change>(path, { body });
    while (change.state === "saving") {
      await new Promise((later) => window.setTimeout(later, POLL_MS));
      change = await api.get<Change>(`/saved/edits/${change.id}`);
    }
    if (change.state === "failed") throw new ApiError(0, change.detail ? said(change.detail) : t.docview.notSaved);
    const next = await api.get<Page>(path);
    set(() => next);
    setDirty(false);
    setEditing(false);
    toast({ text: t.docview.saved(next.pages ?? null, next.pages !== data?.pages) });
    if (then === "close") onClose();
  });

  // Typed in: the page's own body, header and all. Only words go in: no bold or italic from the keyboard (a look
  // has its own), nothing dragged in, and what is pasted as plain text. A line break is a new paragraph or bullet,
  // as Enter is: a bare one is white space to every look, and was gone once saved.
  useEffect(() => {
    const body = paper.current?.shadowRoot?.querySelector("body");
    if (!body || !editing || save.busy) return;
    // Kept at once, not when React next has a moment: a key pressed inside a shadow root is no event to it
    // (`window.event` is empty there), and an Escape right behind the first letter found nothing to ask about.
    const typed = () => flushSync(() => setDirty(true));
    const pasted = (event: ClipboardEvent) => {
      event.preventDefault();
      document.execCommand("insertText", false, event.clipboardData?.getData("text/plain") ?? "");
    };
    const dropped = (event: Event) => event.preventDefault();
    const before = (event: InputEvent) => {
      if (event.inputType.startsWith("format")) event.preventDefault();
      if (event.inputType !== "insertLineBreak") return;
      event.preventDefault();
      document.execCommand("insertParagraph");
    };
    body.contentEditable = "true";
    body.setAttribute("aria-label", name);
    // With a keyboard in front of them, its keys go to the page at once. A phone's comes up when the line to
    // change is tapped, not over half the page before one is chosen.
    if (matchMedia("(pointer: fine)").matches) body.focus({ preventScroll: true });
    body.addEventListener("input", typed);
    body.addEventListener("paste", pasted);
    body.addEventListener("drop", dropped);
    body.addEventListener("beforeinput", before);
    return () => {
      body.contentEditable = "false";
      body.removeEventListener("input", typed);
      body.removeEventListener("paste", pasted);
      body.removeEventListener("drop", dropped);
      body.removeEventListener("beforeinput", before);
    };
  }, [editing, save.busy, html, name]);

  /** Out of typing, or out of the document: at once with nothing to lose, asked first with changes nobody kept
   * (false: it stays open, `Sheet`). One being saved is on its way already, and says so when it is. */
  const leave = (how: "cancel" | "close") => {
    if (dirty && !save.busy) {
      setAsking(how);
      return false;
    }
    if (how === "close") onClose();
    else setEditing(false);
  };

  const foot = !data ? undefined : editing ? (
    <>
      {small ? null : <span className="doc-pages small muted">{t.docview.typeHere}</span>}
      {/* Where Edit was: the second click of a double click on Edit is not a Cancel. */}
      <button type="button" className="secondary" disabled={save.busy}
              onClick={(event) => void (event.detail > 1 || leave("cancel"))}>
        {t.common.cancel}
      </button>
      <button type="button" disabled={!dirty || save.busy} onClick={() => setAsking("save")}>
        {save.busy ? t.common.saving : t.common.save}
      </button>
    </>
  ) : (
    <>
      {data.pages ? <span className="doc-pages small muted">{t.docview.pages(data.pages)}</span> : null}
      {html === null ? null : (
        <button type="button" className="secondary" onClick={() => setEditing(true)}>{t.docview.edit}</button>
      )}
      <a className="button" href={data.download_url} download onClick={withPhotoOnClick}>{t.documents.download}</a>
    </>
  );

  return (
    <>
      <Sheet wide title={name} onClose={() => leave("close")} foot={foot}>
        {save.error ? <Banner level="error">{save.error}</Banner> : null}
        {boxed && !photo && !editing ? (
          <Banner level="info">
            <span>{t.photo.notHere}</span>
            <PhotoButton label={t.photo.choose} />
          </Banner>
        ) : null}
        {!data ? (
          <p className="muted small">{failed ? t.docview.notOpened : t.common.loading}</p>
        ) : html === null ? (
          <p className="muted">{t.docview.madeBefore}</p>
        ) : (
          <>
            {small ? (
              <p className="small muted doc-hint">
                {editing ? t.docview.bigger : big ? t.docview.tapForPage : t.docview.tapToRead}
              </p>
            ) : null}
            <div className={editing ? "doc-stage typing" : "doc-stage"} ref={stage} aria-busy={save.busy}>
              <div className="doc-paper" ref={paper} onClick={() => editing || setBig(!big)} />
            </div>
          </>
        )}
      </Sheet>
      {asking ? (
        <Prompt title={t.docview.saveTitle} onClose={() => setAsking(null)}>
          <p className="small muted">{t.docview.saveBody(kind)}</p>
          <div className="row">
            <button type="button"
                    onClick={() => {
                      setAsking(null);
                      void save.run(asking === "close" ? "close" : "stay");
                    }}>
              {t.common.save}
            </button>
            {asking === "save" ? null : (
              <button type="button" className="secondary"
                      onClick={() => {
                        setAsking(null);
                        setDirty(false);
                        if (asking === "close") onClose();
                        else setEditing(false);
                      }}>
                {t.docview.dontSave}
              </button>
            )}
            <button type="button" className="secondary" onClick={() => setAsking(null)}>
              {t.docview.keepEditing}
            </button>
          </div>
        </Prompt>
      ) : null}
    </>
  );
}
