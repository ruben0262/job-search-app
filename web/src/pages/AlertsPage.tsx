/** Alerts (owner, 2026-11-17): named alerts, each following words, companies, places, job sites or a match score,
 * and sending what it finds to the bell, this phone, Telegram or the morning email. One main button: New alert.
 * Where an alert sends is set up inside it, and its switch is the only on and off (owner, 2026-11-19): no pause,
 * and no notifications or Telegram apart from the alerts. `/alerts?alert=<id>` is one alert's own list of what it
 * found, where its bell line and its Telegram cards go. */
import { useId, useState } from "react";

import { AlertsForMembers, PhoneSetup, TelegramSetup, usePhone, type Phone } from "../alerts";
import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { ago } from "../time";
import { toast } from "../toast";
import { go } from "../route";
import { Choose, Error, Field, Sheet, Words, useAction } from "../ui";
import { useJobList } from "./JobsPage";

type Page = Schema<"AlertsPage">;
type Alert = Schema<"AlertOut">;
type Saved = Schema<"AlertSaved">;
/** An alert as the form holds it: every field, the server's defaults filled in. */
type Draft = Required<Schema<"AlertIn">>;
type Channel = Draft["channels"][number];

/** What the page reads, as `kept.ts` keeps it. */
export const ALERTS = "/alerts";

/** A new alert: the bell and this phone, and Telegram too once it is connected, so a new one asks nobody to set
 * up a bot they did not want. */
function blank(page: Page): Draft {
  return {
    name: "", search: false, keywords: [], companies: [], places: [], sources: [], min_fit: null,
    channels: page.telegram === "connected" ? ["bell", "push", "telegram"] : ["bell", "push"], on: true,
  };
}

/** Where an alert can send, said as a person would: on the form, a hint under it, and on the card. */
const CHANNELS: [Channel, string, string, string][] = [
  ["bell", "Here on the site", "Under the bell at the top", "the site"],
  ["push", "Your phone or browser", "A notification, the moment a job matches", "your phone"],
  ["telegram", "Telegram", "Through a Telegram bot of your own", "Telegram"],
  ["email", "Morning email", "One email a day with what it found", "a morning email"],
];

export function AlertsPage({ onChanged, query }: { onChanged: () => void; query: string }) {
  const { data: page, failed, reload } = useKept<Page>(ALERTS);
  const [editing, setEditing] = useState<Alert | "new" | null>(null);
  const phone = usePhone();
  const shown = Number(new URLSearchParams(query).get("alert")) || null;

  if (!page) return failed ? <p className="error">Your alerts did not load. Refresh the page.</p>
    : <p className="muted">Loading your alerts…</p>;
  const open = page.alerts.find((alert) => alert.id === shown);
  if (open) return <Found alert={open} days={page.found_days} onChanged={onChanged} />;

  const full = page.most !== null && page.alerts.length >= page.most;
  return (
    <>
      <h1>Alerts</h1>
      <p className="lede">
        Hear about a job the moment it appears: from a company you follow, in a city you want, or anything that
        matches your words.
      </p>
      {!page.can ? <AlertsForMembers /> : (
        <>
          <button type="button" className="main" disabled={full} onClick={() => setEditing("new")}>New alert</button>
          {full ? <p className="small muted">You have {page.most} alerts, the most you can have. Delete one to make another.</p>
            : null}
          <ul className="alert-list">
            {page.alerts.map((alert) => (
              <AlertCard key={alert.id} alert={alert} page={page} phone={phone} onEdit={() => setEditing(alert)}
                         onChanged={reload} />
            ))}
          </ul>
        </>
      )}
      {editing ? (
        <AlertForm page={page} alert={editing === "new" ? null : editing} phone={phone} onChanged={reload}
                   onClose={() => setEditing(null)}
                   onSaved={(saved) => {
                     setEditing(null);
                     toast({ text: wouldHaveFound(saved, page.found_days) });
                     void reload();
                     onChanged();
                   }}
                   onDeleted={() => {
                     setEditing(null);
                     void reload();
                   }} />
      ) : null}
    </>
  );
}

/** One alert: what it follows, where it sends, what it found lately, and its switch: the only on and off. A place
 * it sends to that is not set up is said on it with the button that sets it up, since nothing would arrive there
 * and nothing else would say. Deleting it is inside Change, away from the buttons tapped every day. */
function AlertCard({ alert, page, phone, onEdit, onChanged }: {
  alert: Alert; page: Page; phone: Phone; onEdit: () => void; onChanged: () => void;
}) {
  // Flipped the moment it is tapped, and back if the server says no: a switch that waits for an answer looks
  // dead.
  const [on, setOn] = useState(alert.on);
  const flip = useAction(async (next: boolean) => {
    setOn(next);
    // Switched on, an alert that sends to the phone asks this one, in the tap a browser requires. No is no
    // reason to keep it off: it still reaches the bell and anywhere else it sends.
    if (next && alert.channels.includes("push")) await phone.allow();
    try {
      await api.put(`/alerts/${alert.id}`, { ...draftOf(alert), on: next });
    } catch (error) {
      setOn(!next);
      throw error;
    }
    onChanged();
  });
  const allow = useAction(async () => {
    await phone.allow();
    onChanged();
  });
  const sends = CHANNELS.filter(([way]) => alert.channels.includes(way)).map(([, , , said]) => said);
  const telegram = alert.channels.includes("telegram") && page.telegram !== "connected";
  const noPhone = alert.channels.includes("push") && !page.phones;
  return (
    <li className={`card alert-card${on ? "" : " off"}`}>
      <div className="alert-head">
        <strong className="alert-name">{alert.name}</strong>
        {/* When the alerts last looked is under a pointer held on the switch: a "Live" mark could not say they had
            stopped, and was left out (owner, 2026-12-05). */}
        <label className="switch" title={on && page.checked_at ? `Checked for new jobs ${ago(page.checked_at)}` : undefined}>
          <input type="checkbox" role="switch" checked={on} aria-label={`${alert.name} on`}
                 onChange={(event) => void flip.run(event.target.checked)} />
          {on ? "On" : "Off"}
        </label>
      </div>
      <p className="small">{follows(alert, page)}</p>
      <p className="small muted">
        {alert.found ? `${alert.found} found in the last ${page.found_days} days` : "Nothing found yet"}
        {sends.length ? ` · Sends to ${sends.join(", ")}` : " · Sends nowhere"}
      </p>
      {telegram ? (
        <div className="unset">
          <p className="small">
            {page.telegram === "broken" ? "Telegram stopped taking messages." : "Telegram is not connected yet."}
          </p>
          <button type="button" className="small" onClick={onEdit}>
            {page.telegram === "broken" ? "Fix Telegram" : "Connect Telegram"}
          </button>
        </div>
      ) : null}
      {noPhone ? (
        <div className="unset">
          <p className="small">
            No phone gets these yet.{phone.state === "off" ? "" : " Open this alert on your phone and save it."}
          </p>
          {phone.state === "off" ? (
            <button type="button" className="small" disabled={allow.busy} onClick={() => void allow.run()}>
              Turn on for this phone
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="row">
        <button type="button" className="secondary small" onClick={() => go(`/alerts?alert=${alert.id}`)}>
          See what it found
        </button>
        <button type="button" className="secondary small" onClick={onEdit}>Change</button>
      </div>
      <Error>{flip.error ?? allow.error}</Error>
    </li>
  );
}

/** What an alert follows, in one line: "Your Jobs list · LEGO · Denmark, Berlin · score 7+". */
function follows(alert: Alert, page: Page): string {
  const label = (options: Page["places"], values: string[]) =>
    values.map((value) => options.find((option) => option.value === value)?.label ?? value).join(", ");
  return [
    alert.search ? "Your Jobs list" : "",
    alert.keywords.join(", "),
    alert.companies.join(", "),
    label(page.places, alert.places),
    label(page.sources, alert.sources),
    alert.min_fit ? `match score ${alert.min_fit}+` : "",
  ].filter(Boolean).join(" · ");
}

/** What an alert would have found lately, said as it is saved: one that finds nothing is seen to then, not after
 * days of silence. */
function wouldHaveFound(saved: Saved, days: number): string {
  const count = saved.would_have_found;
  return count ? `“${saved.name}” would have found ${count} job${count === 1 ? "" : "s"} in the last ${days} days.`
    : `“${saved.name}” would have found nothing in the last ${days} days. Fewer words, companies or places find `
      + "more.";
}

function draftOf(alert: Alert): Draft {
  const { name, search, keywords, companies, places, sources, min_fit, channels, on } = alert;
  return { name, search, keywords, companies, places, sources, min_fit, channels, on };
}

/** Making or changing an alert, in a sheet: a name, what to look for, where, and where to send it, with what each
 * place needs set up shown under it once it is ticked. Saved sending to the phone, it asks this one first, in the
 * tap. The job sites are folded behind one switch, as most alerts want every site. Save, and changing one Delete,
 * stay in the sheet's foot, in sight however far down the form is scrolled. */
function AlertForm({ page, alert, phone, onChanged, onClose, onSaved, onDeleted }: {
  page: Page; alert: Alert | null; phone: Phone; onChanged: () => void; onClose: () => void;
  onSaved: (saved: Saved) => void; onDeleted: () => void;
}) {
  const formId = useId();
  const [draft, setDraft] = useState<Draft>(() => (alert ? draftOf(alert) : blank(page)));
  const [someSites, setSomeSites] = useState(() => draft.sources.length > 0);
  const remove = useAction(async () => {
    await api.del(`/alerts/${alert!.id}`);
    onDeleted();
  });
  const set = (change: Partial<Draft>) => setDraft((now) => ({ ...now, ...change }));
  const save = useAction(async () => {
    if (draft.on && draft.channels.includes("push")) await phone.allow();
    onSaved(await (alert ? api.put<Saved>(`/alerts/${alert.id}`, draft) : api.post<Saved>(ALERTS, draft)));
  });
  const toggle = <T,>(values: T[], value: T) =>
    values.includes(value) ? values.filter((each) => each !== value) : [...values, value];

  return (
    <Sheet title={alert ? `Change “${alert.name}”` : "New alert"} onClose={onClose} foot={(
      <>
        {alert ? (
          <button type="button" className="danger" disabled={remove.busy} onClick={() => void remove.run()}>
            {remove.busy ? "Deleting…" : "Delete this alert"}
          </button>
        ) : null}
        <button type="submit" form={formId} disabled={save.busy || !draft.name.trim()}>
          {save.busy ? "Saving…" : alert ? "Save" : "Make this alert"}
        </button>
      </>
    )}>
      <form id={formId} className="alert-form" onSubmit={(event) => { event.preventDefault(); void save.run(); }}>
        <Field label="Name" hint="So you know which alert sent a job.">
          <input value={draft.name} maxLength={60} placeholder="LEGO in Denmark" required
                 onChange={(event) => set({ name: event.target.value })} />
        </Field>
        <label className="pick">
          <input type="checkbox" checked={draft.search} onChange={(event) => set({ search: event.target.checked })} />
          <span>Only jobs on my Jobs list<span className="pick-hint">Your words from My search must match too.</span></span>
        </label>
        <Words tone="green" label="Words" hint="Any of these in the job's title or text." values={draft.keywords}
               onChange={(keywords) => set({ keywords })} />
        <Words tone="plain" label="Companies" hint="Jobs from any of these employers." placeholder="Type a company"
               values={draft.companies} onChange={(companies) => set({ companies })} />
        <Choose label="Places" hint="Countries or cities. None: anywhere." options={page.places}
                placeholder="Type a place" values={draft.places} onChange={(places) => set({ places })} />
        <label className="pick">
          <input type="checkbox" role="switch" checked={someSites} onChange={(event) => {
            setSomeSites(event.target.checked);
            if (!event.target.checked) set({ sources: [] });
          }} />
          <span>Only some job sites<span className="pick-hint">Off: every site.</span></span>
        </label>
        {someSites ? (
          <div className="toggles" role="group" aria-label="Job sites">
            {page.sources.map((source) => (
              <button key={source.value} type="button" className="toggle"
                      aria-pressed={draft.sources.includes(source.value)}
                      onClick={() => set({ sources: toggle(draft.sources, source.value) })}>
                {source.label}
              </button>
            ))}
          </div>
        ) : null}
        <Field label="Match score" hint={page.scores ? "How well a job fits your CV, 1 to 10."
          : "Upload your CV in My documents to use this."}>
          <select value={draft.min_fit ?? ""} disabled={!page.scores && !draft.min_fit}
                  onChange={(event) => set({ min_fit: event.target.value ? Number(event.target.value) : null })}>
            <option value="">Any score</option>
            {[5, 6, 7, 8, 9].map((score) => <option key={score} value={score}>{score} or more</option>)}
          </select>
        </Field>
        <fieldset className="picker">
          <legend>Send new jobs to</legend>
          {CHANNELS.map(([way, label, hint]) => (
            <div key={way}>
              <label className="pick">
                <input type="checkbox" checked={draft.channels.includes(way)}
                       onChange={() => set({ channels: toggle(draft.channels, way) })} />
                <span>{label}<span className="pick-hint">{hint}</span></span>
              </label>
              {draft.channels.includes(way) && way === "push" ? <PhoneSetup phone={phone} /> : null}
              {draft.channels.includes(way) && way === "telegram" ? <TelegramSetup onChanged={onChanged} /> : null}
            </div>
          ))}
        </fieldset>
        <Error>{save.error ?? remove.error}</Error>
      </form>
    </Sheet>
  );
}

/** One alert's own list: what it found, the latest first, each job as the Jobs page shows it. */
function Found({ alert, days, onChanged }: { alert: Alert; days: number; onChanged: () => void }) {
  const { jobs, failed, card, more } = useJobList(`/alerts/${alert.id}/jobs`, onChanged);
  return (
    <>
      <button type="button" className="back" onClick={() => go("/alerts")}>← All alerts</button>
      <h1>{alert.name}</h1>
      <p className="lede">
        {!jobs ? "Loading what it found…" : jobs.length ? `${alert.found} found in the last ${days} days, the newest first.`
          : "Nothing yet. The moment a job matches, it is here."}
      </p>
      <div className="jobs">{(jobs ?? []).map(card)}</div>
      {more}
      {failed ? <p className="error">What it found did not load. Refresh the page to try again.</p> : null}
    </>
  );
}
