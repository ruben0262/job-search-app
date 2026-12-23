/** About you, asked for until it says enough (owner, 2026-11-22: "motivating and guiding users to fill this
 * section out"): a red dot on My documents in the menu, a note pinned at the top of the bell, and one over the
 * box itself, all from the one count the server keeps (`libs.documents.about`), until it has more than `enough`
 * words. Each says why in a line: everything the site does for them is read from it, with their CV. The note
 * over the box stays after that (owner, 2026-12-10): what the text is used for, and how to get more into it. */
import { useState } from "react";

import type { Schema } from "./api";
import { t } from "./i18n";

export type AboutLength = Schema<"AboutLength">;

/** Too little: empty, or `enough` words or fewer. */
export function needsMore(about: AboutLength | undefined): about is AboutLength {
  return Boolean(about && about.words <= about.enough);
}

/** Words as the server counts them, while they are typed: what spaces and new lines separate. */
export function countWords(text: string): number {
  return text.split(/\s+/).filter(Boolean).length;
}

/** What About you is for on their plan, after "We use it to": "score every job for you, find more jobs that fit
 * you and write your CVs and cover letters". Only what their plan gives is named: Starter's cover letters alone. */
function usesOf(areas: string[]): string {
  const { scores, find, write, letters } = t.about.uses;
  const writes = areas.includes("cvs") ? write : areas.includes("covers") ? letters : null;
  const uses = [areas.includes("match_scores") ? scores : null, find, writes].filter((use) => use !== null);
  const last = uses.pop() ?? "";
  return uses.length ? `${uses.join(", ")}${t.common.and}${last}` : last;
}

/** What it asks, and why. */
export function nudge(about: AboutLength, areas: string[]): { title: string; body: string } {
  const why = t.about.why(usesOf(areas), about.enough);
  return about.words ? { title: t.about.addMore, body: t.about.written(about.words, why) }
    : { title: t.about.tellUs, body: why };
}

/** The note over the box on My documents: what About you is used for, so the more it says the better (owner,
 * 2026-12-10), what helps most, and a question to copy into an AI they already use, which writes it with them
 * (owner, 2026-12-21). While it says too little the note asks for more, behind the menu's red dot. */
export function AboutNudge({ about, areas }: { about: AboutLength; areas: string[] }) {
  const asking = needsMore(about) ? nudge(about, areas) : null;
  const [copied, setCopied] = useState(false);
  return (
    <div className={`about-nudge${asking ? " asking" : ""}`}>
      {asking ? <strong>{asking.title}</strong> : null}
      <span>{asking ? asking.body : t.about.context(usesOf(areas))}</span>
      <div className="about-help">
        <strong>{t.about.helps}</strong>
        <ul>{t.about.kinds.map((kind) => <li key={kind}>{kind}</li>)}</ul>
        <p><strong>{t.about.quick}:</strong> {t.about.quickHow}</p>
        <div className="about-copy">
          <button type="button" className="secondary small" onClick={() => {
            void navigator.clipboard?.writeText(t.about.ask).then(() => setCopied(true));
          }}>
            {copied ? t.about.copied : t.about.copy}
          </button>
          <p className="muted">{t.about.check}</p>
        </div>
      </div>
    </div>
  );
}
