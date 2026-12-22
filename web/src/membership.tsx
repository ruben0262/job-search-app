/** The membership (Stripe, owner 2026-11-11): Stripe's own checkout inside the site's page (owner, 2026-11-12:
 * "it needs to be stripes payment page"), Stripe's portal behind a button, and where a membership stands in
 * words. Stripe decides all of it (`billing_routes.py`); this says it. */
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { Stripe, StripeEmbeddedCheckout } from "@stripe/stripe-js";

import { ApiError, api, type Membership, type Plan, type Schema } from "./api";
import { count, locale, t } from "./i18n";
import { useKept } from "./kept";
import { day } from "./time";
import { Card, Error, useAction } from "./ui";

/** What Settings and the membership page read, as `kept.ts` keeps it. */
export const MEMBERSHIP = "/billing";
/** How many of their jobs a member sees now that a plan which waits does not (`/feed/waiting`). */
export const WAITING = "/feed/waiting";

/** A bolt: each job the moment it is found. */
const BOLT = "M13.3 2.5L5 13.6h6.2l-1.4 7.9 8.3-11.2h-6.2z";
/** A lock: what comes with the membership. */
const LOCK = "M7.5 10.5V8a4.5 4.5 0 019 0v2.5M5.5 10.5h13v9.5h-13z";

/** The way up to the membership, drawn the same wherever it is (owner, 2026-11-23: "upgrading the design of
 * the becoming a member button all over the site"): a pill in the purple running into pink, with a bolt for a
 * job seen the moment it is found, never taken for a page's own main button. Free becomes a member; Starter
 * moves up. */
export function MemberButton({ starter = false, small = false }: { starter?: boolean; small?: boolean }) {
  return (
    <a className={small ? "member-button small" : "member-button"} href="/upgrade">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d={BOLT} /></svg>
      {starter ? t.membership.moveUp : t.membership.become}
    </a>
  );
}

/** Where something on a page comes with the membership: what it is, in a line, and the way up. */
export function MemberLock({ starter = false, children }: { starter?: boolean; children: ReactNode }) {
  return (
    <div className="member-lock">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d={LOCK} /></svg>
      <span>{children}</span>
      <MemberButton starter={starter} small />
    </div>
  );
}

/** How many of their jobs a member sees now: nothing until it is known, or when there are none. On the upgrade
 * page, and at the head of Jobs as the way there (`href`): the one reminder of a plan that waits, where the jobs
 * are, and only while some wait (owner, 2026-12-11: an upgrade on every page "can become annoying"). The way
 * there says what a tap does (owner, 2026-12-22: "more noticable or ancouraging for users to click"). */
export function Waiting({ href }: { href?: string }) {
  const { data } = useKept<Schema<"Waiting">>(WAITING);
  if (!data?.jobs) return null;
  const words = t.membership.waiting(count(data.jobs));
  if (!href) return <span className="waiting">{words}</span>;
  return (
    <a className="waiting" href={href}>
      {words} <span className="waiting-go">{t.membership.unlock}</span>
    </a>
  );
}

/** Whether this page was opened by Stripe sending them back (`billing_routes.BACK`). Taken off the address,
 * so that reloading the page does not ask Stripe again. */
export function backFromStripe(): boolean {
  if (new URLSearchParams(window.location.search).get("stripe") !== "back") return false;
  window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  return true;
}

/** "€9.99", from Stripe's smallest unit (cents), written the reader's way. */
export function money(amount: number, currency: string): string {
  const format = new Intl.NumberFormat(locale, { style: "currency", currency: currency.toUpperCase() });
  return format.format(amount / 10 ** (format.resolvedOptions().maximumFractionDigits ?? 2));
}

/** "€9.99 a month", "€25 every 3 months". */
export function price(plan: Plan): string {
  return t.membership.price(money(plan.amount, plan.currency), plan.interval, plan.interval_count);
}

/** The plans as the site names them (`libs.membership.PLANS`), for the pages that say which one an account is on. */
export const PLAN_NAMES = { free: "Free", starter: "Starter", member: "Member" } as const;

type Tone = "ok" | "warn" | "down" | "unknown";

/** Stripe's word for a subscription as an operator reads it, in a word and a colour (`.verdict`). */
const STANDING: Record<string, [string, Tone]> = {
  trialing: ["Trial", "ok"], active: ["Paid", "ok"], past_due: ["Payment failed", "down"],
  unpaid: ["Unpaid", "down"], paused: ["Paused", "warn"], canceled: ["Ended", "unknown"],
  incomplete: ["Payment unfinished", "warn"], incomplete_expired: ["Ended", "unknown"],
};

export function standingWord(status: string | null | undefined, free: boolean, admin: boolean): [string, Tone] {
  if (free) return ["Free access", "ok"];
  if (status && STANDING[status]) return STANDING[status];
  return admin ? ["Admin", "unknown"] : ["Free plan", "unknown"];
}

/** Where their membership stands, in a sentence they can act on. */
export function standing(m: Membership): string {
  if (m.free_access) {
    // Stripe charges nothing while it lasts (`billing_routes.hold_billing`), and starts again after it.
    return m.can_start ? t.membership.givenByTeam : t.membership.givenOnHold;
  }
  // Starter's own name where it is Starter. The trial ends in the price their subscription is on (`paying`),
  // never the plan's price of the day: they keep the one they joined at when it changes.
  const starter = m.tier === "starter";
  const then = m.paying;
  const said = t.membership;
  const ends = m.period_ends_at ? day(m.period_ends_at) : null;
  // A switch to Starter booked for that day: the cheaper plan is the only one a switch waits for.
  const next = m.next ? `${t.plans.starter}, ${price(m.next)}` : null;
  switch (m.status) {
    case "trialing":
      return m.cancels_at ? said.wontRenew(said.trial(starter), day(m.cancels_at))
        : said.until(said.trial(starter), ends, next ?? (then ? price(then) : null));
    case "active":
      return m.cancels_at ? said.wontRenew(said.active(starter), day(m.cancels_at))
        : next ? said.until(said.active(starter), ends, next)
        : said.activeNext(said.active(starter), ends);
    case "past_due":
    case "unpaid":
      return said.pastDue;
    case "paused":
      return said.paused;
    case "canceled":
    case "incomplete_expired":
      return said.ended(m.cancels_at ? day(m.cancels_at) : null);
    default:
      return m.member ? said.admin : said.free;
  }
}

/** To Stripe's portal, in this tab: pay what is owed, change the card, cancel. Stripe sends them back. With a
 * `flow`, straight to Stripe's confirm screen for that one change: the plan switched, or cancelled. */
export async function openPortal(flow?: "member" | "starter" | "cancel"): Promise<void> {
  const { url } = await api.post<{ url: string }>(`/billing/portal${flow ? `?flow=${flow}` : ""}`);
  window.location.assign(url);
}

/** Stripe's script, fetched once a page and kept. */
let loading: Promise<Stripe> | null = null;

function stripeFor(publishableKey: string): Promise<Stripe> {
  loading ??= import("@stripe/stripe-js/pure").then(({ loadStripe }) => loadStripe(publishableKey)).then((stripe) => {
    if (!stripe) throw new globalThis.Error("Stripe's script did not load");
    return stripe;
  });
  // A failed fetch is asked again by the next page, not kept.
  loading.catch(() => {
    loading = null;
  });
  return loading;
}

/** The checkout shown last, or being made: Stripe allows one on a page at a time, and React mounts each twice
 * in development, so each waits until the one before it is gone. */
let showing: Promise<unknown> = Promise.resolve();

/** Stripe's own checkout inside this page (`ui_mode: embedded_page`): the price large, the trial, the card,
 * Stripe's currency switch and its button, as Stripe draws them for every shop (its look is Stripe's: Dashboard
 * → Settings → Branding). The card goes to Stripe and never reaches this site. `onPaid` when Stripe says it is
 * done, and the site reads Stripe again then, so it opens on Stripe's word rather than the webhook's timing. */
export function StripeCheckout({ publishableKey, onPaid, plan = "member" }: {
  publishableKey: string;
  onPaid: () => void;
  /** Which plan the form is for: a change of it is a new form, the one before it ended. */
  plan?: "member" | "starter";
}) {
  const box = useRef<HTMLDivElement>(null);
  const [drawn, setDrawn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const paid = useRef(onPaid);
  paid.current = onPaid;

  useEffect(() => {
    let gone = false;
    const mine = showing.then(async (): Promise<StripeEmbeddedCheckout | null> => {
      const stripe = await stripeFor(publishableKey);
      if (gone || !box.current) return null;
      const checkout = await stripe.createEmbeddedCheckoutPage({
        fetchClientSecret: () => api.post<{ client_secret: string }>(`/billing/checkout?plan=${plan}`)
          .then((body) => body.client_secret),
        onComplete: () => paid.current(),
        onAnalyticsEvent: (event) => {
          if (event.eventType === "checkoutRendered" && !gone) setDrawn(true);
        },
      });
      if (gone || !box.current) {
        checkout.destroy();
        return null;
      }
      checkout.mount(box.current);
      return checkout;
    });
    showing = mine.catch(() => null);
    mine.catch((caught: unknown) => {
      if (!gone) {
        setError(caught instanceof ApiError ? caught.detail : t.membership.stripeFailed);
      }
    });
    return () => {
      gone = true;
      // Destroyed once it is made, and the next one waits for that.
      showing = mine.then((checkout) => checkout?.destroy(), () => undefined);
    };
  }, [publishableKey, plan]);

  return (
    <div className="stripe-checkout">
      <Error>{error}</Error>
      {/* Under Stripe's page while it loads, and covered by it once it is drawn. */}
      {drawn || error ? null : (
        <p className="stripe-loading" role="status">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10.5V8a5 5 0 0110 0v2.5M5.5 10.5h13v10h-13z" /></svg>
          {t.membership.openingCheckout}
        </p>
      )}
      <div ref={box} className="stripe-box" />
    </div>
  );
}

/** Settings' card: where the membership stands, the last payment, and what to do next: Stripe's portal for a
 * membership, the membership page for the free plan, and a plan that pays changed or cancelled in plain sight
 * (owner, 2026-12-11: "make sure they have a way to cancel the membership"). */
export function MembershipCard() {
  const { data } = useKept<Membership>(MEMBERSHIP);
  const manage = useAction(openPortal);
  if (!data) return null;
  // A plan they pay for, running and not already set to end.
  const paying = !data.can_start && !data.free_access && data.tier !== "free" && !data.cancels_at;
  return (
    <Card title={t.membership.cardTitle}>
      <p>{standing(data)}</p>
      {data.last_paid_at && data.last_paid_amount !== null && data.currency ? (
        <p className="small muted">
          {t.membership.lastPayment(money(data.last_paid_amount, data.currency), day(data.last_paid_at))}
        </p>
      ) : null}
      <div className="row">
        {!data.member && data.can_start ? <MemberButton /> : null}
        {data.tier === "starter" ? <MemberButton starter /> : null}
        {paying && data.tier === "member" ? (
          <a className="button secondary" href="/upgrade">{t.membership.changePlan}</a>
        ) : null}
        {data.can_manage ? (
          <button type="button" className="secondary" disabled={manage.busy} onClick={() => void manage.run()}>
            {manage.busy ? t.membership.openingStripe : data.can_start ? t.membership.invoices : t.membership.manage}
          </button>
        ) : null}
        {paying ? (
          <button type="button" className="danger" disabled={manage.busy} onClick={() => void manage.run("cancel")}>
            {t.membership.cancel}
          </button>
        ) : null}
      </div>
      <Error>{manage.error}</Error>
    </Card>
  );
}
