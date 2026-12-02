/** The operator panel — what needs a person, and who the accounts are. */
import { Fragment, useEffect, useRef, useState } from "react";

import { api, type Schema } from "../api";
import { keep, peek, readAhead, useKept } from "../kept";
import { standingWord } from "../membership";
import { AdminStorage } from "./AdminStorage";
import { AdminSubscriptions } from "./AdminSubscriptions";
import { BinIcon, Error, Field, Prompt, useAction } from "../ui";
import { JobsByCountry } from "./AdminCountries";
import { NETWORKS } from "../socials";
import { go } from "../route";
import { day } from "../time";

// What Admin's handlers answer, as the server says it (`services/api/admin_routes.py`): no copy kept here.
type Health = Schema<"Health">;
type UsersPage = Schema<"AccountsPage">;
type AdminUser = Schema<"AccountRow">;
type StageRow = Schema<"StageRow">;
type SeriesPoint = Schema<"SeriesPoint">;
type StageDetail = Schema<"StageDetail">;
type LatencyReport = Schema<"LatencyReport">;
type PipelineReport = Schema<"PipelineReport">;
type SourceFound = Schema<"SourceFound">;
type Settings = Schema<"PlatformSettings">;
type Source = Schema<"SourceRow">;
type AtsInfo = Schema<"AtsCeiling">;
type CorpusPage = Schema<"CorpusPage">;

/** The legal details, in the order the Terms name them (`libs.settings.OPERATOR_FIELDS`). */
const OPERATOR: [string, string][] = [
  ["name", "Name: the company, or yours as a sole trader"],
  ["address", "Registered address"],
  ["registration", "Registration number"],
  ["tax_number", "Tax or VAT number"],
  ["phone", "Phone number"],
  ["hosting", "Hosting provider: its name, address and email"],
];

/** What each provider and each thing written is called here; the lists themselves are the server's. */
const PROVIDER_NAMES: Record<string, string> = {
  anthropic: "Claude", codex: "ChatGPT", openai: "OpenAI key", gemini: "Gemini",
};
const WRITTEN_NAMES: Record<string, string> = { cv: "CV", cover: "Cover letter", chat: "Help chat" };



/** The four questions an operator arrives with, in the order they ask them. */
const TABS: [Tab, string][] = [
  ["health", "Health"],
  ["settings", "Settings"],
  ["corpus", "Corpus"],
  ["pipeline", "Pipeline"],
  ["latency", "Latency"],
  ["storage", "Storage"],
  ["accounts", "Accounts"],
  ["subscriptions", "Subscriptions"],
  ["outcomes", "Outcomes"],
  ["messages", "Messages"],
];

type Tab = "health" | "settings" | "corpus" | "pipeline" | "latency" | "storage" | "accounts" | "subscriptions"
  | "outcomes" | "messages";


/**
 * How long since an account did anything, in the unit an operator judges on.
 *
 * A date makes the reader do the subtraction; "45 days" is the answer they arrived for. This is the
 * whole of account lifecycle now — there is no automatic dormancy, so the only consequence of a
 * large number here is a person deciding to delete the account.
 */
function lastActive(iso: string | null): string {
  if (!iso) return "never";
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days < 1) return "today";
  return days === 1 ? "1 day" : `${days} days`;
}

/** What Admin reads as it opens, as `kept.ts` keeps it: read ahead when an admin's pointer reaches its link
 * (`App.tsx`), so it opens drawn. Each tab reads its own when it is opened. All of it, with the Corpus and
 * Latency tabs' first pages, was read on every page an admin loaded: eight reads, the heaviest two for tabs
 * not being opened (2026-11-20). */
export const ADMIN_READS = ["/admin/health", "/admin/settings", "/admin/sources"];

/** `tab` is the part of the address after `/admin/`: each tab has its own address, so an account's page
 * goes back to Accounts and a reload stays where it was. */
export function AdminPage({ tab: asked }: { tab: string }) {
  // Each part draws from what was read last time at once, and each as soon as its own read is back:
  // the page waited for all four, the slowest 2.7 s (2026-11-03).
  const kept = {
    health: useKept<Health>("/admin/health"),
    settings: useKept<Schema<"SettingsNow">>("/admin/settings"),
    sources: useKept<Schema<"SourceList">>("/admin/sources"),
  };
  const health = kept.health.data;
  const settings = kept.settings.data?.settings ?? null;
  const efforts = kept.settings.data?.efforts ?? [];
  const sources = kept.sources.data?.sources ?? null;
  const ats = kept.sources.data?.ats ?? null;
  const setHealth = (next: Health) => kept.health.set(() => next);
  const setSettings = (next: Settings) =>
    kept.settings.set((now) => ({ efforts: now?.efforts ?? [], settings: next }));
  const setSources = (change: (rows: Source[] | null) => Source[] | null) =>
    kept.sources.set((now) => now && { ...now, sources: change(now.sources) ?? now.sources });
  const setAts = (change: (row: AtsInfo | null) => AtsInfo | null) =>
    kept.sources.set((now) => now && { ...now, ats: change(now.ats) ?? now.ats });
  const tab = TABS.find(([key]) => key === asked)?.[0] ?? "health";
  const failed = kept.health.failed && !health;

  // One source, one number.
  const savePlatform = useAction(async (key: string, value: number) => {
    const body = await api.put<Schema<"SettingsNow">>(`/admin/settings/${key}`, { value });
    setSettings(body.settings);
  });

  const saveAddress = useAction(async (value: string) => {
    if (!value || value === settings?.support_email) return;
    const body = await api.put<Schema<"SettingsNow">>("/admin/settings/support_email", { value });
    setSettings(body.settings);
  });

  const saveSocial = useAction(async (network: string, value: string) => {
    if (!settings || value === (settings.socials[network] ?? "")) return;
    const body = await api.put<Schema<"SettingsNow">>("/admin/settings/socials",
      { value: { ...settings.socials, [network]: value } });
    setSettings(body.settings);
  });

  const saveOperator = useAction(async (field: string, value: string) => {
    if (!settings || value === (settings.operator[field] ?? "")) return;
    const body = await api.put<Schema<"SettingsNow">>("/admin/settings/operator",
      { value: { ...settings.operator, [field]: value } });
    setSettings(body.settings);
  });

  const saveResults = useAction(async (name: string, value: number) => {
    const next = { ...(settings?.source_results_per_query ?? {}), [name]: value };
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/source_results_per_query", { value: next });
    setSettings(body.settings);
    setSources((rows) =>
      rows?.map((row) => (row.name === name ? { ...row, results_per_query: value } : row)) ?? rows);
  });

  const saveAtsCompanies = useAction(async (value: number) => {
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/ats_companies_per_cycle", { value });
    setSettings(body.settings);
    setAts((row) => (row ? { ...row, companies_per_cycle: value } : row));
  });

  const saveQueries = useAction(async (name: string, value: number) => {
    const next = { ...(settings?.source_queries_per_cycle ?? {}), [name]: value };
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/source_queries_per_cycle", { value: next });
    setSettings(body.settings);
    setSources((rows) =>
      rows?.map((row) => (row.name === name ? { ...row, queries_per_cycle: value } : row)) ?? rows);
  });

  const saveFreshness = useAction(async (name: string, hours: number) => {
    const next = { ...(settings?.source_freshness_hours ?? {}), [name]: hours };
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/source_freshness_hours", { value: next });
    setSettings(body.settings);
    setSources((rows) => rows?.map((row) => (row.name === name ? { ...row, hours } : row)) ?? rows);
  });

  // The other half of the same question, and it had no control until 2026-08-09: `fresh` is how
  // far back the source is asked, `keep` is how long what it returned stays deliverable. Setting
  // the first without the second meant an operator could widen a window, watch rows arrive, and
  // never learn that a floor they could not see was discarding them.
  const saveMinAge = useAction(async (name: string, hours: number) => {
    const next = { ...(settings?.source_min_age_hours ?? {}), [name]: hours };
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/source_min_age_hours", { value: next });
    setSettings(body.settings);
    setSources((rows) =>
      rows?.map((row) => (row.name === name ? { ...row, min_age_hours: hours } : row)) ?? rows);
  });

  // The alert key is `dead_letter:<lane>`.
  const discardDead = useAction(async (lane: string) => {
    await api.del(`/admin/queue/dead?lane=${encodeURIComponent(lane)}`);
    const fresh = await api.get<Health>("/admin/health");
    setHealth(fresh);
  });

  // One provider's model for one thing written, saved when the field is left.
  const saveModel = useAction(async (kind: string, provider: string, model: string) => {
    const now = settings?.document_models ?? {};
    if (!model || model === now[kind]?.[provider]) return;
    const next = { ...now, [kind]: { ...now[kind], [provider]: model } };
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/document_models", { value: next });
    setSettings(body.settings);
  });

  const saveEffort = useAction(async (kind: string, level: string) => {
    const next = { ...(settings?.claude_effort ?? {}), [kind]: level };
    const body = await api.put<Schema<"SettingsNow">>("/admin/settings/claude_effort", { value: next });
    setSettings(body.settings);
  });

  const saveMaxAge = useAction(async (hours: number) => {
    const body = await api.put<Schema<"SettingsNow">>(
      "/admin/settings/job_max_age_hours", { value: hours });
    setSettings(body.settings);
  });

  // Each tab draws as soon as its own read is back. Every one of them waited for the health read and the
  // whole account list, the two slowest, whichever tab was asked for (2026-11-20).
  return (
    <>
      <div className="spread">
        <h1>Platform</h1>
        {health ? (
          <span className="small muted">
            checked {new Date(health.checked_at).toLocaleTimeString()}
          </span>
        ) : null}
      </div>

      {/* Tabs, because this page had six stacked sections and no shape. */}
      <nav className="tabs">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={tab === key ? "tab on" : "tab"}
            // In place of this address, not after it: going back leaves Admin, not the last tab.
            onClick={() => go(`/admin/${key}`, true)}
          >
            {label}
            {key === "health" && health && health.alerts.length > 0 ? (
              <span className="tab-count">{health.alerts.length}</span>
            ) : null}
          </button>
        ))}
      </nav>

      {tab !== "health" ? null : !health ? (
        <p className={failed ? "error" : "muted"}>{failed ? "Could not read the platform state." : "Loading…"}</p>
      ) : (
        <>
      {/* What needs a person. */}
      {health.alerts.length === 0 ? (
        <p className="muted">Nothing needs a person right now.</p>
      ) : (
        <div style={{ marginBottom: "2rem" }}>
          {health.alerts.map((alert) => (
            <div key={alert.key} className={`banner ${alert.severity === "page" ? "error" : "warning"}`}
                 style={{ marginBottom: "0.6rem" }}>
              {/* Only the dead-letter alert is dismissable. */}
              {alert.key.startsWith("dead_letter") ? (
                <button className="alert-dismiss" disabled={discardDead.busy}
                        title="Discard these dead-lettered jobs. The failure is written to the log first."
                        onClick={() => void discardDead.run(alert.key.split(":")[1] ?? "")}>
                  ×
                </button>
              ) : null}
              <strong>{alert.severity === "page" ? "Needs you now" : "Needs you today"}</strong>
              {alert.user_email ? <span className="muted"> · {alert.user_email}</span> : null}
              <br />
              {alert.text}
              <br />
              <span className="small muted">{alert.action}</span>
            </div>
          ))}
          <Error>{discardDead.error}</Error>
        </div>
      )}

      <dl className="stats">
        <Stat value={health.corpus_rows.toLocaleString()} label="corpus rows" />
        <Stat value={`${health.users_active}/${health.users_total}`} label="active users" />
        <Stat value={gigabytes(health.database_bytes)} label="database" />
        <Stat
          value={`${gigabytes(health.disk_used_bytes)} of ${gigabytes(health.disk_total_bytes)}`}
          label={`disk used, ${Math.round((100 * health.disk_used_bytes) / Math.max(health.disk_total_bytes, 1))}%`}
        />
      </dl>

      {/* Here, under the numbers, from Corpus (owner, 2026-12-02). */}
      <div style={{ marginTop: "2.5rem" }}><JobsByCountry /></div>

      <h2 style={{ marginTop: "2.5rem" }}>Queue</h2>
      <div className="table-scroll"><table>
        <thead>
          <tr>
            <th>Lane</th>
            <th>Ready</th>
            <th>Claimed</th>
            <th>Dead</th>
            <th>Oldest</th>
          </tr>
        </thead>
        <tbody>
          {health.lanes.map((lane) => (
            <tr key={lane.lane}>
              <td>{lane.lane}</td>
              <td className="num">{lane.ready}</td>
              <td className="num">{lane.claimed}</td>
              {/* Dead letters are the only number here worth a colour: everything else is a reading. */}
              <td className="num" style={lane.dead ? { color: "var(--danger)" } : undefined}>
                {lane.dead}
              </td>
              <td className="num job-sub">
                {lane.oldest_ready_min ? `${Math.round(lane.oldest_ready_min)}m` : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
        </>
      )}

      {tab === "settings" ? <>      {/* **What the operator owns.** Freshness and cadence stopped being user preferences on
          2026-08-01: the product streams the newest postings, so both are properties of what it is
          rather than choices. Per source, because sites differ in how fast they list. */}
      {settings ? (
        <div className="card" style={{ marginBottom: "1.5rem" }}>
          <h2 style={{ marginTop: 0 }}>Platform settings</h2>


          <label className="label" htmlFor="maxage" style={{ marginTop: "1.5rem" }}>
            Job shelf life
          </label>
          <span className="hint">
            How old a posting may be and still be scored and sent. The only age check between the
            corpus and a feed — shorter means fresher cards and a thinner feed, longer means a
            posting keeps its chance to be sent while the queue drains.
          </span>
          <select
            id="maxage"
            value={settings.job_max_age_hours}
            disabled={saveMaxAge.busy}
            onChange={(event) => void saveMaxAge.run(Number(event.target.value))}
            style={{ maxWidth: "18rem" }}
          >
            {/* Whatever is set is offered, so a value chosen before these options still shows. */}
            {[...new Set([6, 12, 24, 36, 48, 72, 96, 168, 336, 504, 720, settings.job_max_age_hours])]
              .sort((a, b) => a - b).map((hours) => (
              <option key={hours} value={hours}>
                {hours < 48 ? `${hours} hours` : `${hours / 24} days`}
              </option>
            ))}
          </select>
          <Error>{saveMaxAge.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>Per source</p>
          <span className="hint">
            <strong>Keep</strong> is how long a posting from that source stays deliverable once
            it is in the corpus, and it is the floor the global window cannot push below: at six
            hours globally, fifteen of seventeen sources returned nothing at all, because a board
            that publishes a few times a day has nothing posted in the last six.{" "}
            <strong>Freshness</strong> is how recent a posting must be to qualify. LinkedIn lists
            within minutes; a company board is reached whenever our token list gets there, so the
            same window would keep 2% of it. No source is asked for a word: each is read whole.{" "}
            <strong>Calls</strong> is for Adzuna alone, metered by the call: how many countries a run
            reads, each at its newest.
          </span>
          <Error>{saveFreshness.error ?? saveMinAge.error ?? saveQueries.error}</Error>
          <div className="sources">
            <div className="source-row source-head">
              <span className="source-name">source</span>
              <span>fresh</span>
              <span>keep</span>
              <span>calls</span>
              <span>results</span>
            </div>
            {(sources ?? []).map((source) => (
              <div key={source.name} className="source-row">
                <span className="source-name">{source.name}</span>
                <select
                  value={source.hours}
                  disabled={saveFreshness.busy}
                  aria-label={`${source.name} freshness`}
                  onChange={(event) =>
                    void saveFreshness.run(source.name, Number(event.target.value))}
                >
                  {choices([1, 2, 4, 6, 12, 24, 48, 72, 168], source.hours).map((hours) => (
                    <option key={hours} value={hours}>{hours}h</option>
                  ))}
                </select>
                <select
                  value={source.min_age_hours}
                  disabled={saveMinAge.busy}
                  aria-label={`${source.name} keep`}
                  onChange={(event) =>
                    void saveMinAge.run(source.name, Number(event.target.value))}
                >
                  {choices([1, 2, 4, 6, 12, 24, 48, 72, 168], source.min_age_hours).map((hours) => (
                    <option key={hours} value={hours}>{hours}h</option>
                  ))}
                </select>
                {/* Only a source metered by the call has a number of calls to set. */}
                {source.queries_per_cycle === null ? (
                  <span className="muted">—</span>
                ) : (
                  <select
                    value={source.queries_per_cycle}
                    disabled={saveQueries.busy}
                    aria-label={`${source.name} calls a run`}
                    onChange={(event) => void saveQueries.run(source.name, Number(event.target.value))}
                  >
                    {choices([1, 2, 3, 4, 6, 8, 12], source.queries_per_cycle).map((n) => (
                      <option key={n} value={n}>{n}</option>
                    ))}
                  </select>
                )}
                <Results source={source} save={saveResults} />
              </div>
            ))}
          </div>

          {/* The ATS ceiling, with the number it is a ceiling on. */}
          {ats ? (
            <>
              <p className="label" style={{ marginTop: "1.5rem" }}>Company boards per cycle</p>
              <span className="hint">
                The ATS family polls one company board at a time. We hold{" "}
                <strong>{ats.companies_held.toLocaleString()}</strong> company tokens, collected
                automatically from apply links we have seen. A cycle that polls fewer than we hold
                reaches the rest on later cycles; “Every company” polls them all on every cycle.
              </span>
              <div className="row" style={{ marginTop: "0.6rem", alignItems: "center" }}>
                <select
                  value={ats.companies_per_cycle}
                  disabled={saveAtsCompanies.busy}
                  aria-label="ATS company boards per cycle"
                  onChange={(event) => void saveAtsCompanies.run(Number(event.target.value))}
                  style={{ maxWidth: "10rem" }}
                >
                  {choices([0, 100, 200, 400, 800, 1500, 3000], ats.companies_per_cycle).map((n) => (
                    <option key={n} value={n}>{n === 0 ? "Every company" : n.toLocaleString()}</option>
                  ))}
                </select>
                <span className={ats.companies_per_cycle > 0 && ats.companies_held > ats.companies_per_cycle
                  ? "small behind" : "small muted"}>
                  of {ats.companies_held.toLocaleString()} held
                </span>
              </div>
              <Error>{saveAtsCompanies.error}</Error>
            </>
          ) : null}

          <p className="label" style={{ marginTop: "1.5rem" }}>Descriptions fetched per cycle</p>
          <span className="hint">
            For the boards other than LinkedIn: a job with no description has only its title to match.
            LinkedIn&apos;s are fetched for the rest of each pass, as many at once as the proxy has
            addresses (below).
          </span>
          <select
            value={settings.describe_per_cycle}
            disabled={savePlatform.busy}
            aria-label="Descriptions fetched per cycle"
            onChange={(event) =>
              void savePlatform.run("describe_per_cycle", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[50, 100, 200, 400, 800].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Proxy addresses</p>
          <span className="hint">
            How many addresses the site proxy sends from. LinkedIn is read this many pages at once, one
            from each address. Set it to what the proxy has: more gets pages refused, fewer leaves
            addresses idle and LinkedIn&apos;s jobs waiting longer for their text.
          </span>
          <select
            value={settings.proxy_exits}
            disabled={savePlatform.busy}
            aria-label="Proxy addresses"
            onChange={(event) => void savePlatform.run("proxy_exits", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[...new Set([1, 2, 3, 4, 5, 6, 7, 8, 10, 12, settings.proxy_exits])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Jobs kept for</p>
          <span className="hint">
            How long a job stays before it is moved to the archive file, compressed. Keep it at least
            the job shelf life above: a job archived sooner leaves everybody&apos;s list then. A job
            somebody applied to, or wrote a cover letter for, stays in their Applied list whatever this
            says.
          </span>
          <select
            value={settings.corpus_retention_days}
            disabled={savePlatform.busy}
            aria-label="Jobs kept for"
            onChange={(event) =>
              void savePlatform.run("corpus_retention_days", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {/* Whatever is set is offered, so a value chosen before these options still shows. */}
            {[...new Set([7, 10, 15, 21, 30, 60, 90, settings.corpus_retention_days])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>{n} days</option>
              ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Jobs archived per harvest run</p>
          <span className="hint">
            How many jobs past their keep each harvest run writes to the archive and takes out of the database. More
            catches up sooner after the keep is shortened, and makes each run longer: 5,000 took about 35 seconds.
          </span>
          <select
            value={settings.archive_batch}
            disabled={savePlatform.busy}
            aria-label="Jobs archived per harvest run"
            onChange={(event) => void savePlatform.run("archive_batch", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[...new Set([1000, 2000, 5000, 10000, 20000, settings.archive_batch])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>{n.toLocaleString()}</option>
              ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Deleted accounts listed for</p>
          <span className="hint">
            How long Accounts still lists an account after it is deleted (its address, plan and when it went),
            before the database erases that too. The Privacy Policy says this number. A change counts for accounts
            deleted after it.
          </span>
          <select
            value={settings.deleted_account_keep_days}
            disabled={savePlatform.busy}
            aria-label="Deleted accounts listed for"
            onChange={(event) =>
              void savePlatform.run("deleted_account_keep_days", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[...new Set([7, 14, 30, 60, 90, settings.deleted_account_keep_days])]
              .sort((a, b) => a - b)
              .map((n) => (
                <option key={n} value={n}>{n} days</option>
              ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Built documents kept for</p>
          <span className="hint">
            How long a CV or cover letter waits to be downloaded before it is deleted (D9). Longer
            lets a person come back for it; shorter keeps less of anybody&apos;s CV on this server.
          </span>
          <select
            value={settings.document_keep_hours}
            disabled={savePlatform.busy}
            aria-label="Built documents kept for"
            onChange={(event) =>
              void savePlatform.run("document_keep_hours", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[1, 6, 24].map((n) => (
              <option key={n} value={n}>{n === 1 ? "1 hour" : `${n} hours`}</option>
            ))}
          </select>
          <Error>{savePlatform.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>AI models</p>
          <span className="hint">
            The model each provider writes with, on an API key or a sign-in: a CV, a cover letter, and the
            help chat&apos;s answers. The prompts were measured on Claude Haiku and ChatGPT&apos;s Sol; other
            models run them unmeasured. A name the provider does not know fails everything it writes.
          </span>
          <div className="table-scroll"><table>
            <thead>
              <tr>
                <th>Provider</th>
                {Object.keys(settings.document_models).map((kind) => (
                  <th key={kind}>{WRITTEN_NAMES[kind] ?? kind}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.keys(settings.document_models.cv ?? {}).map((provider) => (
                <tr key={provider}>
                  <td>{PROVIDER_NAMES[provider] ?? provider}</td>
                  {Object.entries(settings.document_models).map(([kind, models]) => (
                    <td key={kind}>
                      <input
                        defaultValue={models[provider]}
                        aria-label={`${PROVIDER_NAMES[provider] ?? provider}, ${WRITTEN_NAMES[kind] ?? kind}`}
                        disabled={saveModel.busy}
                        onBlur={(event) => void saveModel.run(kind, provider, event.target.value.trim())}
                        style={{ maxWidth: "12rem" }}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table></div>
          <Error>{saveModel.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>How hard Claude thinks</p>
          <span className="hint">
            Before it writes. Higher writes slower and uses more of the person&apos;s plan or key. ChatGPT,
            OpenAI and Gemini think at their own setting.
          </span>
          {Object.entries(settings.claude_effort).map(([kind, level]) => (
            <label key={kind} className="small" style={{ display: "block", marginTop: "0.5rem" }}>
              {WRITTEN_NAMES[kind] ?? kind}{" "}
              <select
                value={level}
                disabled={saveEffort.busy}
                onChange={(event) => void saveEffort.run(kind, event.target.value)}
                style={{ maxWidth: "10rem" }}
              >
                {efforts.map((each) => <option key={each} value={each}>{each}</option>)}
              </select>
            </label>
          ))}
          <Error>{saveEffort.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>Daily email goes out at</p>
          <span className="hint">
            The hour of each person&apos;s own day their email of new jobs is sent, for those who
            turned it on.
          </span>
          <select
            value={settings.email_digest_hour}
            disabled={savePlatform.busy}
            aria-label="Daily email goes out at"
            onChange={(event) => void savePlatform.run("email_digest_hour", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            {[6, 7, 8, 9, 10, 12, 18].map((n) => (
              <option key={n} value={n}>{`${n}:00`}</option>
            ))}
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Support address</p>
          <span className="hint">
            Where the Help page&apos;s contact form is emailed. Each message is also kept under
            Messages, sent or not, and a reply goes to the person&apos;s own address.
          </span>
          <input
            type="email"
            aria-label="Support address"
            defaultValue={settings.support_email}
            disabled={saveAddress.busy}
            onBlur={(event) => void saveAddress.run(event.target.value.trim())}
            style={{ maxWidth: "20rem", marginTop: "0.5rem" }}
          />
          <Error>{saveAddress.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>Legal details</p>
          <span className="hint">
            Who runs the site, as the law requires the Terms, the Privacy Policy and the other legal pages to say
            before anybody signs up or pays. One left empty shows there as not filled in yet.
          </span>
          {OPERATOR.map(([field, label]) => (
            <Field key={field} label={label}>
              <input defaultValue={settings.operator[field] ?? ""} maxLength={300} disabled={saveOperator.busy}
                     onBlur={(event) => void saveOperator.run(field, event.target.value.trim())} />
            </Field>
          ))}
          <Error>{saveOperator.error}</Error>

          <p className="label" style={{ marginTop: "1.5rem" }}>Help chat</p>
          <span className="hint">
            Answers questions on the Help page, with the help chat models above.
          </span>
          <select
            value={settings.support_chat_enabled}
            disabled={savePlatform.busy}
            aria-label="Help chat"
            onChange={(event) =>
              void savePlatform.run("support_chat_enabled", Number(event.target.value))}
            style={{ maxWidth: "10rem", marginTop: "0.5rem" }}
          >
            <option value={0}>Off</option>
            <option value={1}>On</option>
          </select>

          <p className="label" style={{ marginTop: "1.5rem" }}>Social links</p>
          <span className="hint">
            Shown to everybody at the foot of the landing page. Discord also under its question, and in the app's
            bar, Settings and Help. Empty hides one.
          </span>
          {Object.keys(settings.socials).map((network) => (
            <input key={network} type="url" placeholder="https://" maxLength={300}
                   aria-label={`${NETWORKS[network]?.name ?? network} link`}
                   defaultValue={settings.socials[network]} disabled={saveSocial.busy}
                   onBlur={(event) => void saveSocial.run(network, event.target.value.trim())}
                   style={{ maxWidth: "26rem", marginTop: "0.5rem" }} />
          ))}
          <Error>{saveSocial.error}</Error>
        </div>
      ) : null}</> : null}


      {tab === "corpus" ? <CorpusTab /> : null}
      {tab === "pipeline" ? <PipelineTab /> : null}
      {tab === "latency" ? <LatencyTab /> : null}
      {tab === "storage" ? <AdminStorage /> : null}
      {tab === "subscriptions" ? <AdminSubscriptions /> : null}
      {tab === "outcomes" ? <OutcomesTab /> : null}
      {tab === "messages" ? <MessagesTab /> : null}

      {tab === "accounts" ? <AccountsTab /> : null}
    </>
  );
}

/** Admin's account lists (`libs.membership.standing`), and what each row of them says it is. */
const SHOWN: [string, string][] = [["current", "Current"], ["ended", "Membership ended"],
  ["unverified", "Email not confirmed"], ["deleted", "Deleted"], ["all", "All"]];
const usersPath = (search: string, offset: number, show: string) =>
  `/admin/users?${new URLSearchParams({ q: search.trim(), offset: String(offset), show })}`;
/** The Accounts tab as it opens: the current accounts' first page, nothing searched for (`kept.ts`). */
const USERS_FIRST = usersPath("", 0, "current");
/** How long the pointer rests on an account's row before its page is read ahead. Read the moment the pointer
 * entered, every row it crossed on its way down the table asked for an account's whole list of jobs. */
const REST_MS = 150;

/** The accounts of one list, a page at a time, the first to join first; an address typed finds its account.
 * The current ones first: an address confirmed and a plan that has not ended (owner, 2026-12-02). */
function AccountsTab() {
  const [page, setPage] = useState<UsersPage | null>(() => peek<UsersPage>(USERS_FIRST));
  const [q, setQ] = useState("");
  const [show, setShow] = useState("current");
  const [failed, setFailed] = useState(false);
  // The account being deleted, held until the typed address matches. `null` closes the dialog.
  const [doomed, setDoomed] = useState<AdminUser | null>(null);
  const [typed, setTyped] = useState("");
  // The read asked for last: the answer to an earlier one is not drawn over it.
  const asked = useRef(0);
  const resting = useRef<number | undefined>(undefined);

  const load = async (offset: number, search: string) => {
    const mine = ++asked.current;
    const path = usersPath(search, offset, show);
    try {
      const body = await api.get<UsersPage>(path);
      if (mine !== asked.current) return;
      if (path === USERS_FIRST) keep(path, body);
      setPage(body);
      setFailed(false);
    } catch {
      if (mine === asked.current) setFailed(true);
    }
  };
  // As the tab opens, and a moment after the last letter of a search.
  useEffect(() => {
    const timer = window.setTimeout(() => void load(0, q), q ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [q, show]);
  useEffect(() => () => window.clearTimeout(resting.current), []);
  const again = () => load(page?.offset ?? 0, q);

  const toggleAdmin = useAction(async (user: AdminUser) => {
    await api.put(`/admin/users/${user.id}/admin`, { is_admin: !user.is_admin });
    await again();
  });

  const removeUser = useAction(async (user: AdminUser, email: string) => {
    await api.del(`/admin/users/${user.id}`, { email });
    await again();
    setDoomed(null);
    setTyped("");
  });

  return (
    <>
      <h2 style={{ marginTop: "2.5rem" }}>Accounts</h2>
      <div className="admin-filters">
        <div className="search">
          <input type="search" value={q} placeholder="Email address" aria-label="Find an account by its email address"
                 onChange={(event) => setQ(event.target.value)} />
        </div>
        <div className="chips" role="group" aria-label="Which accounts">
          {SHOWN.map(([key, name]) => (
            <button key={key} type="button" className={show === key ? "chip on" : "chip"} aria-pressed={show === key}
                    onClick={() => setShow(key)}>
              {name}
              {page?.counts[key] !== undefined ? <span className="count">{page.counts[key]!.toLocaleString()}</span>
                : null}
            </button>
          ))}
        </div>
      </div>
      {failed ? <p className="error">Could not read the accounts.</p> : null}
      {!page ? (failed ? null : <p className="muted">Loading…</p>) : (
        <>
          <p className="facts">
            {page.total.toLocaleString()} {SHOWN.find(([key]) => key === show)?.[1].toLowerCase()}{" "}
            {page.total === 1 ? "account" : "accounts"}
            {q.trim() ? " with this in their address" : ""}.
            {show === "deleted" || show === "all" ? " A deleted account is listed until its record is erased." : ""}
          </p>
          <div className="table-scroll"><table>
            <thead>
              <tr>
                <th>Email</th>
                <th>Status</th>
                <th>Telegram</th>
                <th>Onboarded</th>
                <th>Membership</th>
                <th>Last active</th>
                <th>Access</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {page.users.map((user) => user.standing === "deleted" ? (
                // Nothing left to open: what was kept of it, in the row.
                <tr key={user.id} className="muted">
                  <td>{user.email}</td>
                  <td className="job-sub">
                    Deleted {user.deleted_at ? day(user.deleted_at) : ""}{user.deleted_by ? ` by ${user.deleted_by}` : ", by them"}
                  </td>
                  <td className="job-sub">—</td>
                  <td className="job-sub">—</td>
                  <td className="job-sub">{standingWord(user.membership, user.free_access, user.is_admin)[0]}</td>
                  <td className="job-sub">{lastActive(user.last_active_at)}</td>
                  <td className="job-sub" colSpan={2}>
                    {user.erased_at ? `Erased ${day(user.erased_at)}` : ""}
                  </td>
                </tr>
              ) : (
                // The whole row opens the account, as its own page at its own address. Its page is read once
                // the pointer has rested on the row, so it opens drawn.
                <tr key={user.id} className="row-link"
                    onClick={() => go(`/admin/users/${user.id}`)}
                    onPointerEnter={() => {
                      window.clearTimeout(resting.current);
                      resting.current = window.setTimeout(
                        () => readAhead([`/admin/users/${user.id}`, "/admin/limits"]), REST_MS);
                    }}
                    onPointerLeave={() => window.clearTimeout(resting.current)}>
                  <td>{user.email}</td>
                  <td className="job-sub">
                    {user.standing === "ended" ? "membership ended"
                      : user.standing === "unverified" ? "email not confirmed" : user.status}
                  </td>
                  <td className="job-sub">{user.telegram}</td>
                  <td className="job-sub">{user.onboarded ? "yes" : "no"}</td>
                  <td className="job-sub">{standingWord(user.membership, user.free_access, user.is_admin)[0]}</td>
                  <td className="job-sub">{lastActive(user.last_active_at)}</td>
                  {/* Both controls stop the click reaching the row, or granting access would also navigate. */}
                  <td onClick={(event) => event.stopPropagation()}>
                    <label className="switch" title="Operator access">
                      <input
                        type="checkbox"
                        role="switch"
                        checked={user.is_admin}
                        disabled={toggleAdmin.busy}
                        onChange={() => void toggleAdmin.run(user)}
                      />
                      <span>admin</span>
                    </label>
                  </td>
                  <td onClick={(event) => event.stopPropagation()}>
                    <button
                      type="button"
                      className="bell-act danger"
                      aria-label={`Delete ${user.email}`}
                      title="Delete this account"
                      onClick={() => { setDoomed(user); setTyped(""); }}
                    >
                      <BinIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table></div>
          {page.total > page.page_size ? (
            <div className="row" style={{ marginTop: "0.8rem" }}>
              <button className="secondary" disabled={page.offset === 0}
                      onClick={() => void load(Math.max(page.offset - page.page_size, 0), q)}>
                Previous
              </button>
              <button className="secondary" disabled={page.offset + page.page_size >= page.total}
                      onClick={() => void load(page.offset + page.page_size, q)}>
                Next
              </button>
            </div>
          ) : null}
        </>
      )}

      {/* The address has to be typed, and the server checks it too. */}
      {doomed ? (
        <Prompt title="Delete this account?" onClose={() => setDoomed(null)}>
            <p className="facts">
              Everything belonging to <strong>{doomed.email}</strong> goes: their profile files,
              labels, documents, models and history. It happens immediately and cannot be undone.
              Their address, plan and when it went stay listed under Deleted until that record is erased.
            </p>
            <label className="label" htmlFor="confirm-email">Type the address to confirm</label>
            <input
              id="confirm-email"
              value={typed}
              autoComplete="off"
              placeholder={doomed.email}
              onChange={(event) => setTyped(event.target.value)}
            />
            <Error>{removeUser.error}</Error>
            <div style={{ display: "flex", gap: "0.6rem", marginTop: "1rem" }}>
              <button
                className="danger-btn"
                disabled={
                  removeUser.busy || typed.trim().toLowerCase() !== doomed.email.toLowerCase()
                }
                onClick={() => void removeUser.run(doomed, typed.trim())}
              >
                {removeUser.busy ? "Deleting…" : "Delete permanently"}
              </button>
              <button className="secondary" onClick={() => setDoomed(null)}>Cancel</button>
            </div>
        </Prompt>
      ) : null}
    </>
  );
}

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <div className="stat">
      <dt>{value}</dt>
      <dd>{label}</dd>
    </div>
  );
}


/** What the shared corpus actually holds, and the terms filling it. */
/** What people say happened after they applied, by the CV that went with it: whether the CVs made here,
 * and passing the ATS check, get people interviews (owner, 2026-11-03). */
function OutcomesTab() {
  const { data: rows } = useKept<Schema<"OutcomeRow">[]>("/admin/outcomes");
  if (rows === null) return <p className="muted">Loading outcomes…</p>;
  if (rows.length === 0) return <p className="muted">Nobody has marked a job applied yet.</p>;
  const rate = (part: number, whole: number) => (whole ? `${Math.round((part / whole) * 100)}%` : "–");
  return (
    <>
      <p className="small muted">
        Each stage counts every application that reached it or went past it, as people mark them on
        Applied. The CV is the newest one still kept for the job, so one deleted counts as none made here.
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Applications</th><th>Applied</th><th>Interview</th><th>Offer</th><th>Got the job</th>
              <th>Not this time</th><th>Interview rate</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.group}>
                <td>{row.group}</td><td>{row.applied}</td><td>{row.interview}</td><td>{row.offer}</td>
                <td>{row.hired}</td><td>{row.rejected}</td><td>{rate(row.interview, row.applied)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** What people wrote on the Help page, newest first, and whether each reached the support inbox. */
function MessagesTab() {
  const { data: rows } = useKept<Schema<"ContactRow">[]>("/admin/contact");
  if (rows === null) return <p className="muted">Loading messages…</p>;
  if (rows.length === 0) return <p className="muted">Nobody has written yet.</p>;
  return (
    <div className="messages">
      {rows.map((row) => (
        <details key={row.reference} className="card">
          <summary>
            <strong>{row.subject}</strong>{" "}
            <span className="small muted">
              {row.reference} · {row.email} · {new Date(row.created_at).toLocaleString()}
              {row.emailed ? "" : " · not emailed"}
            </span>
          </summary>
          <p style={{ whiteSpace: "pre-wrap" }}>{row.message}</p>
          <a className="small" href={`mailto:${row.email.split("@").map(encodeURIComponent).join("@")}?subject=${encodeURIComponent(`Re: ${row.subject} (${row.reference})`)}`}>
            Reply to {row.email}
          </a>
        </details>
      ))}
    </div>
  );
}

/** What the corpus tab is asked (`/admin/corpus`): its words, then each filter, "" for any. */
type CorpusAsk = { q: string; source: string; place: string; workplace: string; text: string; days: string };
const CORPUS_ANY: CorpusAsk = { q: "", source: "", place: "", workplace: "", text: "", days: "30" };
const corpusPath = (ask: CorpusAsk, offset: number) =>
  `/admin/corpus?${new URLSearchParams({ ...ask, offset: String(offset) })}`;
/** The corpus tab as it opens: nothing narrowed, the last 30 days, the first page. */
const CORPUS_FIRST = corpusPath(CORPUS_ANY, 0);
const FOUND_WITHIN: [string, string][] = [["1", "In 24 hours"], ["7", "In 7 days"], ["21", "In 21 days"],
  ["30", "In 30 days"], ["0", "Any time"]];
const WORKPLACES: [string, string][] = [["remote", "Remote"], ["hybrid", "Hybrid"], ["onsite", "On site"]];
const TEXT_STATES: [string, string][] = [["read", "Text read"], ["waiting", "Waiting for its text"],
  ["given_up", "Text given up on"], ["closed", "Closed"]];
const TEXT_WORDS: Record<string, [string, string]> = {
  read: ["read", "var(--score)"], waiting: ["waiting", "var(--muted)"], given_up: ["given up", "var(--dim)"],
  closed: ["closed", "var(--dim)"],
};

/** Every job collected, found by its words, number or link, and narrowed by source, country, way of working,
 * text and when it was found (owner, 2026-12-02: "more of a filter that we can play with"). A pick reads at
 * once; the words on Search, since a word few jobs have is looked for in every job of the time picked. */
function CorpusTab() {
  // The first page drawn from last time at once (`kept.ts`).
  const [page, setPage] = useState<CorpusPage | null>(() => peek<CorpusPage>(CORPUS_FIRST));
  const [ask, setAsk] = useState<CorpusAsk>(CORPUS_ANY);
  const [words, setWords] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  // The newest read is the one drawn: a slow answer to an earlier search landed over a later one's.
  const newest = useRef(0);
  const load = async (wanted: CorpusAsk, offset = 0) => {
    const mine = ++newest.current;
    const path = corpusPath(wanted, offset);
    setBusy(true);
    try {
      const body = await api.get<CorpusPage>(path);
      if (path === CORPUS_FIRST) keep(path, body);
      if (mine === newest.current) {
        setPage(body);
        setFailed(false);
      }
    } catch {
      if (mine === newest.current) setFailed(true);
    } finally {
      if (mine === newest.current) setBusy(false);
    }
  };
  useEffect(() => void load(ask), [ask]);
  const narrow = (field: keyof CorpusAsk, value: string) => setAsk((was) => ({ ...was, [field]: value }));
  const narrowed = Object.entries(ask).some(([field, value]) => value !== CORPUS_ANY[field as keyof CorpusAsk]);
  const within = FOUND_WITHIN.find(([days]) => days === ask.days)?.[1].toLowerCase() ?? "";
  const placeName = (slug: string) => slug === "none" ? "No country found"
    : page?.places.find((place) => place.slug === slug)?.name ?? slug;
  // Each filter that is on, as the chip that takes it off.
  const on: [keyof CorpusAsk, string][] = ([
    ["q", ask.q && `“${ask.q}”`],
    ["days", ask.days !== CORPUS_ANY.days && `Found ${within}`],
    ["source", ask.source],
    ["place", ask.place && placeName(ask.place)],
    ["workplace", WORKPLACES.find(([key]) => key === ask.workplace)?.[1]],
    ["text", TEXT_STATES.find(([key]) => key === ask.text)?.[1]],
  ] as [keyof CorpusAsk, string | false | undefined][]).filter((pair): pair is [keyof CorpusAsk, string] =>
    Boolean(pair[1]));
  const drop = (field: keyof CorpusAsk) => {
    if (field === "q") setWords("");
    narrow(field, CORPUS_ANY[field]);
  };

  return (
    <>
      <h2>Corpus</h2>
      <p className="hint">
        Every job the platform has collected, shared by all accounts. Search the title, company or place, or paste
        a job&apos;s number or link.
      </p>

      <div className="admin-filters">
        <form className="search" onSubmit={(event) => { event.preventDefault(); narrow("q", words.trim()); }}>
          <input type="search" value={words} placeholder="Words, a job's number or its link"
                 aria-label="Search the corpus" onChange={(event) => setWords(event.target.value)} />
          <button type="submit">Search</button>
        </form>
        <div className="filter-grid">
          <label className={ask.days !== CORPUS_ANY.days ? "on" : undefined}>
            Found
            <select value={ask.days} onChange={(event) => narrow("days", event.target.value)}>
              {FOUND_WITHIN.map(([days, name]) => <option key={days} value={days}>{name}</option>)}
            </select>
          </label>
          <label className={ask.source ? "on" : undefined}>
            Source
            <select value={ask.source} onChange={(event) => narrow("source", event.target.value)}>
              <option value="">Any</option>
              {(page?.sources ?? []).map((row) => (
                <option key={row.source} value={row.source}>{row.source} ({row.count.toLocaleString()})</option>
              ))}
            </select>
          </label>
          <label className={ask.place ? "on" : undefined}>
            Country
            <select value={ask.place} onChange={(event) => narrow("place", event.target.value)}>
              <option value="">Any</option>
              {(page?.places ?? []).map((place) => <option key={place.slug} value={place.slug}>{place.name}</option>)}
              <option value="none">No country found</option>
            </select>
          </label>
          <label className={ask.workplace ? "on" : undefined}>
            Way of working
            <select value={ask.workplace} onChange={(event) => narrow("workplace", event.target.value)}>
              <option value="">Any</option>
              {WORKPLACES.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <label className={ask.text ? "on" : undefined}>
            Text
            <select value={ask.text} onChange={(event) => narrow("text", event.target.value)}>
              <option value="">Any</option>
              {TEXT_STATES.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
        </div>
        {on.length ? (
          <div className="filters-on">
            {on.map(([field, name]) => (
              <button key={field} type="button" className="chip on" aria-label={`Take off: ${name}`}
                      onClick={() => drop(field)}>
                {name} <span className="chip-x" aria-hidden="true">×</span>
              </button>
            ))}
            <button type="button" className="chip clear" onClick={() => { setWords(""); setAsk(CORPUS_ANY); }}>
              Clear all
            </button>
          </div>
        ) : null}
      </div>

      {failed ? <p className="error">Could not read the corpus.</p> : null}

      {page ? (
        <div style={busy ? { opacity: 0.6 } : undefined}>
          <p className="facts">
            {page.slow
              ? "This search read for a few seconds and stopped. Pick a source or a shorter time, and it is quick."
              : `${page.total.toLocaleString()}${page.capped ? "+" : ""} jobs ${within}${narrowed ? ", as narrowed" : ""}.`}
          </p>
          <div className="table-scroll">
            <table className="history">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Company</th>
                  <th>Where</th>
                  <th>Source</th>
                  <th>Found</th>
                  <th>Posted</th>
                  {/* A job without its text has no words to match, so it reaches nobody. */}
                  <th>Text</th>
                </tr>
              </thead>
              <tbody>
                {page.jobs.map((job) => (
                  <tr key={job.id}>
                    <td><a href={job.url} target="_blank" rel="noopener noreferrer">{job.title}</a></td>
                    <td>{job.company ?? "—"}</td>
                    <td>
                      {[job.is_remote || job.workplace === "remote" ? "Remote" : job.location, job.country]
                        .filter(Boolean).join(" · ") || "—"}
                    </td>
                    <td>{job.source ?? "—"}</td>
                    <td title={`Job ${job.id}`}>
                      {job.first_seen_at ? new Date(job.first_seen_at).toLocaleString([], {
                        day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—"}
                    </td>
                    <td>{job.posted_at ? new Date(job.posted_at).toLocaleDateString() : "—"}</td>
                    <td style={{ color: TEXT_WORDS[job.text]?.[1] }}>{TEXT_WORDS[job.text]?.[0] ?? job.text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {page.offset > 0 || page.jobs.length === page.page_size ? (
            <div className="row" style={{ marginTop: "0.8rem" }}>
              <button className="secondary" disabled={page.offset === 0}
                      onClick={() => void load(ask, Math.max(page.offset - page.page_size, 0))}>
                Previous
              </button>
              <button className="secondary"
                      disabled={page.jobs.length < page.page_size || (!page.capped && page.offset + page.page_size >= page.total)}
                      onClick={() => void load(ask, page.offset + page.page_size)}>
                Next
              </button>
            </div>
          ) : null}
        </div>
      ) : failed ? null : <p className="muted">Loading…</p>}
    </>
  );
}


/** Where the time goes, one row per zone the posting crosses. */

/** Where the jobs are, right now, streamed rather than asked for. */
function PipelineTab() {
  const [report, setReport] = useState<PipelineReport | null>(null);
  const [connected, setConnected] = useState(false);
  // The previous frame, so a count that moved can say so.
  const previous = useRef<Record<string, number | null>>({});
  // Not in the live frame: it reads the day's jobs, and a board going quiet shows inside a minute.
  const [sources, setSources] = useState<SourceFound[] | null>(null);
  // What the last of Text read's two buttons did, said under them.
  const [unstuck, setUnstuck] = useState<string | null>(null);
  const unstick = useAction(async (action: "read-next" | "give-up") => {
    const body = await api.post<Schema<"Moved">>(`/admin/pipeline/text/${action}`, {});
    setUnstuck(action === "read-next" ? `${body.moved.toLocaleString()} will be read next.`
      : `${body.moved.toLocaleString()} given up on.`);
  });

  useEffect(() => {
    const read = () =>
      api.get<Schema<"SourcesFound">>("/admin/pipeline/sources")
        .then((body) => setSources(body.sources))
        .catch(() => undefined);
    void read();
    const every = window.setInterval(() => { if (document.visibilityState === "visible") void read(); }, 60_000);
    return () => window.clearInterval(every);
  }, []);

  // Open only while the tab is looked at: the server counts every frame, once a second, for as long as the
  // stream is held, and it was held for as long as the tab existed.
  useEffect(() => {
    let source: EventSource | null = null;
    const open = () => {
      const stream = new EventSource("/admin/pipeline/stream");
      source = stream;
      stream.onmessage = (event) => {
        const data = JSON.parse(event.data) as PipelineReport & { error?: string };
        if (data.error) return; // one bad frame; the next is a second away
        setReport((was) => {
          if (was) {
            previous.current = Object.fromEntries(was.stages.map((s) => [s.key, s.waiting]));
          }
          return data;
        });
        setConnected(true);
      };
      stream.onerror = () => {
        setConnected(false);
        // `EventSource` reconnects by itself, except when the server refuses it: the stream ends every five
        // minutes, and a session's fifteen can run out before the next one opens. Any read through `request`
        // renews the session; then it is opened again.
        if (stream.readyState !== EventSource.CLOSED || source !== stream) return;
        source = null;
        void api.get("/admin/pipeline/sources").then(watch).catch(() => undefined);
      };
    };
    const watch = () => {
      if (document.visibilityState === "visible") {
        if (!source) open();
      } else {
        source?.close();
        source = null;
        setConnected(false);
      }
    };
    watch();
    document.addEventListener("visibilitychange", watch);
    return () => {
      document.removeEventListener("visibilitychange", watch);
      source?.close();
      source = null;
    };
  }, []);

  if (!report) return <p className="muted">Opening the live pipeline…</p>;

  const busiest = Math.max(1, ...report.stages.map((s) => s.waiting ?? 0));
  const lanes = report.lanes.filter((lane) => lane.ready || lane.running || lane.dead);
  // Same filter, same reason: an account whose only rows are `done` is not something to look at.
  // Dead first, because that is the row somebody has to act on.
  const accounts = (report.lane_accounts ?? [])
    .filter((row) => row.ready || row.running || row.dead)
    .sort((a, b) => b.dead - a.dead || a.lane.localeCompare(b.lane));

  return (
    <>
      <h2>
        Where the jobs are
        <span className={`pulse ${connected ? "on" : "off"}`}
              title={connected ? "live" : "reconnecting"} />
      </h2>
      {/* Folded: read once, then in the way (owner, 2026-11-06). */}
      <details className="fold-plain">
        <summary>How to read this</summary>
        <p className="hint" style={{ maxWidth: "62ch" }}>
          One row per step, in the order a job goes through them, updating every second.{" "}
          <strong>Waiting</strong> is how many sit at that step now; the next number is how many went
          through it in the last {report.window_hours} hours. A step turns amber, then red, when the job
          waiting longest has waited past its limits, the same ones the Latency tab judges by. A job too
          old for anybody&apos;s Jobs page waits nowhere: it leaves the queue, and is counted as too old.
        </p>
      </details>

      <div className="pipeline">
        {report.stages.map((stage) => {
          const was = previous.current[stage.key];
          // Only a change worth seeing.
          const moved =
            was !== undefined && was !== null && stage.waiting !== null ? stage.waiting - was : 0;
          return (
            <div key={stage.key} className={`pipeline-row ${stage.verdict}`}>
              <div className="pipeline-head">
                <details className="fold-plain">
                  <summary><strong>{stage.label}</strong></summary>
                  <span className="small muted">{stage.what}</span>
                </details>
                {stage.slow_after_min !== null ? (
                  <span className="small muted">
                    Fine under {minutes(stage.slow_after_min)}, slow to {minutes(stage.too_long_after_min)},
                    too long past it.
                  </span>
                ) : null}
                {stage.missed ? (
                  <span className="small behind">
                    {stage.missed.toLocaleString()} too old before their text was read, in{" "}
                    {report.window_hours}h: dropped, not waiting.
                  </span>
                ) : null}
                {stage.note ? <span className="small muted">{stage.note}</span> : null}
                {/* Read newest first, a job that waited can wait its whole shelf life (owner, 2026-12-02). */}
                {stage.stuck ? (
                  <span className="small behind">
                    {stage.stuck.toLocaleString()} waiting longer than {minutes(stage.too_long_after_min)}:{" "}
                    <button type="button" className="secondary" disabled={unstick.busy}
                            onClick={() => void unstick.run("read-next")}>
                      Read them next
                    </button>{" "}
                    <button type="button" className="secondary" disabled={unstick.busy}
                            onClick={() => {
                              if (window.confirm(`Give up on ${stage.stuck} job(s)? They are never read, so never on `
                                + "anybody's Jobs page.")) void unstick.run("give-up");
                            }}>
                      Give up on them
                    </button>
                  </span>
                ) : null}
                {stage.key === "describe" && unstuck ? <span className="small muted">{unstuck}</span> : null}
                {stage.key === "describe" ? <Error>{unstick.error}</Error> : null}
              </div>
              <div className="pipeline-bar-wrap">
                {/* Width is relative to the busiest stage. */}
                <div className="pipeline-bar"
                     style={{ width: `${Math.round(((stage.waiting ?? 0) / busiest) * 100)}%` }} />
              </div>
              <div className="pipeline-numbers">
                <span className={`pipeline-waiting${moved ? (moved < 0 ? " fell" : " rose") : ""}`}>
                  {stage.waiting === null ? "—" : stage.waiting.toLocaleString()}
                </span>
                <span className="small muted">
                  waiting
                  {moved ? <em className="delta">{moved > 0 ? `+${moved}` : moved}</em> : null}
                </span>
                <span className="pipeline-entered">
                  {stage.entered === null ? "—" : stage.entered.toLocaleString()}
                </span>
                <span className="small muted">in {report.window_hours}h</span>
                <span className="small muted">
                  {stage.oldest_min === null ? "—" : `oldest ${minutes(stage.oldest_min)}`}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      <h3 style={{ marginTop: "1.6rem" }}>Where they come from, last 24 hours</h3>
      {sources === null ? (
        <p className="muted">Counting…</p>
      ) : (
        <div className="table-scroll">
          <table className="source-found">
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col" className="num">Found</th>
                <th scope="col" className="num">With text</th>
                <th scope="col" className="num">Waiting for text</th>
                <th scope="col">Newest</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((row) => (
                <tr key={row.source}>
                  <td><strong>{row.source}</strong></td>
                  <td className="num">{row.found ? row.found.toLocaleString() : <span className="behind">nothing</span>}</td>
                  <td className="num">{row.found ? `${row.with_text.toLocaleString()} (${Math.round((100 * row.with_text) / row.found)}%)` : "—"}</td>
                  <td className="num">{row.waiting ? row.waiting.toLocaleString() : "—"}</td>
                  <td>{row.newest ? `${minutes((Date.now() - new Date(row.newest).getTime()) / 60_000)} ago` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* The stages say where postings are; this says whether anything is turning the handle. */}
      <h3 style={{ marginTop: "1.6rem" }}>The queue, right now</h3>
      {lanes.length === 0 ? (
        <p className="hint">Every lane is idle. Between ticks that is the normal state.</p>
      ) : (
        <div className="lanes">
          {lanes.map((lane) => (
            <div key={lane.lane} className={`lane-chip${lane.dead ? " down" : ""}`}>
              <strong>{lane.lane}</strong>
              {lane.running ? <span className="lane-running">{lane.running} running</span> : null}
              {lane.ready ? <span className="lane-ready">{lane.ready} queued</span> : null}
              {lane.dead ? <span className="lane-dead">{lane.dead} dead</span> : null}
            </div>
          ))}
        </div>
      )}

      {/* Whose work it is. A lane is per-account, so "2 dead" is either one account in a broken
          state or two unrelated problems, and the chips above cannot tell you which. Finding out
          used to mean a psql session against production. */}
      <h3 style={{ marginTop: "1.6rem" }}>Who it is running for</h3>
      {accounts.length === 0 ? (
        <p className="hint">
          No account has work in a lane right now. Nothing queued, nothing running, nothing dead.
        </p>
      ) : (
        <div className="table-scroll"><table>
          <thead>
            <tr>
              <th>Lane</th>
              <th>Account</th>
              <th>Running</th>
              <th>Queued</th>
              <th>Dead</th>
              <th>Done ({report.window_hours}h)</th>
            </tr>
          </thead>
          <tbody>
            {accounts.map((row) => (
              <tr key={`${row.lane}:${row.user_id}`}>
                <td><strong>{row.lane}</strong></td>
                <td>
                  <a href={`/admin/users/${row.user_id}`}>{row.email}</a>
                  {/* The error is the whole reason to look, so it is not behind a click. */}
                  {row.last_error ? <div className="hint">{row.last_error}</div> : null}
                </td>
                <td>{row.running || "—"}</td>
                <td>{row.ready || "—"}</td>
                <td>{row.dead ? <span className="lane-dead">{row.dead}</span> : "—"}</td>
                <td>{row.done || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </>
  );
}

/** The latency tab as it opens: the last 24 hours. */
const LATENCY_FIRST = "/admin/latency?hours=24";

function LatencyTab() {
  const [hours, setHours] = useState(24);
  const [report, setReport] = useState<LatencyReport | null>(() => peek<LatencyReport>(LATENCY_FIRST));
  // One row open at a time.
  const [open, setOpen] = useState<string | null>(null);
  // Kept per stage after the first fetch.
  const [details, setDetails] = useState<Record<string, StageDetail>>({});
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    const path = `/admin/latency?hours=${hours}`;
    // Last time's numbers for this window at once, if there are any; the fresh ones behind them.
    setReport(peek<LatencyReport>(path));
    setDetails({});
    setOpen(null);
    // Drawn only while this window is still the one picked: 7 days' answer landed over 24 hours'.
    let picked = true;
    void api
      .get<LatencyReport>(path)
      .then((body) => {
        keep(path, body);
        if (picked) setReport(body);
      })
      .catch(() => setFailed("Could not read the pipeline timings."));
    return () => {
      picked = false;
    };
  }, [hours]);

  const toggle = (key: string) => {
    if (open === key) {
      setOpen(null);
      return;
    }
    setOpen(key);
    if (details[key]) return;
    void api
      .get<StageDetail>(`/admin/latency/${key}?hours=${hours}`)
      .then((detail) => setDetails((held) => ({ ...held, [key]: detail })))
      .catch(() => setFailed("Could not read that stage."));
  };

  return (
    <>
      <h2 style={{ marginTop: 0 }}>Where the time goes</h2>
      <p className="hint">
        A job arrives as a line in a list and leaves as an alert. Every row below is one step in
        between, the same steps as the Pipeline tab, judged on the slowest tenth (p90) against the limits
        beside it. Open a row for what that step is waiting on.
      </p>

      <div className="row" style={{ margin: "1rem 0", alignItems: "center" }}>
        <span className="small muted">Window</span>
        {([[6, "6 hours"], [24, "24 hours"], [168, "7 days"]] as [number, string][]).map(
          ([value, label]) => (
            <button
              key={value}
              type="button"
              className={hours === value ? "chip on" : "chip"}
              onClick={() => setHours(value)}
            >
              {label}
            </button>
          ))}
      </div>

      {failed ? <p className="error">{failed}</p> : null}
      {!report && !failed ? <p className="facts">Measuring…</p> : null}

      {report ? (
        <div className="table-scroll">
          <table className="history stages">
            <thead>
              <tr>
                <th />
                <th>Stage</th>
                <th className="num">Median</th>
                <th className="num">p90</th>
                <th className="num">p99</th>
                {/* A stage with a healthy p90 and a forty-minute tail has something worth looking at. */}
                <th className="num">Worst</th>
                <th className="num">Volume</th>
                <th>Fine · slow · too long</th>
                <th>Verdict</th>
              </tr>
            </thead>
            <tbody>
              {report.stages.map((stage) => {
                const isOpen = open === stage.key;
                return (
                  <Fragment key={stage.key}>
                    <tr
                      className={`row-link${stage.key === "found_to_delivered" ? " on" : ""}`}
                      onClick={() => toggle(stage.key)}
                      aria-expanded={isOpen}
                    >
                      <td className="caret">
                        <Caret open={isOpen} />
                      </td>
                      <td>
                        {stage.label}
                        <span className="job-sub"> · {stage.zone}</span>
                      </td>
                      <td className="num">{minutes(stage.p50)}</td>
                      <td className="num">{minutes(stage.p90)}</td>
                      <td className="num">{minutes(stage.p99)}</td>
                      <td className="num">{minutes(stage.worst)}</td>
                      <td className="num">{stage.samples.toLocaleString()}</td>
                      <td className="small muted">
                        {stage.amber_after_min === null
                          ? "not judged"
                          : `under ${minutes(stage.amber_after_min)} · to ${minutes(stage.red_after_min)} · past it`}
                      </td>
                      <td>
                        <span className={`verdict ${stage.verdict}`}>{verdictWord(stage)}</span>
                      </td>
                    </tr>
                    {isOpen ? (
                      <tr className="drill">
                        <td colSpan={9}>
                          <StageDrill stage={stage} detail={details[stage.key]} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}


      {/* "Not enough data" is a real answer, not a failure. */}
      <p className="hint" style={{ marginTop: "0.9rem" }}>
        Every row is judged on its p90, not its median — half the jobs arriving promptly is not the
        claim this product makes, and a median hides exactly the tail somebody loses a role in. A
        row with too few completed examples says so rather than showing a colour.
      </p>
    </>
  );
}

/** The zone, expanded: waiting versus running, what is queued behind it, and the last day's shape. */
function StageDrill({ stage, detail }: { stage: StageRow; detail: StageDetail | undefined }) {
  if (!detail) return <p className="facts">Reading this stage…</p>;

  return (
    <div className="drill-body">
      <p className="drill-what">{stage.what}</p>
      {stage.caveat ? <p className="hint drill-caveat">{stage.caveat}</p> : null}

      <div className="stat-row">
        {/* Waiting and running are two different failures. */}
        {detail.lane ? (
          <>
            <Tile
              label="Waiting for a worker"
              value={seconds(detail.lane.wait_p90)}
              sub={`p90 · median ${seconds(detail.lane.wait_p50)}`}
              note="Long here means too few workers, or a lane stuck behind a long job."
            />
            <Tile
              label="Doing the work"
              value={seconds(detail.lane.run_p90)}
              sub={`p90 · worst ${seconds(detail.lane.run_max)}`}
              note="Long here means the work itself got slower, which is a different fix."
            />
          </>
        ) : null}
        {detail.lane_name && !detail.lane ? (
          <Tile
            label={`${detail.lane_name} lane`}
            value="—"
            sub="nothing completed"
            note="No job in this lane finished inside the window."
          />
        ) : null}
        {detail.backlog ? (
          <Tile
            label="Queued at this door"
            value={detail.backlog.waiting.toLocaleString()}
            sub={
              detail.backlog.oldest_min !== null
                ? `oldest waiting ${minutes(detail.backlog.oldest_min)}`
                : "nothing waiting"
            }
            note="The percentiles describe what got through. This is what has not."
          />
        ) : null}
        <Tile
          label="Completed in window"
          value={stage.samples.toLocaleString()}
          sub={`last ${detail.window_hours} hours`}
          note={stage.judged
            ? `Amber over ${stage.amber_after_min}m, red over ${stage.red_after_min}m.`
            : "Reported without a verdict."}
        />
      </div>

      <h3 style={{ marginTop: "1.4rem" }}>Hour by hour</h3>
      <StageSeries series={detail.series} amber={stage.amber_after_min}
                   red={stage.red_after_min} />

      {detail.reasoning ? (
        <p className="hint drill-why">
          <strong>Why that threshold. </strong>
          {detail.reasoning}
        </p>
      ) : null}
    </div>
  );
}

/** One number with the sentence that says what to do about it. */
function Tile({ label, value, sub, note }: {
  label: string;
  value: string;
  sub: string;
  note: string;
}) {
  return (
    <div className="stat-tile">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      <span className="stat-sub">{sub}</span>
      <span className="stat-note">{note}</span>
    </div>
  );
}

/** The stage's p90 per hour, against its own thresholds. */
function StageSeries({ series, amber, red }: {
  series: SeriesPoint[];
  amber: number | null;
  red: number | null;
}) {
  const first = series[0];
  if (!first) {
    return <p className="facts">Nothing completed this stage in the window.</p>;
  }
  const last = series[series.length - 1] ?? first;

  const width = 720;
  const height = 132;
  const padTop = 10;
  const padBottom = 20;
  const padRight = 58; // Room for the threshold labels, which sit outside the plot.
  const plotWidth = width - padRight;
  const plotHeight = height - padTop - padBottom;

  const peak = Math.max(...series.map((point) => point.p90 ?? 0), red ?? 0, amber ?? 0, 1);
  // Headroom, so the tallest bar and a threshold sitting near it are not touching the frame.
  const ceiling = peak * 1.15;
  const y = (value: number) => padTop + plotHeight - (value / ceiling) * plotHeight;

  const gap = 2;
  const barWidth = Math.max((plotWidth - gap * (series.length - 1)) / series.length, 1.5);
  const tallest = series.reduce<SeriesPoint>(
    (best, point) => ((point.p90 ?? 0) > (best.p90 ?? 0) ? point : best), first);

  return (
    <svg className="spark" viewBox={`0 0 ${width} ${height}`} role="img"
         aria-label="Stage p90 by hour, in minutes">
      {/* The baseline, and nothing else. A grid behind eighteen thin bars is furniture. */}
      <line x1="0" y1={padTop + plotHeight} x2={plotWidth} y2={padTop + plotHeight}
            stroke="var(--faint)" strokeWidth="1" />

      {[["amber", amber, "#d08a34"], ["red", red, "#d4574e"]].map(([name, value, colour]) => {
        const level = value as number | null;
        if (level === null || level > ceiling) return null;
        return (
          <g key={name as string}>
            <line x1="0" y1={y(level)} x2={plotWidth} y2={y(level)}
                  stroke={colour as string} strokeWidth="1" strokeDasharray="3 4" opacity="0.7" />
            <text x={plotWidth + 6} y={y(level) + 3.5} className="spark-label"
                  fill={colour as string}>
              {name === "amber" ? "amber" : "red"} {level}m
            </text>
          </g>
        );
      })}

      {series.map((point, index) => {
        const value = point.p90 ?? 0;
        const x = index * (barWidth + gap);
        const top = y(value);
        const barHeight = padTop + plotHeight - top;
        return (
          <path key={point.at} d={bar(x, top, barWidth, barHeight, 4)} fill="var(--dim)">
            {/* The hover layer an SVG chart owes the reader. */}
            <title>
              {hourLabel(point.at)} · p90 {minutes(point.p90)} · median {minutes(point.p50)} ·{" "}
              {point.samples.toLocaleString()} jobs
            </title>
          </path>
        );
      })}

      {/* One direct label, on the worst hour. */}
      {tallest.p90 ? (
        <text
          x={Math.min(series.indexOf(tallest) * (barWidth + gap) + barWidth / 2, plotWidth - 24)}
          y={y(tallest.p90) - 5}
          className="spark-peak"
          textAnchor="middle"
        >
          {minutes(tallest.p90)}
        </text>
      ) : null}

      <text x="0" y={height - 6} className="spark-label">{hourLabel(first.at)}</text>
      {series.length > 1 ? (
        <text x={plotWidth} y={height - 6} className="spark-label" textAnchor="end">
          {hourLabel(last.at)}
        </text>
      ) : null}
    </svg>
  );
}

/** A bar with its top corners rounded and its base square on the axis. */
function bar(x: number, y: number, width: number, height: number, radius: number): string {
  const r = Math.min(radius, width / 2, Math.max(height, 0));
  const base = y + Math.max(height, 0);
  return `M${x},${base} L${x},${y + r} Q${x},${y} ${x + r},${y} `
       + `L${x + width - r},${y} Q${x + width},${y} ${x + width},${y + r} `
       + `L${x + width},${base} Z`;
}

/** The disclosure arrow. */
function Caret({ open }: { open: boolean }) {
  return (
    <span className={open ? "caret-icon open" : "caret-icon"} aria-hidden="true">›</span>
  );
}

/** Minutes, in the unit a person would say them in. */
function minutes(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value < 1) return "<1m";
  if (value < 90) return `${Math.round(value)}m`;
  const whole = Math.floor(value / 60);
  const rest = Math.round(value % 60);
  return rest ? `${whole}h ${rest}m` : `${whole}h`;
}

/** Lane timings arrive in seconds — the work inside a lane is sub-minute when it is healthy. */
function seconds(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value < 1) return "<1s";
  if (value < 90) return `${Math.round(value)}s`;
  return minutes(value / 60);
}

/** Bytes as gigabytes, to one decimal below ten. */
function gigabytes(bytes: number): string {
  const value = bytes / 1e9;
  return `${value < 10 ? value.toFixed(1) : Math.round(value).toLocaleString()} GB`;
}

function hourLabel(at: string): string {
  return new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Colour is never the only signal, so every pill carries its word. */
function verdictWord(stage: StageRow): string {
  if (!stage.judged) return "reported, not judged";
  if (stage.verdict === "ok") return "healthy";
  if (stage.verdict === "warn") return `slow, over ${stage.amber_after_min}m`;
  if (stage.verdict === "down") return `too slow, over ${stage.red_after_min}m`;
  return "not enough data";
}

/** The result ceiling for one source, or nothing where the source has no such control. */
function Results({ source, save }: {
  source: Source;
  save: { busy: boolean; run: (name: string, value: number) => Promise<unknown> };
}) {
  if (source.results_per_query === null) {
    return <span className="small muted">—</span>;
  }
  return (
    <select
      value={source.results_per_query}
      disabled={save.busy}
      aria-label={`${source.name} results per query`}
      onChange={(event) => void save.run(source.name, Number(event.target.value))}
    >
      {choices([20, 30, 40, 50, 100, 200], source.results_per_query).map((n) => (
        <option key={n} value={n}>{n}</option>
      ))}
    </select>
  );
}

/** A select's choices with the value in force among them. A source's own default or a value saved elsewhere was
 * missing from them, so Admin showed something the harvest does not read: Platsbanken's and No Fluff Jobs' 10 pages. */
function choices(fixed: number[], current: number): number[] {
  return [...new Set([...fixed, current])].sort((a, b) => a - b);
}

