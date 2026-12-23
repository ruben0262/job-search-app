/** Alerts (owner, 2026-11-17): named alerts, each sending what it finds to the bell, this phone, Telegram or the
 * morning email. An alert is the Jobs list with words of its own and the filters a Jobs page has (owner,
 * 2026-12-08: "configured the same way as the filters are on the jobs page ... the same simple design"): its
 * words and countries start as My search's and change for that alert alone, reaching beyond them if wanted
 * (owner, 2026-12-08), and the Jobs page's filters are a tap from being copied in. One main button: New alert. Where an alert sends is set up inside it, and its switch is the only on
 * and off (owner, 2026-11-19): no pause, and no notifications or Telegram apart from the alerts.
 * `/notifications?alert=<id>` is one alert's own list of what it found, where its bell line and its Telegram cards go. */
import { useEffect, useId, useState } from "react";

import { AlertsForMembers, PhoneSetup, TelegramSetup, usePhone, type Phone } from "../alerts";
import { api, type Schema } from "../api";
import { CompaniesSection, MoreFilters, type Offers, PLUS, ScoreSection, SitesSection, WhereSection, WIDE, folded,
         narrowing } from "../finder";
import { t } from "../i18n";
import { peek, useKept } from "../kept";
import { PLACES as MENU } from "../places";
import { ago } from "../time";
import { toast } from "../toast";
import { go } from "../route";
import { Error, Field, Sheet, Tips, Words, useAction } from "../ui";
import { FILTERS, useJobList } from "./JobsPage";

type Page = Schema<"AlertsPage">;
type Alert = Schema<"AlertOut">;
type Saved = Schema<"AlertSaved">;
type Filters = Schema<"JobFilters">;
/** An alert as the form holds it: every field, the server's defaults filled in. */
type Draft = Required<Schema<"AlertIn">>;
type Channel = Draft["channels"][number];

/** What the page reads, as `kept.ts` keeps it. */
export const ALERTS = "/alerts";

/** What an alert's filters offer: every country and job site with open jobs, wherever they are, and the towns
 * of the countries asked for. */
const PLACES = "/alerts/places";
const NO_OFFERS: Offers = { sources: [], continents: [], countries: [], cities: [] };

/** A new alert: My search's words and countries, no filter, and the bell and this phone, and Telegram too once
 * it is connected, so a new one asks nobody to set up a bot they did not want. */
function blank(page: Page): Draft {
  return {
    name: "", words: null, min_fit: null, ...WIDE, country: null,
    channels: page.telegram === "connected" ? ["bell", "push", "telegram"] : ["bell", "push"], on: true,
  };
}

/** An alert's picture, the menu's for Notifications, at the head of each card. */
const ALERT = MENU.find(([key]) => key === "notifications")?.[2];

/** Where an alert can send, said as a person would: on the form, a hint under it, and on the card. */
const CHANNELS = (["bell", "push", "telegram"] as const satisfies Channel[])
  .map((way) => [way, ...t.alerts.channels[way]] as const);

export function AlertsPage({ onChanged, query, jobFilters }: {
  onChanged: () => void;
  query: string;
  /** The Jobs page's filters as the account keeps them: what "Copy my Jobs page filters" copies, unless the
   * Jobs page changed them in this tab since. */
  jobFilters: Filters;
}) {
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
      <Tips tips={t.alerts.tips} />
      {!page.can ? <AlertsForMembers /> : (
        <>
          <button type="button" className="main new-alert" disabled={full} onClick={() => setEditing("new")}>
            {PLUS}{t.alerts.newAlert}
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
                   jobFilters={peek<Filters>(FILTERS) ?? jobFilters}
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

/** One alert: its name over what it follows, how many it found lately and where it sends, and its switch: the only
 * on and off. A place it sends to that is not set up is said on it with the button that sets it up, since nothing
 * would arrive there and nothing else would say. Deleting it is inside Change, away from the buttons tapped every
 * day. Its picture and its count in the purple while it is on (owner, 2026-12-12: "looks a bit dry"). */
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
        <svg className="alert-mark" viewBox="0 0 24 24" aria-hidden="true">{ALERT}</svg>
        <span className="alert-what">
          <strong className="alert-name">{alert.name}</strong>
          <span className="alert-follows">{follows(alert)}</span>
        </span>
        {/* When the alerts last looked is under a pointer held on the switch: a "Live" mark could not say they had
            stopped, and was left out (owner, 2026-12-05). */}
        <label className="switch" title={on && page.checked_at ? t.alerts.checked(ago(page.checked_at)) : undefined}>
          <input type="checkbox" role="switch" checked={on} aria-label={t.alerts.isOn(alert.name)}
                 onChange={(event) => void flip.run(event.target.checked)} />
          {on ? t.alerts.on : t.alerts.off}
        </label>
      </div>
      <p className="alert-found">
        <span className={alert.found ? "alert-count found" : "alert-count"}>
          {alert.found ? t.alerts.found(alert.found, page.found_days) : t.alerts.nothingYet}
        </span>
        <span className="alert-sends">{sends.length ? t.alerts.sendsTo(sends.join(", ")) : t.alerts.sendsNowhere}</span>
      </p>
      {telegram ? (
        <div className="unset">
          <p className="small">
            {page.telegram === "broken" ? t.alerts.telegramBroken : t.alerts.telegramNotConnected}
          </p>
          <button type="button" className="secondary small" onClick={onEdit}>
            {page.telegram === "broken" ? t.alerts.fixTelegram : t.alerts.connectTelegram}
          </button>
        </div>
      ) : null}
      {noPhone ? (
        <div className="unset">
          <p className="small">{t.alerts.noPhone(phone.state === "off")}</p>
          {phone.state === "off" ? (
            <button type="button" className="secondary small" disabled={allow.busy} onClick={() => void allow.run()}>
              {t.alerts.turnOn}
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="row">
        <button type="button" className="secondary small" onClick={() => go(`/notifications?alert=${alert.id}`)}>
          {t.alerts.seeFound}
        </button>
        <button type="button" className="secondary small" onClick={onEdit}>{t.alerts.change}</button>
      </div>
      <Error>{flip.error ?? allow.error}</Error>
    </li>
  );
}

/** What an alert follows, in one line, as the chips under a Jobs page's search say each filter: "My search
 * words · Match 7+ · Denmark · Berlin · LEGO". */
function follows(alert: Alert): string {
  return [
    alert.words === null ? t.alerts.followsMine : alert.words.join(", "),
    alert.min_fit ? t.finder.chipScore(alert.min_fit) : "",
    ...narrowing({ ...alert, country: alert.country ?? [] }, NO_OFFERS).map(([label]) => label),
  ].filter(Boolean).join(" · ");
}

/** What an alert would have found lately, said as it is saved: one that finds nothing is seen to then, not after
 * days of silence. */
function wouldHaveFound(saved: Saved, days: number): string {
  return t.alerts.wouldHave(saved.name, saved.would_have_found, days);
}

function draftOf(alert: Alert): Draft {
  const { name, words, min_fit, remote, continent, country, city, source, company, channels, on } = alert;
  return { name, words, min_fit, remote, continent, country, city, source, company, channels, on };
}

/** Making or changing an alert, in a sheet: a name; its words, My search's until they are changed here; the
 * Jobs page's filters, in sight and folded as they are there, and a tap that copies the Jobs page's own in;
 * then where to send it, with what each place needs set up shown under it once it is ticked. Saved sending to
 * the phone, it asks this one first, in the tap. Save, and changing one Delete, stay in the sheet's foot, in
 * sight however far down the form is scrolled. */
function AlertForm({ page, alert, phone, jobFilters, onChanged, onClose, onSaved, onDeleted }: {
  page: Page; alert: Alert | null; phone: Phone; jobFilters: Filters; onChanged: () => void; onClose: () => void;
  onSaved: (saved: Saved) => void; onDeleted: () => void;
}) {
  const formId = useId();
  const [draft, setDraft] = useState<Draft>(() => (alert ? draftOf(alert) : blank(page)));
  // Its places, or My search's countries while it keeps them, as the Where section shows them picked; and the
  // towns of those countries offered with every country.
  const where = { ...draft, country: draft.country ?? page.my_countries };
  const asked = where.country.join(",");
  const [offers, setOffers] = useState<Offers>(NO_OFFERS);
  useEffect(() => {
    const countries = new URLSearchParams(asked.split(",").filter(Boolean).map((code) => ["country", code]));
    api.get<Offers>(`${PLACES}?${countries}`).then(setOffers).catch(() => undefined);
  }, [asked]);
  const remove = useAction(async () => {
    await api.del(`/alerts/${alert!.id}`);
    onDeleted();
  });
  const set = (change: Partial<Draft>) => setDraft((now) => ({ ...now, ...change }));
  // A place changed here makes the alert's places its own, starting from My search's; remote only is apart.
  const setWhere = (change: Partial<Draft>) => set("remote" in change ? change : { country: where.country, ...change });
  const save = useAction(async () => {
    if (draft.on && draft.channels.includes("push")) await phone.allow();
    onSaved(await (alert ? api.put<Saved>(`/alerts/${alert.id}`, draft) : api.post<Saved>(ALERTS, draft)));
  });
  const toggle = <T,>(values: T[], value: T) =>
    values.includes(value) ? values.filter((each) => each !== value) : [...values, value];
  // The Jobs page's filters, as an alert has them: the words picked there become its words, and none picked
  // leaves its own; places picked there are its own, and none My search's, as the Jobs page shows then; the
  // search box, the time and the order say how a list is shown, not what reaches it.
  const copy = () => {
    const { min_fit, remote, continent, country, city, source, company, word = [] } = jobFilters;
    const placed = continent.length + country.length + city.length > 0;
    set({ min_fit: page.scores ? min_fit ?? null : null, remote, continent, country: placed ? country : null, city,
          source, company, ...(word.length ? { words: word } : {}) });
  };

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
        <section className="filter-group">
          <Words tone="green" label={t.alerts.words} values={draft.words ?? page.my_words}
                 hint={draft.words === null ? t.alerts.wordsMine : t.alerts.own}
                 onChange={(words) => set({ words })} />
          {draft.words !== null && page.my_words.length ? (
            <button type="button" className="secondary small" onClick={() => set({ words: null })}>
              {t.alerts.useMine}
            </button>
          ) : null}
        </section>
        <button type="button" className="secondary small" onClick={copy}>{t.alerts.copyJobs}</button>
        {/* Every place and job site, without counts: what an alert finds is not what is open now. */}
        <div className="filter-sheet uncounted">
          {page.scores ? <ScoreSection fit={draft.min_fit} set={(min_fit) => set({ min_fit })} /> : null}
          <WhereSection narrow={where} set={setWhere} offers={offers}
                        hint={draft.country !== null ? t.alerts.own : page.my_countries.length ? t.alerts.placesMine
                          : undefined} />
          {draft.country !== null && page.my_countries.length ? (
            <button type="button" className="secondary small"
                    onClick={() => set({ country: null, continent: [], city: [] })}>
              {t.alerts.usePlaces}
            </button>
          ) : null}
          <MoreFilters on={folded(draft)}>
            <CompaniesSection company={draft.company} set={set} />
            <SitesSection narrow={draft} set={set} offers={offers} />
          </MoreFilters>
        </div>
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
      <button type="button" className="back" onClick={() => go("/notifications")}>{t.alerts.allAlerts}</button>
      <h1>{alert.name}</h1>
      <p className="lede stays">
        {!jobs ? t.alerts.loadingFound : jobs.length ? t.alerts.foundNewest(alert.found, days)
          : t.alerts.nothingYetHere}
      </p>
      <div className="jobs">{(jobs ?? []).map(card)}</div>
      {more}
      {failed ? <p className="error">{t.alerts.foundFailed}</p> : null}
    </>
  );
}
