/** My documents: what was made for you first, then what it is made from (your files, your name and links, About
 * you), then how it looks (2026-12-04: the order of what is opened most; the owner's order of 2026-11-08 put who you
 * are first). Every box keeps itself as it is typed in: no Save buttons.
 *
 * `Files` is also onboarding's first screen, and the sheet a Make button opens without the file it needs.
 */
import { useEffect, useRef, useState } from "react";

import { AboutNudge, type AboutLength, countWords, needsMore } from "../about";
import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { MemberLock } from "../membership";
import { TemplatePicks } from "../templates";
import { ago, useNow } from "../time";
import { toast } from "../toast";
import { Autosaved, BinIcon, Card, DownloadIcon, Error, Field, Prompt, UploadButton, Words, useAction,
         useAutosave } from "../ui";

type DocumentList = Schema<"DocumentList">;

/** What this page reads, as `kept.ts` keeps it: shown at once on every visit. */
export const DOCUMENTS = "/documents";
export const SAVED = "/saved";
export const HISTORY = "/onboarding/history";
export const IDENTITY = "/onboarding/identity";

/** Their documents, as last read, read again on every visit and after every change. */
export function useDocuments() {
  const { data: list, reload } = useKept<DocumentList>(DOCUMENTS);
  return { list, reload };
}

/** What is suggested right now, so a save can say how many words it found. */
async function suggested(): Promise<Set<string>> {
  const body = await api.get<Schema<"WordSuggestions">>("/suggestions");
  return new Set([...body.green, ...body.red].map((each) => each.term));
}

export function DocumentsPage({ areas, about, focus, onChanged, starter }: {
  /** What their plan gives (`libs.membership.PLANS`): a membership's makes CVs; without it, where they are. */
  areas: string[];
  /** How much their About you says (`/dashboard`): too little, and a note over its box asks for more. */
  about: AboutLength;
  /** Sent here to write About you (`?about`, from the bell's note): its box, ready to type in. */
  focus: boolean;
  /** About you saved: the dashboard read again, so the menu's dot and the bell's note go once it says enough. */
  onChanged: () => void;
  /** On Starter, whose way up is moving up. */
  starter: boolean;
}) {
  const makes = areas.includes("cvs");
  const { list, reload } = useDocuments();
  const [before, setBefore] = useState<Set<string> | null>(null);

  useEffect(() => {
    void suggested().then(setBefore).catch(() => undefined);
  }, []);

  // Every save is read by rules on the spot, so the new suggestions are already there to count: said only when
  // there are some, as "Saved" is said beside the box that kept itself.
  const saved = async () => {
    await reload();
    const after = await suggested().catch(() => before ?? new Set<string>());
    const found = [...after].filter((term) => !before?.has(term)).length;
    if (found) {
      toast({ text: `We found ${found} new word${found === 1 ? "" : "s"} for you.`,
              links: [{ href: "/words", label: "See them in My search" }] });
    }
    setBefore(after);
  };

  return (
    <>
      <h1>Your CV and the rest</h1>

      <Card title="Made for you">
        <Made makes={makes} starter={starter} />
      </Card>
      {/* What every document is made from. While About you says too little, a note over it says why it matters
          (owner, 2026-11-22). */}
      <Card title="Your details">
        <Files list={list} onChanged={saved} />
        <Identity />
        {needsMore(about) ? <AboutNudge about={about} areas={areas} /> : null}
        <AboutYou focus={focus} onSaved={() => {
          void saved();
          onChanged();
        }} />
      </Card>
      <Card title="How your CVs and cover letters look">
        <TemplatePicks />
      </Card>
    </>
  );
}

/** "Made": how old a kept document may be and still be shown, in days. */
const MADE: [string, number | null][] = [["Made any time", null], ["Made over a week ago", 7],
                                         ["Made over a month ago", 30], ["Made over 3 months ago", 90]];

/** The documents made for jobs and kept: how full the storage is, and the documents themselves, folded
 * until opened (owner, 2026-11-02). A search and an age pick some out, to download or to delete: the
 * old ones go, the newest stay. Any made before stay theirs; new ones are a membership's. */
function Made({ makes, starter }: { makes: boolean; starter: boolean }) {
  const { data: kept, set } = useKept<Schema<"SavedDocuments">>(SAVED);
  const [query, setQuery] = useState("");
  const [older, setOlder] = useState<number | null>(null);
  const [sure, setSure] = useState(false);
  const remove = useAction(async (id: number) => {
    const left = await api.del<Schema<"SavedDocuments">>(`/saved/${id}`);
    set(() => left);
  });
  const removeShown = useAction(async (ids: number[]) => {
    const params = new URLSearchParams(ids.map((id) => ["ids", `${id}`]));
    const left = await api.del<Schema<"SavedDocuments">>(`/saved?${params}`);
    set(() => left);
    setSure(false);
  });

  if (!kept) return <p className="muted small">Loading…</p>;
  const megabytes = (bytes: number) => `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  const share = kept.allowance_bytes ? Math.min(kept.used_bytes / kept.allowance_bytes, 1) : 0;
  const full = kept.allowance_bytes !== null && share >= 0.95;
  const words = query.trim().toLowerCase();
  const before = older === null ? null : Date.now() - older * 86_400_000;
  const shown = kept.documents.filter((each) =>
    (!words || `${each.job_title ?? ""} ${each.company ?? ""}`.toLowerCase().includes(words))
    && (before === null || new Date(each.created_at).getTime() < before));
  const many = shown.length === 1 ? "this one"
    : shown.length === kept.documents.length ? `all ${shown.length}` : `these ${shown.length}`;
  return (
    <>
      <p className="small muted">
        Each one you make is kept here to download again, the newest for each job.
      </p>
      {kept.allowance_bytes !== null ? (
        <div className="storage" role="meter" aria-label="Storage used" aria-valuemin={0}
             aria-valuemax={kept.allowance_bytes} aria-valuenow={kept.used_bytes}>
          <div className="storage-bar"><span style={{ width: `${share * 100}%` }} className={full ? "full" : ""} /></div>
          <span className="small">
            {megabytes(kept.used_bytes)} of {megabytes(kept.allowance_bytes)} used
            {full ? " — full: new ones are not kept until you delete some" : ""}
          </span>
        </div>
      ) : null}
      {!makes ? (
        // What it is stays said; the way to it is one button (CLAUDE.md §0).
        <MemberLock starter={starter}>CVs and cover letters for each job come with a membership.</MemberLock>
      ) : null}
      {kept.documents.length === 0 ? (
        <p className="muted">None yet.{makes ? " Tap “Make my CV” under a job, and it is kept here." : ""}</p>
      ) : (
        <details className="fold-plain made">
          <summary>
            Show your {kept.documents.length} {kept.documents.length === 1 ? "document" : "documents"}
          </summary>
          <div className="toolbar">
            <input type="search" placeholder="Search by job or company" aria-label="Search your documents"
                   value={query} onChange={(event) => setQuery(event.target.value)} />
            <select aria-label="Made" value={older ?? ""}
                    onChange={(event) => setOlder(event.target.value ? Number(event.target.value) : null)}>
              {MADE.map(([label, days]) => <option key={label} value={days ?? ""}>{label}</option>)}
            </select>
          </div>
          {shown.length === 0 ? <p className="muted small">None of yours match.</p> : (
            <ul className="made-list">
              {shown.map((each) => (
                <li key={each.id}>
                  <span>
                    <strong>{each.kind === "cv" ? "CV" : "Cover letter"}</strong>{" "}
                    for {each.job_title ?? "a job no longer listed"}
                    {each.company ? ` at ${each.company}` : ""}
                    <span className="small muted">
                      {" "}· Made {new Date(each.created_at).toLocaleDateString(undefined,
                        { day: "numeric", month: "short", year: "numeric" })} · {Math.round(each.size / 1024)} KB
                    </span>
                  </span>
                  <span className="made-actions">
                    <a className="button small" href={each.download_url} download>Download</a>
                    <button type="button" className="secondary small" disabled={remove.busy}
                            onClick={() => void remove.run(each.id)}>
                      Delete
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {shown.length ? (
            <button type="button" className="secondary small" onClick={() => setSure(true)}>
              Delete {many}
            </button>
          ) : null}
        </details>
      )}
      {sure ? (
        <Prompt title={`Delete ${many}?`} onClose={() => setSure(false)}>
          <p className="small muted">Gone for good. You can make any of them again from its job.</p>
          <Error>{removeShown.error}</Error>
          <div className="row">
            <button type="button" className="danger" disabled={removeShown.busy}
                    onClick={() => void removeShown.run(shown.map((each) => each.id))}>
              {removeShown.busy ? "Deleting…" : "Delete"}
            </button>
            <button type="button" className="secondary" onClick={() => setSure(false)}>Keep</button>
          </div>
        </Prompt>
      ) : null}
      <Error>{remove.error}</Error>
    </>
  );
}

/** What a file is, as its row and the question after a file is picked say it. */
const KINDS = { cv: "CV", cover_letter: "Cover letter" } as const;
type Kind = keyof typeof KINDS;

/** Their CVs and cover letters in one list, with one big button to add a file (2026-12-04: it was a section and a
 * button for each). Without a CV, the file is their CV; with one, it is asked what the file is once it is picked.
 * `only`: one kind alone, as setting up asks for the CV and a Make button for the file it needs. */
export function Files({ list, onChanged, only }: {
  list: DocumentList | null;
  onChanged: () => void;
  only?: Kind;
}) {
  // Kept on screen, not flashed: it says what was left out while they can still act on it.
  const [note, setNote] = useState<string | null>(null);
  // A file picked, waiting to be said what it is; one asked to be removed, waiting for the answer.
  const [picked, setPicked] = useState<File | null>(null);
  const [removing, setRemoving] = useState<DocumentList["documents"][number] | null>(null);
  const now = useNow();
  const upload = useAction(async (file: File, kind: Kind) => {
    setPicked(null);
    const form = new FormData();
    form.set("kind", kind);
    form.set("file", file);
    setNote((await api.upload<Schema<"StoredDocument">>("/documents", form)).note);
    onChanged();
  });
  const remove = useAction(async (id: number) => {
    setRemoving(null);
    await api.del(`/documents/${id}`);
    onChanged();
  });
  const use = useAction(async (id: number, inUse: boolean) => {
    await api.patch(`/documents/${id}`, { in_use: inUse });
    onChanged();
  });

  // The "About you" text is a document too, edited in its own box.
  const shown = (list?.documents ?? []).filter((document) =>
    only ? document.kind === only : document.kind !== "history");
  const hasCv = shown.some((document) => document.kind === "cv");
  // Without a CV it is their CV; before their files are read, or with one, they are asked what it is.
  const take = (file: File) => {
    if (only || (list && !hasCv)) void upload.run(file, only ?? "cv");
    else setPicked(file);
  };

  // What is up, as solid cards that say so, apart from the dashed place to add more: someone looking
  // fast must not take one for the other (owner, 2026-11-02).
  return (
    <>
      {shown.length ? (
        <p className="small muted">We use every file that is switched on. Switch one off to keep it without using it.</p>
      ) : null}
      {shown.length ? (
        <ul className="files" aria-label="Uploaded">
          {shown.map((document) => (
            <li key={document.id} className={document.in_use ? "file" : "file off"}>
              <svg className="file-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 13h6M9 17h6" />
              </svg>
              <span className="file-text">
                <span className="file-name">{document.filename}</span>
                <span className="small muted">
                  {[KINDS[document.kind as Kind] ?? "Other file",
                    document.uploaded_at ? `Uploaded ${ago(document.uploaded_at, now)}` : null,
                    `${document.chars.toLocaleString()} characters read`].filter(Boolean).join(" · ")}
                </span>
              </span>
              <label className="file-use">
                <input type="checkbox" role="switch" aria-label={`Use ${document.filename}`}
                       checked={document.in_use} disabled={use.busy}
                       onChange={(event) => void use.run(document.id, event.target.checked)} />
                <span className="file-status">{document.in_use ? "In use" : "Not used"}</span>
              </label>
              {/* Pictures, not words (owner, 2026-11-10), each named for whoever cannot see it. The
                  download is in the format they uploaded it: the file, or one from before files were
                  kept written again from its text. */}
              <span className="file-acts">
                <a className="icon-btn file-act" href={`/documents/${document.id}/file`} download
                   aria-label={`Download ${document.filename}`} title="Download">
                  <DownloadIcon />
                </a>
                <button type="button" className="icon-btn file-act remove" disabled={remove.busy}
                        aria-label={`Remove ${document.filename}`} title="Remove"
                        onClick={() => setRemoving(document)}>
                  <BinIcon />
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {/* What a file is, asked where it was picked rather than over the page (2026-12-04). */}
      {picked ? (
        <div className="file-ask" role="group" aria-label="What is this file?">
          <p><strong>{picked.name}</strong>: is it your CV or a cover letter?</p>
          <div className="row">
            {(Object.keys(KINDS) as Kind[]).map((kind, index) => (
              <button key={kind} type="button" className={index ? "secondary" : undefined}
                      onClick={() => void upload.run(picked, kind)}>
                {kind === "cv" ? "My CV" : "A cover letter"}
              </button>
            ))}
            <button type="button" className="secondary" onClick={() => setPicked(null)}>Cancel</button>
          </div>
        </div>
      ) : (
        <UploadButton
          label={only === "cover_letter" ? "Upload a cover letter" : !hasCv ? "Upload your CV" : "Upload a file"}
          busy={upload.busy}
          accept={list?.supported ?? []}
          // Only the first file is the thing to do; after it, uploading more is an option.
          quiet={shown.length > 0}
          onFile={take}
        />
      )}
      {note ? <p className="upload-note">{note}</p> : null}
      <Error>{upload.error ?? remove.error ?? use.error}</Error>
      {removing ? (
        <Prompt title={`Remove ${removing.filename}?`} onClose={() => setRemoving(null)}>
          <p className="small muted">It is deleted from your documents. Upload it again to use it again.</p>
          <div className="row">
            <button type="button" className="danger" autoFocus onClick={() => void remove.run(removing.id)}>
              Remove it
            </button>
            <button type="button" className="secondary" onClick={() => setRemoving(null)}>Keep it</button>
          </div>
        </Prompt>
      ) : null}
    </>
  );
}

const ABOUT_HINT = "What your CV leaves out, so your personal context such as projects, your extensive experience, competitions, day-to-day activities, achievements, research and so on.";

/** How long About you waits after the last key before it keeps itself: the server takes it 60 times an hour
 * (`put_history`), and each one reads their words again. Leaving the box keeps it at once. */
const ABOUT_WAIT_MS = 4000;

/** The text about themselves they can always edit: what a CV leaves out. Kept by itself as it is typed
 * (2026-12-04). Its words are counted as they are typed, against what is enough and the most it takes (owner,
 * 2026-11-22). The bell's note and the menu's dot ask for it: it is no longer a screen of setting up. */
export function AboutYou({ onSaved, focus = false }: {
  onSaved: () => void;
  /** The box, ready to type in, as soon as it is drawn. */
  focus?: boolean;
}) {
  const { data, reload } = useKept<Schema<"HistoryText">>(HISTORY);
  // What they typed: a fresh read never writes over it.
  const [typed, setText] = useState<string | null>(null);
  const text = typed ?? data?.text ?? null;
  const box = useRef<HTMLTextAreaElement>(null);
  const drawn = text !== null;
  useEffect(() => {
    // A frame on: a new page is put back at its top as it opens, which would take the box off screen again.
    if (focus && drawn) requestAnimationFrame(() => box.current?.focus());
  }, [focus, drawn]);
  const words = countWords(text ?? "");
  const saving = useAutosave(typed, typed !== null && typed.trim() !== "" && !!data && words <= data.most,
                             async (next) => {
                               await api.put(HISTORY, { text: next });
                               void reload();
                               onSaved();
                             }, ABOUT_WAIT_MS);

  if (text === null || !data) return null;
  return (
    <div className="about-you">
      <Field label="About you" hint={ABOUT_HINT}>
        <textarea ref={box} value={text} onChange={(event) => setText(event.target.value)}
                  onBlur={() => void saving.now()} />
      </Field>
      <WordMeter words={words} enough={data.enough} most={data.most} />
      <Autosaved state={saving.state} error={saving.error} />
    </div>
  );
}

/** How much the box holds as it is typed: a bar that fills up to what is enough and turns green past it, and
 * the words that say where it stands. */
function WordMeter({ words, enough, most }: { words: number; enough: number; most: number }) {
  const state = words > most ? "over" : words > enough ? "enough" : "short";
  const count = `${words.toLocaleString()} ${words === 1 ? "word" : "words"}`;
  return (
    <p className={`word-meter ${state}`}>
      <span className="word-bar" aria-hidden="true">
        <span style={{ width: `${Math.min(words / enough, 1) * 100}%` }} />
      </span>
      <span>
        {state === "over" ? `${count}. The most is ${most.toLocaleString()}, so make it a little shorter to save it.`
          : state === "enough" ? `${count}. That is enough to work with. You can write up to ${most.toLocaleString()}.`
            : words ? `${count}. Write more than ${enough}.` : `Write more than ${enough} words.`}
      </span>
    </p>
  );
}

/** Your name and links, as they go on top of every CV we make: kept by themselves as they change. */
function Identity() {
  const { data } = useKept<Schema<"NameAndLinks">>(IDENTITY);
  // What they typed: a fresh read never writes over it.
  const [typed, setTyped] = useState<{ name: string; links: string[] } | null>(null);
  const name = typed?.name ?? data?.full_name ?? "";
  const links = typed?.links ?? data?.links.map((link) => link.url) ?? [];
  const saving = useAutosave(typed, typed !== null && typed.name.trim().length >= 2, async (next) => {
    await api.put(IDENTITY, { full_name: next!.name, links: next!.links.map((url) => ({ url })) });
  });

  if (!data) return null;
  return (
    <>
      <Field label="Your name" hint="On top of every CV we make.">
        <input value={name} autoComplete="name" onChange={(event) => setTyped({ name: event.target.value, links })}
               onBlur={() => void saving.now()} />
      </Field>
      <Words tone="plain" label="Your links" chipClass="link-chip"
             hint="LinkedIn, a portfolio or your own site. Optional."
             placeholder="linkedin.com/in/you" values={links} onChange={(next) => setTyped({ name, links: next })}
             display={(url) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")} />
      {typed && typed.name.trim().length < 2 ? <p className="small unsaved">Not saved yet: type your name.</p>
        : <Autosaved state={saving.state} error={saving.error} />}
    </>
  );
}
