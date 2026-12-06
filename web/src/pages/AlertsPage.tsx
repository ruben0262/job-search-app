/** Alerts (owner, 2026-11-17): named alerts, each following words, companies, places, job sites or a match score,
 * and sending what it finds to the bell, this phone, Telegram or the morning email. One main button: New alert.
 * Where an alert sends is set up inside it, and its switch is the only on and off (owner, 2026-11-19): no pause,
 * and no notifications or Telegram apart from the alerts. `/alerts?alert=<id>` is one alert's own list of what it
 * found, where its bell line and its Telegram cards go. */
import { useId, useState } from "react";

import { AlertsForMembers, PhoneSetup, TelegramSetup, usePhone, type Phone } from "../alerts";
import { api, type Schema } from "../api";
import { nameOf, t } from "../i18n";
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
const CHANNELS = (["bell", "push", "telegram", "email"] as const satisfies Channel[])
  .map((way) => [way, ...t.alerts.channels[way]] as const);

/** The places an alert can follow, a country in the reader's language and a town as it is called where it is. */
const placesOf = (page: Page) => page.places.map((place) => (
  place.code ? { ...place, label: nameOf("country", place.code, place.label) } : place));

export function AlertsPage({ onChanged, query }: { onChanged: () => void; query: string }) {
  const { data: page, failed, reload } = useKept<Page>(ALERTS);
  const [editing, setEditing] = useState<Alert | "new" | null>(null);
  const phone = usePhone();
  const shown = Number(new URLSearchParams(query).get("alert")) || null;

  if (!page) return failed ? <p className="error">{t.alerts.failed}</p> : <p className="muted">{t.alerts.loading}</p>;
  const open = page.alerts.find((alert) => alert.id === shown);
  if (open) return <Found alert={open} days={page.found_days} onChanged={onChanged} />;

  const full = page.most !== null && page.alerts.length >= page.most;
  return (
    <>
      <h1>{t.alerts.title}</h1>
      <p className="lede">{t.alerts.lede}</p>
      {!page.can ? <AlertsForMembers /> : (
        <>
          <button type="button" className="main" disabled={full} onClick={() => setEditing("new")}>
            {t.alerts.newAlert}
          </button>
          {full ? <p className="small muted">{t.alerts.full(page.most ?? 0)}</p> : null}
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
        <label className="switch" title={on && page.checked_at ? t.alerts.checked(ago(page.checked_at)) : undefined}>
          <input type="checkbox" role="switch" checked={on} aria-label={t.alerts.isOn(alert.name)}
                 onChange={(event) => void flip.run(event.target.checked)} />
          {on ? t.alerts.on : t.alerts.off}
        </label>
      </div>
      <p className="small">{follows(alert, page)}</p>
      <p className="small muted">
        {alert.found ? t.alerts.found(alert.found, page.found_days) : t.alerts.nothingYet}
        {sends.length ? t.alerts.sendsTo(sends.join(", ")) : t.alerts.sendsNowhere}
      </p>
      {telegram ? (
        <div className="unset">
          <p className="small">
            {page.telegram === "broken" ? t.alerts.telegramBroken : t.alerts.telegramNotConnected}
          </p>
          <button type="button" className="small" onClick={onEdit}>
            {page.telegram === "broken" ? t.alerts.fixTelegram : t.alerts.connectTelegram}
          </button>
        </div>
      ) : null}
      {noPhone ? (
        <div className="unset">
          <p className="small">{t.alerts.noPhone(phone.state === "off")}</p>
          {phone.state === "off" ? (
            <button type="button" className="small" disabled={allow.busy} onClick={() => void allow.run()}>
              {t.alerts.turnOn}
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="row">
        <button type="button" className="secondary small" onClick={() => go(`/alerts?alert=${alert.id}`)}>
          {t.alerts.seeFound}
        </button>
        <button type="button" className="secondary small" onClick={onEdit}>{t.alerts.change}</button>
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
    alert.search ? t.alerts.followsSearch : "",
    alert.keywords.join(", "),
    alert.companies.join(", "),
    label(placesOf(page), alert.places),
    label(page.sources, alert.sources),
    alert.min_fit ? t.alerts.followsScore(alert.min_fit) : "",
  ].filter(Boolean).join(" · ");
}

/** What an alert would have found lately, said as it is saved: one that finds nothing is seen to then, not after
 * days of silence. */
function wouldHaveFound(saved: Saved, days: number): string {
  return t.alerts.wouldHave(saved.name, saved.would_have_found, days);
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
    <Sheet title={alert ? t.alerts.changeTitle(alert.name) : t.alerts.newAlert} onClose={onClose} foot={(
      <>
        {alert ? (
          <button type="button" className="danger" disabled={remove.busy} onClick={() => void remove.run()}>
            {remove.busy ? t.common.deleting : t.alerts.deleteAlert}
          </button>
        ) : null}
        <button type="submit" form={formId} disabled={save.busy || !draft.name.trim()}>
          {save.busy ? t.common.saving : alert ? t.common.save : t.alerts.make}
        </button>
      </>
    )}>
      <form id={formId} className="alert-form" onSubmit={(event) => { event.preventDefault(); void save.run(); }}>
        <Field label={t.alerts.name} hint={t.alerts.nameHint}>
          <input value={draft.name} maxLength={60} placeholder={t.alerts.namePlaceholder} required
                 onChange={(event) => set({ name: event.target.value })} />
        </Field>
        <label className="pick">
          <input type="checkbox" checked={draft.search} onChange={(event) => set({ search: event.target.checked })} />
          <span>{t.alerts.onlyList}<span className="pick-hint">{t.alerts.onlyListHint}</span></span>
        </label>
        <Words tone="green" label={t.alerts.words} hint={t.alerts.wordsHint} values={draft.keywords}
               onChange={(keywords) => set({ keywords })} />
        <Words tone="plain" label={t.alerts.companies} hint={t.alerts.companiesHint} placeholder={t.alerts.typeCompany}
               values={draft.companies} onChange={(companies) => set({ companies })} />
        <Choose label={t.alerts.places} hint={t.alerts.placesHint} options={placesOf(page)}
                placeholder={t.alerts.typePlace} values={draft.places} onChange={(places) => set({ places })} />
        <label className="pick">
          <input type="checkbox" role="switch" checked={someSites} onChange={(event) => {
            setSomeSites(event.target.checked);
            if (!event.target.checked) set({ sources: [] });
          }} />
          <span>{t.alerts.someSites}<span className="pick-hint">{t.alerts.someSitesHint}</span></span>
        </label>
        {someSites ? (
          <div className="toggles" role="group" aria-label={t.finder.sites}>
            {page.sources.map((source) => (
              <button key={source.value} type="button" className="toggle"
                      aria-pressed={draft.sources.includes(source.value)}
                      onClick={() => set({ sources: toggle(draft.sources, source.value) })}>
                {source.label}
              </button>
            ))}
          </div>
        ) : null}
        <Field label={t.alerts.score} hint={page.scores ? t.alerts.scoreHint : t.alerts.scoreNeedsCv}>
          <select value={draft.min_fit ?? ""} disabled={!page.scores && !draft.min_fit}
                  onChange={(event) => set({ min_fit: event.target.value ? Number(event.target.value) : null })}>
            <option value="">{t.alerts.anyScore}</option>
            {[5, 6, 7, 8, 9].map((score) => <option key={score} value={score}>{t.alerts.orMore(score)}</option>)}
          </select>
        </Field>
        <fieldset className="picker">
          <legend>{t.alerts.sendTo}</legend>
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
      <button type="button" className="back" onClick={() => go("/alerts")}>{t.alerts.allAlerts}</button>
      <h1>{alert.name}</h1>
      <p className="lede">
        {!jobs ? t.alerts.loadingFound : jobs.length ? t.alerts.foundNewest(alert.found, days)
          : t.alerts.nothingYetHere}
      </p>
      <div className="jobs">{(jobs ?? []).map(card)}</div>
      {more}
      {failed ? <p className="error">{t.alerts.foundFailed}</p> : null}
    </>
  );
}
