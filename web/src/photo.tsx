/** A photo on a CV, kept on this device and never sent to the server (owner, 2026-12-10: employers in Hungary and
 * elsewhere expect one, and "we do not want to store personal data, and we avoid it if possible at all times").
 *
 * The server keeps only whether their CVs carry one (`/templates/photo`). A CV made with it on is printed with a box
 * beside the name, drawn in a white stand-in of 3 by 4 pixels (`libs.templates.PHOTO_BOX`). As it downloads, the
 * photo kept here takes the stand-in's place in the PDF (`withPhoto`): a PDF can have a change added at its end with
 * nothing before it rewritten, as a signed one does, so its page, its words and what an ATS reads stay as printed.
 * The page opened in the site shows it from here too (`photoStyle`).
 *
 * The photo is made once, as it is picked: the middle of it in the box's shape, 3:4, at 450 by 600 pixels (over 500
 * dots an inch at 21 by 28 mm), as a JPEG drawn again from its pixels, which leaves behind whatever else the camera
 * wrote in the file, such as where it was taken. It is forgotten on sign-out with everything else the site keeps.
 */
import { type MouseEvent, type ReactNode, useState, useSyncExternalStore } from "react";

import { ApiError, file } from "./api";
import { t } from "./i18n";
import { toast } from "./toast";
import { Error, useAction } from "./ui";

const KEY = "cv-photo";
const WIDTH = 450;
const HEIGHT = 600;
const changed = new EventTarget();

function kept(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function told(): void {
  changed.dispatchEvent(new Event("change"));
}

/** The photo on this device, as a JPEG's data address, or null; drawn again wherever it changes, in any tab. */
export function usePhoto(): string | null {
  return useSyncExternalStore((then) => {
    changed.addEventListener("change", then);
    window.addEventListener("storage", then);
    return () => {
      changed.removeEventListener("change", then);
      window.removeEventListener("storage", then);
    };
  }, kept);
}

export function forgetPhoto(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing kept, nothing to forget.
  }
  told();
}

/** The picked file as it is, as an address the site's own rules let a picture come from (`guard.POLICY`: data,
 * never blob). */
function read(picked: File): Promise<string> {
  return new Promise((done, failed) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result));
    reader.onerror = () => failed(reader.error);
    reader.readAsDataURL(picked);
  });
}

/** The picked file as the photo: the middle of it in 3:4, a tall one from nearer its top, where a face is. */
async function made(picked: File): Promise<string> {
  try {
    const image = new Image();
    image.src = await read(picked);
    await image.decode();
    const [wide, tall] = [image.naturalWidth, image.naturalHeight];
    const unit = Math.min(wide / 3, tall / 4);
    const canvas = Object.assign(document.createElement("canvas"), { width: WIDTH, height: HEIGHT });
    const pen = canvas.getContext("2d")!;
    // A see-through picture prints on white, as the page it goes on is.
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, WIDTH, HEIGHT);
    pen.drawImage(image, (wide - 3 * unit) / 2, (tall - 4 * unit) / 4, 3 * unit, 4 * unit, 0, 0, WIDTH, HEIGHT);
    return canvas.toDataURL("image/jpeg", 0.9);
  } catch {
    throw new ApiError(0, t.photo.notAPicture);
  }
}

export async function keepPhoto(picked: File): Promise<void> {
  const photo = await made(picked);
  try {
    localStorage.setItem(KEY, photo);
  } catch {
    throw new ApiError(0, t.photo.notKept);
  }
  told();
}

/** What makes a page opened in the site show the photo in its box: inside the page's own tree, never in its body,
 * which is what a change sends back. */
export function photoStyle(photo: string): string {
  return `.cv-photo { background-image: url("${photo}") !important; }`;
}

type Bytes = Uint8Array<ArrayBuffer>;
const latin1 = new TextDecoder("latin1");
const ascii = new TextEncoder();

/** The PDF with `jpeg` in the stand-in's place, or null where it has none: a letter, or a CV made without the box.
 * Chrome writes a PDF's objects one after another and an old-style list of where each starts, so the photo is one
 * object added at the end under the stand-in's number, with a list of where it is and the old list's place. */
export function withPhoto(pdf: Bytes, jpeg: Bytes): Bytes | null {
  // One character a byte, so a place in the text is the same place in the file.
  const text = latin1.decode(pdf);
  let number: string | null = null;
  for (const found of text.matchAll(/(\d+) 0 obj\s*<</g)) {
    const ends = [text.indexOf("stream", found.index), text.indexOf("endobj", found.index)].filter((at) => at > 0);
    const head = text.slice(found.index, Math.min(...ends));
    if (/\/Subtype\s*\/Image\b/.test(head) && /\/Width\s+3\b/.test(head) && /\/Height\s+4\b/.test(head)) {
      number = found[1] ?? null;
      break;
    }
  }
  const trailer = text.slice(text.lastIndexOf("trailer"));
  const [size, root] = [/\/Size\s+(\d+)/.exec(trailer)?.[1], /\/Root\s+\d+\s+\d+\s+R/.exec(trailer)?.[0]];
  const info = /\/Info\s+\d+\s+\d+\s+R/.exec(trailer)?.[0] ?? "";
  const before = /startxref\s+(\d+)/.exec(text.slice(text.lastIndexOf("startxref")))?.[1];
  if (!number || !size || !root || !before) return null;
  const gap = text.endsWith("\n") ? "" : "\n";
  const at = pdf.length + gap.length;
  const opens = `${number} 0 obj\n<</Type /XObject /Subtype /Image /Width ${WIDTH} /Height ${HEIGHT} /ColorSpace `
    + `/DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length}>>\nstream\n`;
  const closes = "\nendstream\nendobj\n";
  const list = at + opens.length + jpeg.length + closes.length;
  const end = `xref\n0 1\n0000000000 65535 f \n${number} 1\n${String(at).padStart(10, "0")} 00000 n \n`
    + `trailer\n<</Size ${size} ${root} ${info} /Prev ${before}>>\nstartxref\n${list}\n%%EOF\n`;
  const parts = [pdf, ascii.encode(gap + opens), jpeg, ascii.encode(closes + end)];
  const out = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.length;
  }
  return out;
}

function bytesOf(photo: string): Bytes {
  return Uint8Array.from(atob(photo.slice(photo.indexOf(",") + 1)), (each) => each.charCodeAt(0));
}

/** A made document's download link, with the photo put in where the document has a box for it and this device has
 * the photo. Without a photo here, the link downloads as it always did. */
export function withPhotoOnClick(event: MouseEvent<HTMLAnchorElement>): void {
  const photo = kept();
  if (!photo) return;
  event.preventDefault();
  const href = event.currentTarget.href;
  void (async () => {
    try {
      const { bytes, name } = await file(href);
      const saved = Object.assign(document.createElement("a"), {
        href: URL.createObjectURL(new Blob([withPhoto(bytes, bytesOf(photo)) ?? bytes], { type: "application/pdf" })),
        download: name ?? "cv.pdf",
      });
      saved.click();
      // Let go once the browser has the file: at once, a browser can lose the download it was starting.
      window.setTimeout(() => URL.revokeObjectURL(saved.href), 60_000);
    } catch (caught) {
      toast({ text: caught instanceof ApiError ? caught.detail : t.build.didNotWork });
    }
  })();
}

/** A button that picks a picture from the phone or the computer as the photo. */
export function PhotoButton({ label, onPicked }: { label: string; onPicked?: () => Promise<void> }) {
  const pick = useAction(async (picked: File) => {
    await keepPhoto(picked);
    await onPicked?.();
  });
  return (
    <>
      <label className="button secondary photo-file">
        <input type="file" accept="image/*" disabled={pick.busy}
               onChange={(event) => {
                 const picked = event.target.files?.[0];
                 if (picked) void pick.run(picked);
                 event.target.value = "";
               }} />
        {pick.busy ? t.common.loading : label}
      </label>
      <Error>{pick.error}</Error>
    </>
  );
}

/** The photo on this device in the shape of its box on the page, or a head and shoulders where there is none, with
 * the buttons that pick and remove it and where it is kept: in sight whether or not their CVs carry it (owner,
 * 2026-12-10: "make it appear, and only use the turn on button for usage"). What sits beside it says what it is
 * for; `onPicked` and `onRemoved` are what else a pick or a removal does. */
function Photo({ children, onPicked, onRemoved }: {
  children: ReactNode;
  onPicked?: () => Promise<void>;
  onRemoved?: () => Promise<void>;
}) {
  const photo = usePhoto();
  const remove = useAction(async () => {
    forgetPhoto();
    await onRemoved?.();
  });
  return (
    <div className="photo-pick">
      <div className="photo-row">
        <span className="photo-frame">
          {photo ? <img src={photo} alt={t.photo.yours} /> : (
            <svg viewBox="0 0 30 40" aria-hidden="true">
              <circle cx="15" cy="15" r="6" />
              <path d="M4 38c0-7 5-12 11-12s11 5 11 12" />
            </svg>
          )}
        </span>
        <div className="photo-about">
          {children}
          <div className="photo-acts">
            <PhotoButton label={photo ? t.photo.change : t.photo.choose} onPicked={onPicked} />
            {photo ? (
              <button type="button" className="secondary" disabled={remove.busy} onClick={() => void remove.run()}>
                {t.photo.remove}
              </button>
            ) : null}
          </div>
          <Error>{remove.error}</Error>
        </div>
      </div>
      <p className="small muted">{t.photo.onlyHere}</p>
    </div>
  );
}

/** Above the looks: the photo, and the switch that alone decides whether CVs carry it. */
export function PhotoPick({ on, onTurned }: { on: boolean; onTurned: (on: boolean) => Promise<void> }) {
  const [said, setSaid] = useState<string | null>(null);
  const turn = useAction(async (next: boolean) => {
    await onTurned(next);
    setSaid(next ? t.photo.fromNow : null);
  });
  return (
    <Photo>
      <label className="pick">
        <input type="checkbox" role="switch" checked={on} disabled={turn.busy} onChange={() => void turn.run(!on)} />
        <span>{t.photo.onCvs}</span>
      </label>
      <p className="small muted">{t.photo.why}</p>
      {said ? <p className="small" role="status">{said}</p> : null}
      <Error>{turn.error}</Error>
    </Photo>
  );
}

/** Onboarding's, under their CV: the same photo with no switch to find (owner, 2026-12-10: "not as something you
 * need to tick but as something that clearly appears"). Added, it is on their CVs; taken away, it is off them. */
export function PhotoOffer({ onTurned }: { onTurned: (on: boolean) => Promise<void> }) {
  return (
    <Photo onPicked={() => onTurned(true)} onRemoved={() => onTurned(false)}>
      <strong>{t.photo.offer}</strong>
      <p className="small muted">{t.photo.why}</p>
    </Photo>
  );
}
