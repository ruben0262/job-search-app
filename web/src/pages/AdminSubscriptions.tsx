/** Admin → Subscriptions (owner, 2026-11-12): who is on which plan, what is about to change, what the plans bring
 * in, the plans themselves (their prices, changed here and made at Stripe by the site, their free days, how long
 * Free and Starter wait for a job, the members' chat), what the landing page's cards say, and every subscription
 * as it is stored. */
import { useState } from "react";

import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { type Pricing, saving } from "../landing/pricecards";
import { PLAN_NAMES, money, price } from "../membership";
import { day } from "../time";
import { Error, useAction } from "../ui";
import { AdminPricing } from "./AdminPricing";

type Subscriptions = Schema<"Subscriptions">;
type Row = Subscriptions["rows"][number];
type Settings = Schema<"PlatformSettings">;

/** Each plan's name, colour and line, in the order the bar draws them (`admin_routes.PLAN_KINDS`). */
const KINDS: Record<string, [name: string, colour: string, line: string]> = {
  paying: ["Paying", "var(--score)", "Their payments go through: Starter or Member"],
  trial: ["In a trial", "var(--accent)", "Their free days, a card kept by Stripe"],
  payment_failed: ["Payment failed", "var(--danger)", "Back on the free plan until they pay"],
  paused: ["Paused", "#d08a34", "Held at Stripe"],
  free_access: ["Free access", "#8ab4ff", "Everything Member has, given by an admin"],
  admin: ["Admins", "var(--muted)", "Everything, as operators"],
  choosing: ["Choosing a plan", "var(--faint)", "On the page after their email link"],
  free: ["Free plan", "var(--dim)", "Each job late, no alerts, scores or CVs"],
};

export function AdminSubscriptions() {
  const { data, failed } = useKept<Subscriptions>("/admin/subscriptions");
  if (failed && !data) return <p className="error">Could not read the subscriptions.</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const { plans, accounts } = data;
  const order = Object.keys(KINDS).filter((kind) => plans[kind]);

  return (
    <div className="subs">
      <h2>Subscriptions</h2>
      <dl className="account-tiles">
        <div>
          <dt>Members</dt>
          <dd>
            <strong>{data.members.toLocaleString()}</strong>
            of {accounts.toLocaleString()} accounts{data.starters ? ` · ${data.starters.toLocaleString()} on Starter` : ""}
          </dd>
        </div>
        <div>
          <dt>Paying</dt>
          <dd>
            <strong>{(plans.paying ?? 0).toLocaleString()}</strong>
            {!data.plan ? "Stripe not set up"
              : data.monthly !== null ? `${money(data.monthly, data.plan.currency)} a month`
                : "Not read from Stripe yet"}
          </dd>
        </div>
        <div>
          <dt>In a trial</dt>
          <dd><strong>{(plans.trial ?? 0).toLocaleString()}</strong>{data.trials_ending} ending this week</dd>
        </div>
        <div>
          <dt>Joined in 30 days</dt>
          <dd>
            <strong>{data.joined_30d.toLocaleString()}</strong>
            {data.joined_30d_members} of them members{data.cancelling ? ` · ${data.cancelling} cancelling` : ""}
          </dd>
        </div>
      </dl>

      <section className="card">
        <h2>Who is on which plan</h2>
        {/* Every account once, a part of the bar each, so the plans read at a glance. */}
        <div className="plan-bar" role="img"
             aria-label={order.map((kind) => `${KINDS[kind]![0]}: ${plans[kind]}`).join(", ")}>
          {order.map((kind) => (
            <i key={kind} style={{ flexGrow: plans[kind], background: KINDS[kind]![1] }} />
          ))}
        </div>
        <ul className="plan-kinds">
          {Object.entries(KINDS).map(([kind, [name, colour, line]]) => (
            <li key={kind} className={plans[kind] ? undefined : "none"}>
              <i style={{ background: colour }} aria-hidden="true" />
              <strong>{(plans[kind] ?? 0).toLocaleString()}</strong>
              <span>{name}<small>{line}</small></span>
            </li>
          ))}
        </ul>
      </section>

      <ThePlan subscriptions={data} />
      <AdminPricing />

      <section className="card">
        <h2>Every subscription</h2>
        <p className="hint">Payment failed first, then trials by when they end. As stored, from Stripe's last word.</p>
        {data.rows.length ? (
          <div className="table-scroll">
            <table className="subs-table">
              <thead>
                <tr>
                  <th scope="col">Account</th>
                  <th scope="col">Plan</th>
                  <th scope="col">Stripe says</th>
                  <th scope="col">Next</th>
                  <th scope="col">Last payment</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => <SubscriptionLine key={row.id} row={row} />)}
              </tbody>
            </table>
          </div>
        ) : <p className="muted">No subscriptions yet.</p>}
      </section>
    </div>
  );
}

function SubscriptionLine({ row }: { row: Row }) {
  const [name, colour] = KINDS[row.plan] ?? [row.plan, "var(--dim)"];
  const next = row.cancels_at ? `Ends ${day(row.cancels_at)}`
    : row.plan === "trial" && row.trial_ends_at ? `Trial ends ${day(row.trial_ends_at)}`
      : row.period_ends_at && row.plan === "paying" ? `Pays ${day(row.period_ends_at)}`
        : row.free_access_at ? `Free access since ${day(row.free_access_at)}` : "—";
  return (
    <tr>
      <td><a href={`/admin/users/${row.id}`}>{row.email}</a></td>
      <td>
        <span className="plan-dot" style={{ background: colour }} aria-hidden="true" />{name}
        {row.tier === "free" ? null : <span className="muted"> · {PLAN_NAMES[row.tier]}</span>}
      </td>
      <td><code>{row.subscription_status ?? "none"}</code></td>
      <td>{next}</td>
      <td>
        {row.last_paid_at && row.last_paid_amount !== null && row.currency
          ? `${money(row.last_paid_amount, row.currency)}, ${day(row.last_paid_at)}` : "—"}
      </td>
    </tr>
  );
}

/** The plans: each one's price, changed here, and the price it is shown as reduced from, and the settings that
 * come with them. What each plan includes is fixed in code (owner, 2026-11-16), and its card says it. */
function ThePlan({ subscriptions }: { subscriptions: Subscriptions }) {
  const kept = useKept<Schema<"SettingsNow">>("/admin/settings");
  // What the cards will say: read again after each change, so the preview below follows it.
  const pricing = useKept<Pricing>("/pricing");
  const [saved, setSaved] = useState<string | null>(null);
  const save = useAction(async (key: keyof Settings, value: Settings[keyof Settings]) => {
    const body = await api.put<Schema<"SettingsNow">>(`/admin/settings/${key}`, { value });
    kept.set(() => body);
    setSaved(key);
    await pricing.reload();
  });
  const settings = kept.data?.settings;
  const plan = pricing.data?.plan ?? subscriptions.plan;
  const starter = pricing.data?.starter ?? null;
  const portal = useAction(async () => {
    await api.post("/admin/prices/portal");
    setSaved("portal");
  });
  // "29.99" typed is 2999 kept, Stripe's unit; nothing typed shows no reduced-from price.
  const was = (kind: "member" | "starter", of: Pricing["plan"]) => settings ? (
    <label>
      <span className="label">{kind === "member" ? "Member" : "Starter"} is reduced from</span>
      <input type="number" min={0} step={0.01} inputMode="decimal" disabled={save.busy}
             aria-label={`${kind === "member" ? "Member" : "Starter"} is reduced from`}
             defaultValue={settings.price_was[kind] ? (settings.price_was[kind] / 100).toFixed(2) : ""}
             onBlur={(event) => {
               const amount = Math.round(Number(event.target.value || 0) * 100);
               if (amount !== (settings.price_was[kind] ?? 0)) {
                 void save.run("price_was", { ...settings.price_was, [kind]: amount });
               }
             }} />
      <span className="hint">
        {saved === "price_was" ? "Saved. " : ""}Crossed out on its card beside{" "}
        {of ? `${price(of)}, with ${saving(of.amount, settings.price_was[kind]) ?? 0}% off` : "Stripe's price"}.
        Empty shows none. It must be a real price.
      </span>
    </label>
  ) : null;
  return (
    <section className="card">
      <h2>The plans</h2>
      <div className="plan-facts">
        <NewPrice which="member" now={plan} first={!plan && !starter}
                  changed={(body) => pricing.set(() => body)} />
        <NewPrice which="starter" now={starter} first={!plan && !starter}
                  changed={(body) => pricing.set(() => body)} />
        {was("member", plan)}
        {was("starter", starter)}
        {settings ? (
          <>
            <label>
              <span className="label">Free trial</span>
              <select value={settings.trial_days} disabled={save.busy} aria-label="Free trial"
                      onChange={(event) => void save.run("trial_days", Number(event.target.value))}>
                {[0, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n ? `${n} days` : "None"}</option>)}
              </select>
              <span className="hint">
                {saved === "trial_days" ? "Saved. " : ""}Free days before a first membership is paid for.
              </span>
            </label>
            {([["free", "free_delay_hours"], ["starter", "starter_delay_hours"]] as const).map(([plan, key]) => {
              const named = `${PLAN_NAMES[plan]} accounts see a job`;
              return (
                <label key={key}>
                  <span className="label">{named}</span>
                  <select value={settings[key]} disabled={save.busy} aria-label={named}
                          onChange={(event) => void save.run(key, Number(event.target.value))}>
                    {[...new Set([0, 24, 72, 168, 336, settings[key]])].sort((a, b) => a - b).map((n) => (
                      <option key={n} value={n}>{n ? `${n < 48 ? `${n} hours` : `${n / 24} days`} later` : "At once"}</option>
                    ))}
                  </select>
                  <span className="hint">
                    {saved === key ? "Saved. " : ""}How late {PLAN_NAMES[plan]} sees a job
                    {plan === "starter" ? ", never later than Free" : ""}.
                  </span>
                </label>
              );
            })}
            {/* How many new jobs reach each plan as they are found, before its wait brings the rest (owner,
                2026-12-23: "the 1 in 5 and 1 in 2 models are great"). */}
            {([["free", "free_one_in"], ["starter", "starter_one_in"]] as const).map(([plan, key]) => {
              const named = `${PLAN_NAMES[plan]} accounts see at once`;
              return (
                <label key={key}>
                  <span className="label">{named}</span>
                  <select value={settings[key]} disabled={save.busy} aria-label={named}
                          onChange={(event) => void save.run(key, Number(event.target.value))}>
                    {[...new Set([0, 1, 2, 3, 4, 5, 10, settings[key]])].sort((a, b) => a - b).map((n) => (
                      <option key={n} value={n}>{n === 1 ? "Every new job" : n ? `1 in ${n} new jobs` : "None"}</option>
                    ))}
                  </select>
                  <span className="hint">
                    {saved === key ? "Saved. " : ""}New jobs {PLAN_NAMES[plan]} sees as they are found, picked at
                    random; the rest after its wait{plan === "starter" ? ". Never fewer than Free" : ""}.
                  </span>
                </label>
              );
            })}
            <label>
              <span className="label">Members' chat</span>
              <input type="url" inputMode="url" placeholder="https://" disabled={save.busy} aria-label="Members' chat"
                     defaultValue={settings.members_channel_url}
                     onBlur={(event) => {
                       const link = event.target.value.trim();
                       if (link !== settings.members_channel_url) void save.run("members_channel_url", link);
                     }} />
              <span className="hint">
                {saved === "members_channel_url" ? "Saved. " : ""}The members' chat, on their Help page. Empty hides it.
              </span>
            </label>
          </>
        ) : null}
        <div>
          <span className="label">Stripe's portal</span>
          <button type="button" className="secondary" disabled={portal.busy} onClick={() => void portal.run()}>
            Set it as the Terms say
          </button>
          <span className="hint">
            {saved === "portal" ? "Done. " : ""}Switching plans, cancelling and invoices at Stripe work as the Terms
            say. A price change does this too; once after the first deploy with it is enough.
          </span>
        </div>
      </div>
      <Error>{save.error ?? portal.error}</Error>
    </section>
  );
}

/** The smallest units of a currency in one of it, as `money` counts them: 100 for pounds and euros. */
function units(currency: string): number {
  const format = new Intl.NumberFormat("en", { style: "currency", currency: currency.toUpperCase() });
  return 10 ** (format.resolvedOptions().maximumFractionDigits ?? 2);
}

/** A plan's price for people who join from now on (owner, 2026-12-17: "Admin does it all"): the site makes it at
 * Stripe, sells it from then on and retires the old one. Everybody paying keeps the price they pay. A first price
 * of both plans asks the currency they are sold in. The one control of the `stripe_prices` setting, which the
 * settings route refuses: a price kept there and not made at Stripe would sell nothing. */
function NewPrice({ which, now, first, changed }: {
  which: "member" | "starter"; now: Pricing["plan"]; first: boolean; changed: (pricing: Pricing) => void;
}) {
  const [typed, setTyped] = useState("");
  const [currency, setCurrency] = useState("gbp");
  const named = PLAN_NAMES[which];
  const sold = now?.currency ?? currency;
  const change = useAction(async () => {
    const amount = Math.round(Number(typed) * units(sold));
    if (!window.confirm(`${named} will cost ${money(amount, sold)} a month for everybody who joins it from now on. `
                        + "Everybody paying now keeps the price they pay. Change it?")) return;
    changed(await api.post<Pricing>(`/admin/prices/${which}`, { amount, ...(first ? { currency } : {}) }));
    setTyped("");
  });
  return (
    <form onSubmit={(event) => { event.preventDefault(); void change.run(); }}>
      <span className="label">{named}</span>
      <strong>{now ? price(now) : which === "member" ? "Not set up" : "Not on offer"}</strong>
      <span className="row">
        <input type="number" min={0} step={0.01} inputMode="decimal" required value={typed}
               aria-label={`${named}'s new price`} placeholder="New price" disabled={change.busy}
               onChange={(event) => setTyped(event.target.value)} />
        {first ? (
          <select value={currency} aria-label="Currency" disabled={change.busy}
                  onChange={(event) => setCurrency(event.target.value)}>
            {["gbp", "eur", "usd"].map((each) => <option key={each} value={each}>{each.toUpperCase()}</option>)}
          </select>
        ) : null}
        <button type="submit" className="secondary" disabled={change.busy || !(Number(typed) > 0)}>
          Change price
        </button>
      </span>
      <span className="hint">
        For people who join from now on: everybody paying keeps their price.
        {which === "starter" && !now ? " A price puts Starter on offer." : ""}
      </span>
      <Error>{change.error}</Error>
    </form>
  );
}
