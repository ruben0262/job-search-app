/** My documents: what was made for you first, then what it is made from (your files, your name and links, About
 * you), then how it looks (2026-12-04: the order of what is opened most; the owner's order of 2026-11-08 put who you
 * are first). Every box keeps itself as it is typed in: no Save buttons.
 *
 * `Files` is also onboarding's first screen, and the sheet a Make button opens without the file it needs.
 */
import { useEffect, useRef, useState } from "react";

import { AboutNudge, type AboutLength, countWords } from "../about";
import { api, type Schema } from "../api";
import { count, locale, said, t } from "../i18n";
import { useKept } from "../kept";
import { MemberLock } from "../membership";
import { openDocument } from "../opened";
import { withPhotoOnClick } from "../photo";
import { TemplatePicks } from "../templates";
import { ago, useNow } from "../time";
import { toast } from "../toast";
import { Autosaved, BinIcon, Card, DownloadIcon, EditIcon, Error, Field, Prompt, UploadButton, Words, useAction,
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
  /** What their plan gives (`libs.membership.PLANS`): Starter's makes cover letters and a membership's CVs too;
   * without either, where they are. */
  areas: string[];
  /** How much their About you says (`/dashboard`): too little, and the note over its box asks for more. */
  about: AboutLength;
  /** Sent here to write About you (`?about`, from the bell's note): its box, ready to type in. */
  focus: boolean;
  /** About you saved: the dashboard read again, so the menu's dot and the bell's note go once it says enough. */
  onChanged: () => void;
  /** On Starter, whose way up is moving up. */
  starter: boolean;
}) {
  const makes = areas.includes("cvs") || areas.includes("covers");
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
      toast({ text: t.documents.foundWords(found), links: [{ href: "/words", label: t.documents.seeInSearch }] });
    }
    setBefore(after);
  };

  return (
    <>
      <h1>{t.documents.title}</h1>
      <p className="lede">{t.documents.lede}</p>

      <Card title={t.documents.madeForYou}>
        <Made makes={makes} starter={starter} />
      </Card>
      {/* What every document is made from: their CV, then their name, links and About you, each a card titled as one
          (owner, 2026-12-10: under one card they read as one size). A note over About you says what it is used for,
          and asks for more while it says too little (owner, 2026-11-22 and 2026-12-10). */}
      <Card title={t.documents.yourDetails}>
        <p className="small muted">{t.documents.detailsLede}</p>
        <Files list={list} onChanged={saved} />
      </Card>
      <div className="parts">
        <Identity onSaved={onChanged} />
        <AboutNudge about={about} areas={areas} />
        <AboutYou focus={focus} onSaved={() => {
          void saved();
          onChanged();
        }} />
      </div>
      <Card title={t.documents.looks}>
        <TemplatePicks />
      </Card>
    </>
  );
}

/** "Made": how old a kept document may be and still be shown, in days. */
const MADE = t.documents.ages;
/** How many are in sight before "Show all": the newest, which are the ones looked for. */
const FIRST = 5;

/** The documents made for jobs and kept, in sight (owner, 2026-12-09: "it needs to be more visible so they can
 * find the actual cv via search ... its enough to have the name of the job and if its a cv, and download or edit
 * symbols"; they were folded away, owner 2026-11-02): each by what it is and its job, opened by a tap to be read
 * (`docview.tsx`), with a pencil to change it, its download and a bin. The newest few, and with more than that a
 * search and an age that pick some out, which is also how the old ones are deleted together to make room. Any made
 * before stay theirs; new ones are a membership's. */
function Made({ makes, starter }: { makes: boolean; starter: boolean }) {
  const { data: kept, set } = useKept<Schema<"SavedDocuments">>(SAVED);
  const [query, setQuery] = useState("");
  const [older, setOlder] = useState<number | null>(null);
  const [every, setEvery] = useState(false);
  // The ones a bin was pressed for, one or all that are shown, until it is answered: a delete is not taken back,
  // and one of these may hold changes typed into it.
  const [sure, setSure] = useState<number[] | null>(null);
  const remove = useAction(async (ids: number[]) => {
    const params = new URLSearchParams(ids.map((id) => ["ids", `${id}`]));
    const left = await api.del<Schema<"SavedDocuments">>(`/saved?${params}`);
    set(() => left);
    setSure(null);
  });

  if (!kept) return <p className="muted small">{t.common.loading}</p>;
  const megabytes = (bytes: number) =>
    `${(bytes / 1024 / 1024).toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB`;
  const share = kept.allowance_bytes ? Math.min(kept.used_bytes / kept.allowance_bytes, 1) : 0;
  const full = kept.allowance_bytes !== null && share >= 0.95;
  const words = query.trim().toLowerCase();
  const before = older === null ? null : Date.now() - older * 86_400_000;
  const found = kept.documents.filter((each) =>
    (!words || `${each.job_title ?? ""} ${each.company ?? ""}`.toLowerCase().includes(words))
    && (before === null || new Date(each.created_at).getTime() < before));
  // Picked out or asked for, all of them; else the newest.
  const narrowed = words !== "" || before !== null;
  const whole = every || narrowed;
  const shown = whole ? found : found.slice(0, FIRST);
  return (
    <>
      <p className="small muted">{t.documents.keptHere}</p>
      {kept.allowance_bytes !== null ? (
        <div className="storage" role="meter" aria-label={t.documents.storageUsed} aria-valuemin={0}
             aria-valuemax={kept.allowance_bytes} aria-valuenow={kept.used_bytes}>
          <div className="storage-bar"><span style={{ width: `${share * 100}%` }} className={full ? "full" : ""} /></div>
          <span className="small">{t.documents.used(megabytes(kept.used_bytes), megabytes(kept.allowance_bytes), full)}</span>
        </div>
      ) : null}
      {!makes ? (
        // What it is stays said; the way to it is one button (CLAUDE.md §0).
        <MemberLock starter={starter}>{t.documents.needMembership}</MemberLock>
      ) : null}
      {kept.documents.length === 0 ? (
        <p className="muted">{t.documents.noneYet(makes)}</p>
      ) : (
        <div className="made">
          {/* Once there are more than are shown, and for as long as it is narrowing: deleted down to a few, the
              list went on being narrowed by a search that was no longer there to clear. */}
          {kept.documents.length > FIRST || narrowed ? (
            <div className="toolbar">
              <input type="search" placeholder={t.documents.searchMade} aria-label={t.documents.searchLabel}
                     value={query} onChange={(event) => setQuery(event.target.value)} />
              <select aria-label={t.documents.made} value={older ?? ""}
                      onChange={(event) => setOlder(event.target.value ? Number(event.target.value) : null)}>
                {MADE.map(([label, days]) => <option key={label} value={days ?? ""}>{label}</option>)}
              </select>
            </div>
          ) : null}
          {shown.length === 0 ? <p className="muted small">{t.documents.noneMatch}</p> : (
            <ul className="made-list">
              {shown.map((each) => {
                const job = each.job_title ?? t.documents.goneJob;
                const name = `${t.card.label[each.kind]}: ${job}`;
                const open = (edit: boolean) =>
                  openDocument({ id: each.id, kind: each.kind, title: each.job_title ?? null, edit });
                return (
                  <li key={each.id}>
                    <button type="button" className="made-open" onClick={() => open(false)}>
                      <strong>{t.card.label[each.kind]}</strong>
                      <span>{job}</span>
                      {each.company ? <span className="small muted">{each.company}</span> : null}
                    </button>
                    <span className="file-acts">
                      <button type="button" className="icon-btn file-act" aria-label={t.documents.editDoc(name)}
                              title={t.docview.edit} onClick={() => open(true)}>
                        <EditIcon />
                      </button>
                      <a className="icon-btn file-act" href={each.download_url} download onClick={withPhotoOnClick}
                         aria-label={t.documents.downloadFile(name)} title={t.documents.download}>
                        <DownloadIcon />
                      </a>
                      <button type="button" className="icon-btn file-act remove"
                              aria-label={t.documents.deleteDoc(name)} title={t.documents.delete}
                              onClick={() => setSure([each.id])}>
                        <BinIcon />
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
          {found.length > shown.length ? (
            <button type="button" className="secondary small" onClick={() => setEvery(true)}>
              {t.documents.showAll(found.length)}
            </button>
          ) : null}
          {whole && shown.length ? (
            <button type="button" className="secondary small" onClick={() => setSure(shown.map((each) => each.id))}>
              {t.documents.deleteShown(shown.length, shown.length === kept.documents.length)}
            </button>
          ) : null}
        </div>
      )}
      {sure ? (
        <Prompt title={t.documents.deleteShownTitle(sure.length, sure.length === kept.documents.length)}
                onClose={() => setSure(null)}>
          <p className="small muted">{t.documents.goneForGood}</p>
          <Error>{remove.error}</Error>
          <div className="row">
            <button type="button" className="danger" disabled={remove.busy} onClick={() => void remove.run(sure)}>
              {remove.busy ? t.documents.deleting : t.documents.delete}
            </button>
            <button type="button" className="secondary" onClick={() => setSure(null)}>{t.documents.keep}</button>
          </div>
        </Prompt>
      ) : null}
    </>
  );
}

/** What a file is, as its row and the question after a file is picked say it. */
const KINDS = ["cv", "cover_letter"] as const;
type Kind = (typeof KINDS)[number];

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
    const stored = await api.upload<Schema<"StoredDocument">>("/documents", form);
    setNote(stored.note ? said(stored.note) : null);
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
        <p className="small muted">{t.documents.everyFile}</p>
      ) : null}
      {shown.length ? (
        <ul className="files" aria-label={t.documents.uploaded}>
          {shown.map((document) => (
            <li key={document.id} className={document.in_use ? "file" : "file off"}>
              <svg className="file-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 13h6M9 17h6" />
              </svg>
              <span className="file-text">
                <span className="file-name">{document.filename}</span>
                <span className="small muted">
                  {[t.documents.kinds[document.kind] ?? t.documents.otherFile,
                    document.uploaded_at ? t.documents.uploadedAgo(ago(document.uploaded_at, now)) : null,
                    t.documents.charsRead(count(document.chars))].filter(Boolean).join(" · ")}
                </span>
              </span>
              <label className="file-use">
                <input type="checkbox" role="switch" aria-label={t.documents.useFile(document.filename)}
                       checked={document.in_use} disabled={use.busy}
                       onChange={(event) => void use.run(document.id, event.target.checked)} />
                <span className="file-status">{document.in_use ? t.documents.inUse : t.documents.notUsed}</span>
              </label>
              {/* Pictures, not words (owner, 2026-11-10), each named for whoever cannot see it. The
                  download is in the format they uploaded it: the file, or one from before files were
                  kept written again from its text. */}
              <span className="file-acts">
                <a className="icon-btn file-act" href={`/documents/${document.id}/file`} download
                   aria-label={t.documents.downloadFile(document.filename)} title={t.documents.download}>
                  <DownloadIcon />
                </a>
                <button type="button" className="icon-btn file-act remove" disabled={remove.busy}
                        aria-label={t.documents.removeFile(document.filename)} title={t.common.remove}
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
        <div className="file-ask" role="group" aria-label={t.documents.whatFile}>
          <p>{t.documents.isIt(picked.name)}</p>
          <div className="row">
            {KINDS.map((kind, index) => (
              <button key={kind} type="button" className={index ? "secondary" : undefined}
                      onClick={() => void upload.run(picked, kind)}>
                {kind === "cv" ? t.documents.myCv : t.documents.aCover}
              </button>
            ))}
            <button type="button" className="secondary" onClick={() => setPicked(null)}>{t.common.cancel}</button>
          </div>
        </div>
      ) : (
        <UploadButton
          label={only === "cover_letter" ? t.documents.uploadCover : !hasCv ? t.documents.uploadCv : t.documents.uploadFile}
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
        <Prompt title={t.documents.removeTitle(removing.filename)} onClose={() => setRemoving(null)}>
          <p className="small muted">{t.documents.removeBody}</p>
          <div className="row">
            <button type="button" className="danger" autoFocus onClick={() => void remove.run(removing.id)}>
              {t.documents.removeIt}
            </button>
            <button type="button" className="secondary" onClick={() => setRemoving(null)}>{t.applied.keep}</button>
          </div>
        </Prompt>
      ) : null}
    </>
  );
}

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
      <Field label={t.documents.aboutYou}>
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
  const said = t.documents.words(words);
  return (
    <p className={`word-meter ${state}`}>
      <span className="word-bar" aria-hidden="true">
        <span style={{ width: `${Math.min(words / enough, 1) * 100}%` }} />
      </span>
      <span>
        {state === "over" ? t.documents.over(said, count(most))
          : state === "enough" ? t.documents.enough(said, count(most))
            : words ? t.documents.short(said, enough) : t.documents.empty(enough)}
      </span>
    </p>
  );
}

/** Your name and links, as they go on top of every CV we make: kept by themselves as they change. `onSaved`: the
 * name is the menu's too, on the account at its foot (`/dashboard`). */
function Identity({ onSaved }: { onSaved: () => void }) {
  const { data } = useKept<Schema<"NameAndLinks">>(IDENTITY);
  // What they typed: a fresh read never writes over it.
  const [typed, setTyped] = useState<{ name: string; links: string[] } | null>(null);
  const name = typed?.name ?? data?.full_name ?? "";
  const links = typed?.links ?? data?.links.map((link) => link.url) ?? [];
  const saving = useAutosave(typed, typed !== null && typed.name.trim().length >= 2, async (next) => {
    await api.put(IDENTITY, { full_name: next!.name, links: next!.links.map((url) => ({ url })) });
    onSaved();
  });

  if (!data) return null;
  return (
    <>
      <Field label={t.documents.yourName} hint={t.documents.nameHint}>
        <input value={name} autoComplete="name" onChange={(event) => setTyped({ name: event.target.value, links })}
               onBlur={() => void saving.now()} />
      </Field>
      <Words tone="plain" label={t.documents.yourLinks} chipClass="link-chip" hint={t.documents.linksHint}
             placeholder={t.documents.linksPlaceholder} values={links} onChange={(next) => setTyped({ name, links: next })}
             display={(url) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")} />
      {typed && typed.name.trim().length < 2 ? <p className="small unsaved">{t.documents.notSavedName}</p>
        : <Autosaved state={saving.state} error={saving.error} />}
    </>
  );
}
