/** A CV or cover letter for one job: ask for it, show it being made, hand it over to be seen.
 *
 * The only place that knows the calls: `POST /documents/build` starts one, `GET /documents/build/{id}`
 * says where it is, and `GET /documents/builds` lists the ones still being made. A ready one is opened over the
 * page (`opened.tsx`), where it is read, changed and downloaded. Every button asks here.
 * The buttons show for everyone (owner, 2026-11-10). Pressed without what a document needs (`libs.documents.needs`),
 * a sheet asks for it there and then, their AI account first and then the CV or cover letter it is written from,
 * and the document is begun once it is in (2026-12-04: a toast sent them to Settings for the account and setting
 * up asked for a letter). On a plan without them, the button is locked and opens the pop-up of every locked
 * thing (owner, 2026-12-22), as a refusal does where the page did not know (owner, 2026-11-12: the documents come
 * with a membership). The server puts each refusal in the bell too.
 *
 * One record of the builds for the whole site, not one per button (owner, 2026-11-19: "it doesn't just
 * disappear, otherwise they'll keep clicking it"): a card that leaves the page as its job moves to Applied,
 * Applied itself, and a page loaded again all find a build where it was, and `Making` says it on every page
 * until it is ready. Ready, a notice says so with what the AI account has left.
 */
import { useState, useSyncExternalStore } from "react";

import { AiAccounts, InUse } from "./aiaccounts";
import { ApiError, api, type Schema } from "./api";
import { said, t } from "./i18n";
import { openLocked } from "./membership";
import { notificationsChanged } from "./notifications";
import { ahead, openDocument } from "./opened";
import { Files, useDocuments } from "./pages/DocumentsPage";
import { toast } from "./toast";
import { Sheet } from "./ui";

type Build = Schema<"BuildStatus">;
type Ask = Schema<"BuildRequest">;

/** How often a document being made is asked about. Under a second, so "ready" shows as it happens. */
const POLL_MS = 800;
/** And how often once it has been asked about for longer than any document takes to make (a CV is done in
 * under 20 s): one stuck in the queue was asked about every 800 ms for as long as a tab stayed open. */
const SLOW_AFTER_MS = 60_000;
const SLOW_POLL_MS = 10_000;

/** A refusal said in plain words, where the server's answer is not written for the person. */
const REFUSED: Record<number, string> = { 429: t.build.today, 503: t.build.paused };

/** Each build this visit knows, by job and kind, and whoever draws one. */
let builds = new Map<string, Build>();
const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
const keyOf = (jobId: number, kind: Ask["kind"]) => `${jobId}:${kind}`;
/** When the builds being made now were first asked about; 0 while none is. */
let since = 0;
const making = (build: Build | null | undefined) => build?.state === "queued" || build?.state === "building";

function changed(next: Map<string, Build>): void {
  builds = next;
  if (![...next.values()].some(making)) since = 0;
  listeners.forEach((listener) => listener());
}

/** A build as the server last said it; one that has just stopped being made is said aloud. */
function put(build: Build): void {
  const key = keyOf(build.job_id ?? 0, build.kind);
  const was = builds.get(key);
  changed(new Map(builds).set(key, build));
  if (making(build)) poll();
  else if (making(was) && was?.id === build.id) finished(build);
}

/** One timer asks about every build being made, until none is: while the tab is looked at, and again as it
 * is looked at again. A tab in the background asks nothing, and hears what happened when it comes back. */
let timer = 0;
function poll(): void {
  if (timer || document.visibilityState !== "visible" || ![...builds.values()].some(making)) return;
  since ||= Date.now();
  timer = window.setTimeout(() => {
    timer = 0;
    for (const build of builds.values()) {
      if (!making(build)) continue;
      api.get<Build>(`/documents/build/${build.id}`).then(put).catch((caught) => {
        // Gone is gone; a lost connection is asked again.
        if (caught instanceof ApiError && caught.status === 404) put({ ...build, state: "failed", detail: null });
        else poll();
      });
    }
  }, Date.now() - since < SLOW_AFTER_MS ? POLL_MS : SLOW_POLL_MS);
}
document.addEventListener("visibilitychange", poll);

function finished(build: Build): void {
  // Refused, or kept with no room for it: the server says so in the bell as well.
  if (build.state === "failed" || build.saved === false) notificationsChanged();
  if (build.state === "ready") {
    ahead(build.id);
    toast({ text: <>{t.build.ready(build.kind, build.title)}<InUse tokens={build.tokens} /></>,
            links: [{ label: t.build.view,
                      act: () => openDocument({ id: build.id, kind: build.kind, title: build.title ?? null }) }] });
  } else {
    toast({ text: `${t.build.failed(build.kind, build.title)} ${build.detail ? said(build.detail) : `${t.common.tryAgain}.`}` });
  }
}

/** The ones still being made, as the server has them: once somebody is signed in, so a page loaded again
 * carries on saying so. */
export function resumeBuilds(): void {
  api.get<Build[]>("/documents/builds").then((list) => list.forEach(put)).catch(() => undefined);
}

/** Signed out: the next account must not see this one's. */
export function forgetBuilds(): void {
  changed(new Map());
}

/** A document asked for. What it is missing is asked for in a sheet (`AskForMissing`), which asks for the
 * document again once it is in; any other refusal comes back, for the button to say. */
async function begin(ask: Ask): Promise<ApiError | null> {
  try {
    put(await api.post<Build>("/documents/build", ask));
    return null;
  } catch (caught) {
    const next = new Map(builds);
    next.delete(keyOf(ask.job_id ?? 0, ask.kind));
    changed(next);
    const refusal = caught instanceof ApiError ? caught : new ApiError(0, "");
    // The first thing missing, their AI account before the file.
    const need = refusal.status === 409 ? (refusal.data as { missing?: string[] } | undefined)?.missing?.[0] : null;
    // Their plan has no documents, as the page did not know yet: the pop-up every locked thing opens.
    if (refusal.status === 402) {
      notificationsChanged();
      openLocked(ask.kind === "cv" ? "cvs" : "covers");
    } else if (need) {
      notificationsChanged();
      wanted.set({ ask, need });
    } else {
      return refusal;
    }
    return null;
  }
}

export function useBuild(jobId: number, kind: Ask["kind"]) {
  const build = useSyncExternalStore(subscribe, () => builds.get(keyOf(jobId, kind)) ?? null);
  const [refused, setRefused] = useState<ApiError | null>(null);

  const start = async () => {
    setRefused(null);
    setRefused(await begin({ job_id: jobId, kind, mode: "ai" }));
  };

  // A 409 says what their account lacks, in words written for them; so does a failed build's detail.
  const error = refused !== null
    ? REFUSED[refused.status] ?? (refused.status === 409 ? refused.detail : t.build.didNotWork)
    : build?.state === "failed" ? (build.detail ? said(build.detail) : t.build.notThisTime)
      : build?.state === "expired" ? t.build.deleted : null;
  return { build, making: making(build), start, error };
}

/** A Make button pressed without something its document needs: the first of them (`needs.missing`: "account",
 * "cv" or "cover_letter"), one at a time for the whole site, asked for once (`AskForMissing`), whichever copy of
 * the button was pressed (a card and its open view both draw one). */
type Wanted = { ask: Ask; need: string };
const wanted = (() => {
  let now: Wanted | null = null;
  const drawn = new Set<() => void>();
  return {
    get: () => now,
    set: (next: Wanted | null) => {
      now = next;
      drawn.forEach((draw) => draw());
    },
    subscribe: (draw: () => void) => {
      drawn.add(draw);
      return () => void drawn.delete(draw);
    },
  };
})();

/** What a Make button needs, asked for where it was pressed: once it is in, the document is asked for again, and
 * begun, or the next thing it needs is asked for. */
export function AskForMissing() {
  const want = useSyncExternalStore(wanted.subscribe, wanted.get);
  if (!want) return null;
  const { ask, need } = want;
  const close = () => wanted.set(null);
  const done = () => {
    close();
    void begin(ask).then((refusal) => {
      if (refusal) toast({ text: t.build.notStarted(ask.kind) });
    });
  };
  if (need === "account") {
    return (
      <Sheet title={t.build.linkFirst} onClose={close}>
        <p className="small muted">{t.build.linkFirstBody(ask.kind)}</p>
        <AiAccounts onLinked={done} />
      </Sheet>
    );
  }
  return <FileSheet cv={need === "cv"} onClose={close} onDone={done} />;
}

/** The file a document is written from. Their files are read only now: the Jobs list is asked for first. */
function FileSheet({ cv, onClose, onDone }: { cv: boolean; onClose: () => void; onDone: () => void }) {
  const { list } = useDocuments();
  return (
    <Sheet title={t.build.uploadFirst(cv)} onClose={onClose}>
      <p className="small muted">{t.build.writtenFrom(cv)}</p>
      <Files list={list} only={cv ? "cv" : "cover_letter"} onChanged={onDone} />
    </Sheet>
  );
}

/** Every document being made, on every page, until it is ready. */
export function Making() {
  const all = useSyncExternalStore(subscribe, () => builds);
  const now = [...all.values()].filter(making);
  if (!now.length) return null;
  return (
    <div className="banner making-now" role="status">
      {now.map((build) => (
        <span key={build.id}>{t.build.making(build.kind, build.title)}</span>
      ))}
    </div>
  );
}
