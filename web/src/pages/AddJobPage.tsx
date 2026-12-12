/** Add a job, opened from the head of the Jobs page (2026-12-04; it was the third of three tabs there): a job found
 * anywhere, brought here by its link. If it is here
 * already, it says so; if not, it is read from its page and kept, for you and for everyone whose words
 * it has. What the page will not say, you write in, and a job written in is yours alone. Each one you
 * add stays listed here, a tap from a CV, until you skip it or apply (owner, 2026-11-03). */
import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";

import { api, type Schema } from "../api";
import { t } from "../i18n";
import { MemberLock } from "../membership";
import { Banner, Error, Field, useAction } from "../ui";
import { go } from "../route";
import { useJobList } from "./JobsPage";

/** The jobs they added, as `kept.ts` keeps them. */
export const ADDED = "/jobs/added";

type Answer = Schema<"LinkAnswer">;
type Draft = Schema<"Draft">;

export function AddJobPage({ onChanged, can, starter }: {
  /** "I applied" changed the count the dashboard keeps. */
  onChanged: () => void;
  /** Their plan has Add a job (`libs.membership.AREAS`): a membership's, since 2026-11-16 (owner). */
  can: boolean;
  /** On Starter, whose way up is moving up. */
  starter: boolean;
}) {
  const [link, setLink] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const { jobs: added, set: setAdded, failed, card, more } = useJobList(ADDED, onChanged);
  const show = (body: Answer) => {
    setAnswer(body);
    const job = body.job;
    if (!job) return;
    setLink("");
    // First among the ones they added, and counted if it was not there.
    setAdded((now) => {
      const others = (now?.jobs ?? []).filter((each) => each.id !== job.id);
      return { jobs: [job, ...others], total: (now?.total ?? 0) + others.length + 1 - (now?.jobs.length ?? 0) };
    });
  };
  const find = useAction(async (event: FormEvent) => {
    event.preventDefault();
    setAnswer(null);
    show(await api.post<Answer>("/jobs/link", { url: link }));
  });
  const shown = answer?.job ?? null;
  const others = (added ?? []).filter((job) => job.id !== shown?.id);
  const said = t.addJob;
  return (
    <>
      <button type="button" className="back" onClick={() => go("/jobs")}>{said.back}</button>
      <h1>{said.title}</h1>
      <p className="lede stays">{said.lede}</p>

      {can ? (
        <form className="toolbar" onSubmit={(event) => void find.run(event)}>
          <input type="url" required placeholder="https://…" aria-label={said.link}
                 value={link} onChange={(event) => setLink(event.target.value)} />
          <button type="submit" disabled={find.busy}>{find.busy ? said.reading : said.find}</button>
        </form>
      ) : (
        // What it is stays said; the way to it is one button (CLAUDE.md §0).
        <MemberLock starter={starter}>{said.forMembers}</MemberLock>
      )}
      <Error>{find.error}</Error>

      {answer ? <Said answer={answer} /> : null}
      {shown ? <div className="jobs">{card(shown)}</div> : null}
      {answer?.outcome === "draft" && answer.draft ? (
        <WriteItIn key={answer.draft.url} draft={answer.draft} onSaved={show} />
      ) : null}

      {others.length ? (
        <>
          <h2 style={{ marginTop: "2rem" }}>{said.added}</h2>
          <div className="jobs">{others.map(card)}</div>
          {more}
        </>
      ) : null}
      {failed ? <p className="error">{said.failed}</p> : null}
    </>
  );
}

/** What the link turned out to be, in a line. */
function Said({ answer }: { answer: Answer }) {
  const draft = answer.draft;
  const said = t.addJob;
  const page = draft ? (
    <a className="button secondary small" href={draft.url} target="_blank" rel="noreferrer">{said.openPage}</a>
  ) : null;
  if (answer.outcome === "known") return <Banner level="info">{said.known}</Banner>;
  if (answer.outcome === "added") {
    return (
      <Banner level="info">
        {answer.job?.source === "typed" ? said.typed : said.read}
      </Banner>
    );
  }
  if (answer.outcome === "closed") {
    return <Banner level="warning">{said.closed} {page}</Banner>;
  }
  const nothing = !draft?.title && !draft?.company && !draft?.description;
  return (
    <Banner level="warning">
      {nothing ? said.nothing : said.part} {page}
    </Banner>
  );
}

/** The job as the page gave it, for the person to finish and keep. */
function WriteItIn({ draft, onSaved }: { draft: Draft; onSaved: (answer: Answer) => void }) {
  const [job, setJob] = useState(draft);
  const save = useAction(async (event: FormEvent) => {
    event.preventDefault();
    onSaved(await api.post<Answer>("/jobs/link/save", job));
  });
  const edit = (name: keyof Draft) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setJob({ ...job, [name]: event.target.value });
  const said = t.addJob;
  return (
    <form className="card" onSubmit={(event) => void save.run(event)}>
      <Field label={said.jobTitle}>
        <input required value={job.title} onChange={edit("title")} />
      </Field>
      <Field label={said.company}>
        <input required value={job.company} onChange={edit("company")} />
      </Field>
      <Field label={said.where} hint={said.whereHint}>
        <input value={job.location} onChange={edit("location")} />
      </Field>
      <Field label={said.what} hint={said.whatHint}>
        <textarea required value={job.description} onChange={edit("description")} />
      </Field>
      <button type="submit" disabled={save.busy}>{save.busy ? t.common.saving : said.save}</button>
      <Error>{save.error}</Error>
    </form>
  );
}
