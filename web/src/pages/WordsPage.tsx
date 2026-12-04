/** My search: the words that find and hide your jobs, where you can work and in which languages. Kept by itself
 * a moment after each change (2026-12-04): no Save to find, and no "Save your changes?" on the way out.
 *
 * The same form is onboarding's second screen ("Is this right?"), with the name for your CVs on top and the
 * button that opens your jobs at its foot.
 */
import { useCallback, useEffect, useState } from "react";

import { api, type Config, type Schema } from "../api";
import { useKept } from "../kept";
import { Autosaved, Choose, Error, Field, Words, useAction, useAutosave } from "../ui";

type Review = Schema<"ReviewPage">;
type Section = Config["sections"][number];
type Place = NonNullable<Section["locations"]>[number];
type Language = NonNullable<Config["languages"]>[number];
type Way = NonNullable<Section["workplaces"]>[number];

/** What the words are for: My search's title, and what the words do, said so they are chosen with care (owner,
 * 2026-11-12). */
const WANTED = {
  title: "The jobs you want",
  lede: "Green words are what we search for: a job shows up only if it has one. Red words hide jobs. Choose them carefully.",
};

export function WordsPage() {
  return (
    <>
      <h1>{WANTED.title}</h1>
      <p className="lede">{WANTED.lede}</p>
      <WordsForm />
    </>
  );
}

/** What the form reads, as `kept.ts` keeps it. */
export const REVIEW = "/onboarding/review";

/** A word as the matcher compares it (`libs.corpus.words.norm`): lower case, spaces and hyphens alike. */
const norm = (word: string) => word.trim().toLowerCase().replace(/[\s-]+/g, " ");

/** How many jobs on their list have each green word, from the list itself (`/feed`'s `words`): a word that finds
 * little is seen to be one as it is chosen. Read again after each save. A word on no job is not in the answer, so
 * it shows no number rather than a 0 nobody counted. */
function useWordCounts() {
  const [counts, setCounts] = useState<Map<string, number>>(() => new Map());
  const read = useCallback(() => {
    api.get<Schema<"Feed">>("/feed?limit=1")
      .then((feed) => setCounts(new Map(feed.words.map((word) => [word.name, word.jobs]))))
      .catch(() => undefined);
  }, []);
  useEffect(read, [read]);
  return { counts, read };
}

export function WordsForm({ withName = false, onFinish }: {
  /** Setting up: the name every CV is headed with, which the server needs before it opens the site. */
  withName?: boolean;
  /** Setting up: the foot's button, which keeps everything and opens their jobs. */
  onFinish?: () => Promise<void>;
}) {
  // What was read last time at once (`kept.ts`), then what is read now, unless they have started changing it.
  const { data: review, reload } = useKept<Review>(REVIEW);
  const [config, setConfig] = useState<Config | null>(() => (review?.config as Config | undefined) ?? null);
  const [name, setName] = useState(() => review?.identity.full_name ?? "");
  const [edited, setEdited] = useState(false);
  const { counts, read } = useWordCounts();

  useEffect(() => {
    if (!review || edited) return;
    // Theirs, or filled in from their CV until they keep their own.
    setConfig(review.config as Config);
    setName(review.identity.full_name ?? "");
  }, [review]);

  const section = config?.sections[0];
  const choices = review?.choices;
  // What the server refuses to keep, said where Save was: the least a search takes; and setting up, a name for
  // the CV, which the search is kept without.
  const short = (choices?.min_words ?? 0) - (section?.keywords.length ?? 0);
  const lacking = !config || !section ? ["wait a moment"] : [
    short > 0 ? `add ${short} more green word${short === 1 ? "" : "s"}` : null,
    section.locations?.length ? null : "pick a country",
    section.workplaces?.length ? null : "pick how you work",
    config.languages?.length ? null : "pick a language",
  ].filter(Boolean);
  const missing = withName && !name.trim() ? [...lacking, "type your name"] : lacking;
  const ready = missing.length === 0;
  const saving = useAutosave(config, edited && lacking.length === 0, async (next) => {
    await api.put("/onboarding/config", next);
    read();
    void reload();
  });
  const finish = useAction(async () => {
    // A change still waiting is kept first, so none is sent after the account is set up, over a newer one.
    await saving.now();
    await api.put("/onboarding/identity", { full_name: name.trim(),
                                            links: review?.identity.links.map(({ url }) => ({ url })) ?? [] });
    await api.put("/onboarding/config", config);
    await onFinish?.();
  });

  if (!review || !config || !section || !choices) return <p className="muted">Reading what we found…</p>;

  const { suggestions } = review;
  const edit = (next: Config) => {
    setConfig(next);
    setEdited(true);
  };
  const patch = (changes: Partial<Section>) => edit({ ...config, sections: [{ ...section, ...changes }] });
  const ways = section.workplaces ?? [];

  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      if (ready && onFinish) void finish.run();
    }}>
      {withName ? (
        <Field label="Your name" hint="On top of every CV we make.">
          <input value={name} autoComplete="name" onChange={(event) => setName(event.target.value)} />
        </Field>
      ) : null}

      <Words tone="green" label="Jobs I want" warnLong
             hint={`Job titles or skills, at least ${choices.min_words}. The number is how many jobs on your list have it.`}
             placeholder="Add a job title or skill"
             values={section.keywords} suggested={suggestions.green}
             suggestedTitle="Suggested for you — tap one to add it"
             display={(word) => (counts.has(norm(word)) ? `${word} · ${counts.get(norm(word))}` : word)}
             onChange={(keywords) => patch({ keywords })} />
      <Hidden values={section.exclude_keywords ?? []} suggested={suggestions.red}
              onChange={(exclude_keywords) => patch({ exclude_keywords })} />

      <Choose label="Countries" hint={`Where you want to work, up to ${choices.max_locations}.`}
              placeholder="Type a country" options={choices.locations} values={section.locations ?? []}
              most={choices.max_locations} onChange={(locations) => patch({ locations: locations as Place[] })} />
      <Choose label="Languages" hint="The languages you can work in." placeholder="Type a language"
              options={choices.languages} values={config.languages ?? []}
              onChange={(languages) => edit({ ...config, languages: languages as Language[] })} />

      <fieldset className="picker">
        <legend>How do you want to work?</legend>
        <div className="picker-grid">
          {choices.workplaces.map((way) => {
            const value = way.value as Way;
            return (
              <label key={way.value} className="pick">
                <input type="checkbox" role="switch" checked={ways.includes(value)}
                       onChange={() => patch({ workplaces: ways.includes(value) ? ways.filter((each) => each !== value)
                         : [...ways, value] })} />
                <span>
                  {way.label}
                  <span className="pick-hint">{way.hint}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {!ready ? <p className="small unsaved">{onFinish ? "To go on" : "Not saved yet"}: {missing.join(", ")}.</p>
        : onFinish ? null : <Autosaved state={saving.state} error={saving.error} />}
      {onFinish ? (
        <>
          <Error>{finish.error}</Error>
          <button type="submit" className="main" disabled={!ready || finish.busy}>
            {finish.busy ? "Opening your jobs…" : "Show me my jobs"}
          </button>
        </>
      ) : null}
    </form>
  );
}

/** The red words, folded into one line until somebody wants to change them: most people keep the ones suggested
 * from their CV, and a second list of chips under the first was the longest part of the page. */
function Hidden({ values, suggested, onChange }: {
  values: string[];
  suggested: Review["suggestions"]["red"];
  onChange: (values: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  if (open) {
    return (
      <Words tone="red" label="Jobs I don't want" warnLong hint="Jobs with any of these words are hidden."
             placeholder="Add a word to hide" values={values} suggested={suggested}
             suggestedTitle="Suggested — tap one to hide those jobs" onChange={onChange} />
    );
  }
  const said = values.length > 3 ? `${values.slice(0, 2).join(", ")} and ${values.length - 2} more`
    : values.length > 1 ? `${values.slice(0, -1).join(", ")} and ${values.at(-1)}` : values[0];
  return (
    <div className="field hidden-words">
      <span className="label">Jobs I don't want</span>
      <p className="small">{said ? `Hiding jobs with ${said}.` : "Not hiding any jobs."}</p>
      <button type="button" className="secondary small" onClick={() => setOpen(true)}>Change</button>
    </div>
  );
}
