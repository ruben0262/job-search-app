/** The made CV or cover letter that is open, one at a time for the whole site: whoever offers one (the notice
 * that it is ready, a job's card, My documents) opens it here, and `OpenDocument`, once in the app, draws it over
 * whatever page that was (`docview.tsx`).
 *
 * What draws it comes in a file of its own, with the fonts documents are printed in: nobody downloads those to
 * read the Jobs page. `ahead` reads both as a document is ready, so the first tap on it draws it at once. */
import { Suspense, lazy, useSyncExternalStore } from "react";

import { readAhead } from "./kept";

export type Opened = {
  /** The document's id, which is its build's (`/documents/build/{id}/file` is its PDF). */
  id: number;
  kind: "cv" | "cover";
  /** The job it is for, by its title, where that is known. */
  title: string | null;
  /** Opened to be changed: straight into typing. */
  edit?: boolean;
};

/** Where a document's page is read from, as `kept.ts` keeps it. */
export const pageOf = (id: number) => `/saved/${id}/page`;

const view = () => import("./docview");
const DocumentView = lazy(() => view().then((file) => ({ default: file.DocumentView })));

let open: Opened | null = null;
const drawn = new Set<() => void>();
const subscribe = (draw: () => void) => {
  drawn.add(draw);
  return () => void drawn.delete(draw);
};

export function openDocument(document: Opened | null): void {
  open = document;
  drawn.forEach((draw) => draw());
}

/** A document about to be offered: its page and what draws it, read before it is asked for. */
export function ahead(id: number): void {
  void view().catch(() => undefined);
  readAhead([pageOf(id)]);
}

export function OpenDocument() {
  const now = useSyncExternalStore(subscribe, () => open);
  if (!now) return null;
  return (
    <Suspense fallback={null}>
      <DocumentView key={now.id} {...now} onClose={() => openDocument(null)} />
    </Suspense>
  );
}
