/** Add a job, opened from the head of the Jobs page (2026-12-04; it was the third of three tabs there): a job found
 * anywhere, brought here by its link. If it is here
 * already, it says so; if not, it is read from its page and kept, for you and for everyone whose words
 * it has. What the page will not say, you write in, and a job written in is yours alone. Each one you
 * add stays listed here, a tap from a CV, until you skip it or apply (owner, 2026-11-03). */
import { useState } from "react";
import type { ChangeEvent, FormEvent } from "react";

import { api, type Schema } from "../api";
import { MemberLock } from "../membership";
import { Banner, Error, Field, useAction } from "../ui";
import { go } from "../route";
import { useJobList } from "./JobsPage";

/** The jobs they added, as `kept.ts` keeps them. */
export const ADDED = "/jobs/added";

type Answer = Schema<"LinkAnswer">;
type Draft = Schema<"Draft">;

export function AddJobPage({ onChanged, can, starter }: {
  /** "Mark as applied" changed the count the dashboard keeps. */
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
  return (
    <>
      <button type="button" className="back" onClick={() => go("/jobs")}>← Your jobs</button>
      <h1>Found a job somewhere else?</h1>
      <p className="lede">Paste its link here. We show it if we have it, or read it from its page and add it.</p>

      {can ? (
        <form className="toolbar" onSubmit={(event) => void find.run(event)}>
          <input type="url" required placeholder="https://…" aria-label="The job's link"
                 value={link} onChange={(event) => setLink(event.target.value)} />
          <button type="submit" disabled={find.busy}>{find.busy ? "Reading the job…" : "Find this job"}</button>
        </form>
      ) : (
        // What it is stays said; the way to it is one button (CLAUDE.md §0).
        <MemberLock starter={starter}>Adding a job by its link comes with a membership.</MemberLock>
      )}
      <Error>{find.error}</Error>

      {answer ? <Said answer={answer} /> : null}
      {shown ? <div className="jobs">{card(shown)}</div> : null}
      {answer?.outcome === "draft" && answer.draft ? (
        <WriteItIn key={answer.draft.url} draft={answer.draft} onSaved={show} />
      ) : null}

      {others.length ? (
        <>
          <h2 style={{ marginTop: "2rem" }}>Jobs you added</h2>
          <div className="jobs">{others.map(card)}</div>
          {more}
        </>
      ) : null}
      {failed ? <p className="error">The jobs you added did not load. Refresh the page to try again.</p> : null}
    </>
  );
}

/** What the link turned out to be, in a line. */
function Said({ answer }: { answer: Answer }) {
  const draft = answer.draft;
  const page = draft ? (
    <a className="button secondary small" href={draft.url} target="_blank" rel="noreferrer">Open its page</a>
  ) : null;
  if (answer.outcome === "known") return <Banner level="info">We already have this job. Here it is.</Banner>;
  if (answer.outcome === "added") {
    return (
      <Banner level="info">
        {answer.job?.source === "typed" ? "Saved for you. Only you can see it, and it is ready for your CV."
          : "Added. Here it is, ready for your CV."}
      </Banner>
    );
  }
  if (answer.outcome === "closed") {
    return <Banner level="warning">This job is not taking applications any more. {page}</Banner>;
  }
  const nothing = !draft?.title && !draft?.company && !draft?.description;
  return (
    <Banner level="warning">
      {nothing ? "We could not read that page. Copy the job from it into the boxes below." :
        "We could only read part of it. Check it, fill in what is missing, and save it."} {page}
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
  return (
    <form className="card" onSubmit={(event) => void save.run(event)}>
      <Field label="Job title">
        <input required value={job.title} onChange={edit("title")} />
      </Field>
      <Field label="Company">
        <input required value={job.company} onChange={edit("company")} />
      </Field>
      <Field label="Where" hint="A city or a country, or Remote.">
        <input value={job.location} onChange={edit("location")} />
      </Field>
      <Field label="What the job is" hint="Paste the whole description from the job's page.">
        <textarea required value={job.description} onChange={edit("description")} />
      </Field>
      <button type="submit" disabled={save.busy}>{save.busy ? "Saving…" : "Save this job"}</button>
      <Error>{save.error}</Error>
    </form>
  );
}
