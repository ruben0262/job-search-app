/** My search: the words that find and hide your jobs, where you can work, in which languages and which kinds
 * of job. Kept by itself a moment after each change (2026-12-04): no Save to find. Any word can be taken off, but
 * the server keeps a search only with three keywords, a country and a language, so while one is missing nothing is
 * kept, and leaving the page asks first whether to go back to the search as it was last kept (owner, 2026-12-10:
 * people left it below three thinking it was saved, and lost their changes, the words they don't want too).
 *
 * The same form is onboarding's second screen ("Is this right?"), with the name for your CVs on top and the
 * button that opens your jobs at its foot.
 */
import { useCallback, useEffect, useState } from "react";

import { api, type Config, type Schema } from "../api";
import { nameOf, t } from "../i18n";
import { useKept } from "../kept";
import { useLeaving } from "../route";
import { Autosaved, Choose, Error, Field, Prompt, Tips, Words, useAction, useAutosave } from "../ui";

type Review = Schema<"ReviewPage">;
type Section = Config["sections"][number];
type Place = NonNullable<Section["locations"]>[number];
type Language = NonNullable<Config["languages"]>[number];
type Way = NonNullable<Section["workplaces"]>[number];
type Kind = NonNullable<Config["employment"]>[number];
/** Full-time, part-time, a contract: all three until some are switched off (`libs.contracts.config`). */
const KINDS = Object.keys(t.search.kinds) as Kind[];

/** My search's title, and what the words do, said so they are chosen with care (owner, 2026-11-12). */
export function WordsPage() {
  return (
    <>
      <h1>{t.search.title}</h1>
      <p className="lede">{t.search.lede}</p>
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
  // the CV, which the search is kept without. A way of working and a job type need no line: the last one on
  // cannot be switched off (owner, 2026-12-10: "at least one ticked at all times").
  const short = (choices?.min_words ?? 0) - (section?.keywords.length ?? 0);
  const said = t.search;
  const lacking = !config || !section ? [said.wait] : [
    short > 0 ? said.moreWords(short) : null,
    section.locations?.length ? null : said.pickCountry,
    config.languages?.length ? null : said.pickLanguage,
  ].filter(Boolean);
  const missing = withName && !name.trim() ? [...lacking, said.typeName] : lacking;
  const ready = missing.length === 0;
  // Where they were going while what is here cannot be kept: asked first, on My search (setting up has its own
  // button and nowhere else to go).
  const [leaving, setLeaving] = useState<(() => void) | null>(null);
  const ask = useCallback((onward: () => void) => setLeaving(() => onward), []);
  useLeaving(!onFinish && edited && lacking.length > 0 ? ask : null);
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

  if (!review || !config || !section || !choices) return <p className="muted">{said.reading}</p>;

  const { suggestions } = review;
  const edit = (next: Config) => {
    setConfig(next);
    setEdited(true);
  };
  const patch = (changes: Partial<Section>) => edit({ ...config, sections: [{ ...section, ...changes }] });
  const limits = { most: choices.max_words, shortest: choices.shortest_word, longest: choices.longest_word };
  const ways = section.workplaces ?? [];
  const kinds = config.employment ?? KINDS;

  return (
    <form className="parts" onSubmit={(event) => {
      event.preventDefault();
      if (ready && onFinish) void finish.run();
    }}>
      {withName ? (
        <Field label={t.documents.yourName} hint={t.documents.nameHint}>
          <input value={name} autoComplete="name" onChange={(event) => setName(event.target.value)} />
        </Field>
      ) : null}

      <Words tone="green" label={said.wanted} warnLong limits={limits} hint={said.wantedHint(choices.min_words)}
             tips={said.wantedTips}
             placeholder={said.wantedPlaceholder} values={section.keywords} suggested={suggestions.green}
             suggestedTitle={said.suggestedForYou}
             display={(word) => (counts.has(norm(word)) ? `${word} · ${counts.get(norm(word))}` : word)}
             onChange={(keywords) => patch({ keywords })} />
      <Hidden values={section.exclude_keywords ?? []} suggested={suggestions.red} limits={limits}
              onChange={(exclude_keywords) => patch({ exclude_keywords })} />

      <Choose label={said.countries} hint={said.countriesHint(choices.max_locations)} tips={said.countriesTips}
              placeholder={said.typeCountry} values={section.locations ?? []}
              options={choices.locations.map((each) => (
                each.code ? { ...each, label: nameOf("country", each.code, each.label) } : each))}
              most={choices.max_locations} onChange={(locations) => patch({ locations: locations as Place[] })} />
      <Choose label={said.languages} hint={said.languagesHint} tips={said.languagesTips} placeholder={said.typeLanguage}
              options={choices.languages.map((each) => ({ ...each, label: nameOf("language", each.value, each.label) }))}
              values={config.languages ?? []}
              onChange={(languages) => edit({ ...config, languages: languages as Language[] })} />

      <fieldset className="picker">
        <legend>{said.how}</legend>
        <p className="hint">{said.howHint}</p>
        <Tips tips={[said.allOn]} />
        <div className="picker-grid">
          {choices.workplaces.map((way) => {
            const value = way.value as Way;
            const [label, hint] = said.workplaces[value] ?? [way.label, way.hint];
            return (
              <label key={way.value} className="pick">
                <input type="checkbox" role="switch" checked={ways.includes(value)}
                       disabled={ways.length === 1 && ways.includes(value)}
                       onChange={() => patch({ workplaces: ways.includes(value) ? ways.filter((each) => each !== value)
                         : [...ways, value] })} />
                <span>
                  {label}
                  <span className="pick-hint">{hint}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <fieldset className="picker">
        <legend>{said.kind}</legend>
        <p className="hint">{said.kindHint}</p>
        <Tips tips={[said.allOn]} />
        <div className="picker-grid">
          {KINDS.map((kind) => (
            <label key={kind} className="pick">
              <input type="checkbox" role="switch" checked={kinds.includes(kind)}
                     disabled={kinds.length === 1 && kinds.includes(kind)}
                     onChange={() => edit({ ...config, employment: kinds.includes(kind)
                       ? kinds.filter((each) => each !== kind) : [...kinds, kind] })} />
              <span>
                {said.kinds[kind][0]}
                <span className="pick-hint">{said.kinds[kind][1]}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {!ready ? <p className="small unsaved">{said.missing(Boolean(onFinish), missing.join(", "))}</p>
        : onFinish ? null : <Autosaved state={saving.state} error={saving.error} />}
      {leaving ? (
        <Prompt title={said.leaveTitle} onClose={() => setLeaving(null)}>
          <p className="small muted">{said.leaveBody(lacking.join(", "))}</p>
          <div className="row">
            <button type="button" onClick={() => setLeaving(null)}>{said.stay}</button>
            <button type="button" className="secondary"
                    onClick={() => {
                      setLeaving(null);
                      setEdited(false);
                      leaving();
                    }}>
              {said.leave}
            </button>
          </div>
        </Prompt>
      ) : null}
      {onFinish ? (
        <>
          <Error>{finish.error}</Error>
          <button type="submit" className="main" disabled={!ready || finish.busy}>
            {finish.busy ? said.opening : said.showMe}
          </button>
        </>
      ) : null}
    </form>
  );
}

/** The red words, folded into one line until somebody wants to change them: most people keep the ones suggested
 * from their CV, and a second list of chips under the first was the longest part of the page. */
function Hidden({ values, suggested, limits, onChange }: {
  values: string[];
  suggested: Review["suggestions"]["red"];
  limits: { most: number; shortest: number; longest: number };
  onChange: (values: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  if (open) {
    return (
      <Words tone="red" label={t.search.unwanted} warnLong limits={limits} hint={t.search.unwantedHint}
             tips={t.search.unwantedTips}
             placeholder={t.search.hidePlaceholder} values={values} suggested={suggested}
             suggestedTitle={t.app.suggestedHide} onChange={onChange} />
    );
  }
  const said = values.length > 3 ? t.search.andMore(values.slice(0, 2).join(", "), values.length - 2)
    : values.length > 1 ? `${values.slice(0, -1).join(", ")}${t.common.and}${values.at(-1)}` : values[0];
  return (
    <div className="field hidden-words">
      <span className="label">{t.search.unwanted}</span>
      <span className="hint">{t.search.unwantedHint}</span>
      <p className="small">{said ? t.search.hiding(said) : t.search.notHiding}</p>
      <button type="button" className="secondary small" onClick={() => setOpen(true)}>{t.alerts.change}</button>
    </div>
  );
}
