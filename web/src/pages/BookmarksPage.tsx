/** Saved: the jobs you put a bookmark on, each shown as the Jobs page shows a job, the latest first. One leaves
 * when you take its bookmark off, skip it or apply, or when it closes (owner, 2026-11-15). Searched and filtered as
 * Jobs is (owner, 2026-11-24: "a basic search bar and filtering function too"), for as long as the site is open. A
 * place of its own in the menu since 2026-12-04, where it was the second of three tabs inside Jobs. */
import { useEffect, useState } from "react";

import { CompaniesSection, FilterSheet, Finder, FiltersOn, MoreFilters, type Narrow, SitesSection, WhereSection, WIDE,
         folded, narrowed, narrowing, showing } from "../finder";
import { t } from "../i18n";
import { keep, peek } from "../kept";
import { useJobList } from "./JobsPage";

/** The jobs they bookmarked, as `kept.ts` keeps them. */
export const BOOKMARKED = "/jobs/bookmarked";
/** The filters as this tab last had them (`kept.ts`): coming back to Bookmarks finds them as they were. */
const FILTERS = `${BOOKMARKED}/filters`;

export function BookmarksPage({ onChanged }: {
  /** "I applied" changed the count the dashboard keeps. */
  onChanged: () => void;
}) {
  const [narrow, setNarrow] = useState<Narrow>(() => peek<Narrow>(FILTERS) ?? { q: "", ...WIDE });
  const set = (change: Partial<Narrow>) => setNarrow((now) => ({ ...now, ...change }));
  useEffect(() => keep(FILTERS, narrow), [narrow]);
  // Typing does not ask once a key: the search the list is asked for follows a moment after the last one.
  const [query, setQuery] = useState(() => `${narrowed(narrow)}`);
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(`${narrowed(narrow)}`), narrow.q ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [narrow]);
  const { jobs, total: count, offers, failed, card, more } = useJobList(BOOKMARKED, onChanged, query);
  const [choosing, setChoosing] = useState(false);
  const on = offers ? narrowing(narrow, offers) : [];
  const filtered = narrow.q.trim() !== "" || on.length > 0;
  const clear = () => setNarrow({ q: "", ...WIDE });
  return (
    <>
      <h1>{!jobs ? t.saved.title : filtered ? t.saved.match(count) : count ? t.saved.count(count) : t.saved.none}</h1>
      {/* How a job comes here, in sight on a phone too while none has. */}
      <p className={jobs && !count && !filtered ? "lede stays" : "lede"}>{t.saved.lede}</p>
      {count || filtered ? (
        <>
          <Finder query={narrow.q} onQuery={(q) => set({ q })} label={t.saved.search} on={on.length}
                  onOpen={() => setChoosing(true)} />
          <FiltersOn on={on} set={set} clear={clear} />
        </>
      ) : null}
      {choosing && offers ? (
        <FilterSheet on={on.length > 0} clear={clear} showing={showing(!jobs, count)}
                     onClose={() => setChoosing(false)}>
          <WhereSection narrow={narrow} set={set} offers={offers} />
          <MoreFilters on={folded(narrow)}>
            <CompaniesSection company={narrow.company} set={set} />
            <SitesSection narrow={narrow} set={set} offers={offers} />
          </MoreFilters>
        </FilterSheet>
      ) : null}
      {jobs && !count && filtered ? (
        <p className="muted">
          {t.saved.noneMatch}{" "}
          <button type="button" className="secondary small" onClick={clear}>{t.jobs.clearFilters}</button>
        </p>
      ) : null}
      <div className="jobs">{(jobs ?? []).map(card)}</div>
      {more}
      {failed ? <p className="error">{t.saved.failed}</p> : null}
    </>
  );
}
