/** The plans, from wherever an account stands (owner, 2026-11-12, 2026-11-16; redrawn 2026-12-11: "they're always
 * going to have two options to upgrade or downgrade"). One column at every width: where they are, the two plans they
 * are not on side by side, what the one picked brings, ticked or locked, and under it what picking it does. From
 * Free, Stripe's own form for the plan picked, with nothing to tap before it. From a plan that pays, what the
 * switch costs and when it happens (owner, 2026-12-17: a dearer plan is paid in full that day, a cheaper one or none
 * waits for the end of the month), then Stripe's confirm screen for it, as every subscription is changed at Stripe;
 * a switch that waits can be called off here until its day. Nothing moves by itself; a tap slides to the plan tapped (owner: "no automatic animations"). */
import { type CSSProperties, type ReactNode, useState } from "react";

import { api, type Membership, type Schema } from "../api";
import { count, t } from "../i18n";
import { peek, useKept } from "../kept";
import { Gift, nothing, type Pricing, shareOf, worded } from "../landing/pricecards";
import { MEMBERSHIP, StripeCheckout, WAITING, Waiting, money, openPortal, price, standing } from "../membership";
import { go } from "../route";
import { ThemeToggle } from "../theme";
import { day } from "../time";
import { Error, useAction } from "../ui";
import { Brand } from "../wheel";

type LineKey = Pricing["lines"]["free"]["gives"][number];
type Step = "free" | "starter" | "member";
type Paid = Exclude<Step, "free">;

const TICK = "M5 12.5l4.5 4.5L19 7.5";
const LOCK = "M8 11V8.5a4 4 0 018 0V11M6.5 11h11v8.5h-11z";

/** Back to the page they came from, or to their jobs when this page was opened on its own. */
function back(): void {
  if (history.length > 1) history.back();
  else go("/");
}

/** What a switch from the plan they pay for to this one does, and when: what Stripe's confirm screen then says too
 * (`billing_routes.SWITCHING`), by the prices and not the plans' names, as Stripe goes by them. */
function whatHappens(m: Membership, to: Step): string {
  const cost = to === "starter" ? m.starter : to === "member" ? m.plan : null;
  if (cost && m.paying && cost.amount >= m.paying.amount) {
    return t.membership.switchNow(money(cost.amount, cost.currency));
  }
  return t.membership.until(t.plans[m.tier], m.period_ends_at && day(m.period_ends_at),
                            cost ? `${t.plans[to]}, ${price(cost)}` : t.plans[to]);
}

/** What the membership adds to Free, in its order, ticked where the plan picked has it: picking another plan ticks
 * or locks a line where it stands. The first says how soon a new job comes on the plan picked: every one at once,
 * or its share of them. Every line the server's (`adds`). */
function gains(plan: Step, pricing: Pricing): { key: LineKey; on: boolean; share: number }[] {
  const mine = plan === "free" ? [] : pricing.lines[plan].adds;
  const share = shareOf(pricing, plan);
  return pricing.lines.member.adds.map((key) => (key === "now" && !mine.includes("now")
    ? { key: "share", on: mine.includes("share"), share }
    : { key, on: mine.includes(key), share }));
}

export function UpgradePage({ onChanged }: { onChanged: () => Promise<void> | void }) {
  const { data: m, reload } = useKept<Membership>(MEMBERSHIP);
  // What each plan adds to Free, worked out by the server from the plans the site keeps (`adds`).
  const { data: pricing } = useKept<Pricing>("/pricing");
  const portal = useAction(openPortal);
  // A switch booked for the end of the month, called off: they stay on the plan they have.
  const stay = useAction(async () => {
    await api.post("/billing/stay");
    await Promise.all([reload(), onChanged()]);
  });
  const [chosen, choose] = useState<Step | null>(null);
  // What was just paid for in the form, and how many of their jobs it opened: the page says so.
  const [bought, setBought] = useState<{ plan: Paid; jobs: number } | null>(null);

  const paid = async (plan: Paid) => {
    setBought({ plan, jobs: plan === "member" ? peek<Schema<"Waiting">>(WAITING)?.jobs ?? 0 : 0 });
    // Paid in the form: Stripe read again, so everything opens now rather than when its webhook arrives.
    await api.post("/billing/refresh").catch(() => undefined);
    await Promise.all([reload(), onChanged()]);
  };

  let body: ReactNode;
  if (!m || !pricing) {
    body = <p className="muted">{t.common.loading}</p>;
  } else if (bought) {
    body = (
      <section className="upgrade-pick">
        <h1>{bought.plan === "starter" ? t.membership.youreOnStarter : t.membership.youreMember}</h1>
        {bought.jobs ? (
          <p className="upgrade-lede"><span className="waiting">{t.membership.joined(count(bought.jobs))}</span></p>
        ) : null}
        <Gains plan={bought.plan} pricing={pricing} />
        <a className="button upgrade-act" href="/">{t.membership.seeJobs}</a>
      </section>
    );
  } else if (m.tier === "free" && !m.can_start) {
    // A payment owed, or paused: the subscription is still there, and is settled at Stripe.
    const owed = m.status === "past_due" || m.status === "unpaid";
    body = (
      <section className="upgrade-pick">
        <h1>{owed ? t.membership.paymentFailed : t.membership.pausedTitle}</h1>
        <p className="upgrade-lede">{t.membership.settleAt(owed)}</p>
        <Error>{portal.error}</Error>
        <button type="button" className="upgrade-act" disabled={portal.busy} onClick={() => void portal.run()}>
          {portal.busy ? t.membership.openingStripe : owed ? t.membership.payNow : t.membership.resume}
        </button>
      </section>
    );
  } else {
    const now = m.tier;
    // Let in by the team, or an admin: nothing of theirs to switch.
    const given = now !== "free" && (m.free_access || m.can_start);
    // The two plans they are not on; Starter only while it has a price.
    const others = (["free", "starter", "member"] as const)
      .filter((step) => step !== now && (step !== "starter" || m.starter));
    // From below the membership it is picked for them, as that is what brought them here.
    const picked = given ? now : chosen ?? (now === "member" ? null : "member");
    const key = m.publishable_key;
    // A plan that pays, switched or cancelled at Stripe; one already set to end is kept or let go at its portal.
    const flow = m.cancels_at ? undefined : picked === "free" ? "cancel" : picked ?? undefined;
    body = (
      <section className="upgrade-pick">
        <h1>{{ free: t.membership.become, starter: t.membership.moveUp, member: t.membership.youreMember }[now]}</h1>
        {now === "member" || m.cancels_at ? <p className="upgrade-lede">{standing(m)}</p>
          : pricing.waits[now] ? <p className="upgrade-lede"><Waiting /></p> : null}
        {given ? null : (
          <div className={picked ? "plan-switch" : "plan-switch none"} role="group" aria-label={t.membership.plan}
               style={{ "--at": picked ? others.indexOf(picked) : 0, "--of": others.length } as CSSProperties}>
            <i aria-hidden="true" />
            {others.map((step) => {
              const cost = step === "starter" ? m.starter : step === "member" ? m.plan : null;
              // The membership's free days, for somebody who never had a subscription; none on Starter.
              const days = step === "member" && m.trial_days ? m.plan?.trial_days ?? 0 : 0;
              return (
                <button key={step} type="button" aria-pressed={picked === step} onClick={() => choose(step)}>
                  <strong>{t.plans[step]}</strong>
                  {cost ? (
                    <span>{money(cost.amount, cost.currency)}/{t.offer.per(cost.interval, cost.interval_count)}</span>
                  ) : m.plan ? <span>{nothing(m.plan.currency)}</span> : null}
                  {days ? <span className="plan-switch-tag"><Gift />{t.offer.daysFree(days)}</span> : null}
                </button>
              );
            })}
          </div>
        )}
        <Gains plan={picked ?? now} pricing={pricing} />
        {given ? null : m.next && picked !== "free" ? (
          <>
            <Error>{stay.error}</Error>
            <button type="button" className="upgrade-act" disabled={stay.busy} onClick={() => void stay.run()}>
              {t.membership.stay}
            </button>
          </>
        ) : picked === null ? null : now === "free" ? (
          // Stripe's own form for the plan picked, made as the page opens; picking the other makes that one's.
          <div className="upgrade-pay">
            {key ? <StripeCheckout key={picked} publishableKey={key} plan={picked as Paid}
                                   onPaid={() => void paid(picked as Paid)} />
              : <p className="error">{t.membership.notSetUp}</p>}
          </div>
        ) : (
          <>
            {flow ? <p className="upgrade-when">{whatHappens(m, picked)}</p> : null}
            <Error>{portal.error}</Error>
            <button type="button" className={flow === "cancel" ? "danger upgrade-act" : "upgrade-act"}
                    disabled={portal.busy} onClick={() => void portal.run(flow)}>
              {portal.busy ? t.membership.openingStripe : flow === "cancel" ? t.membership.cancel
                : flow ? t.membership.switchTo[flow] : t.membership.manage}
            </button>
          </>
        )}
      </section>
    );
  }

  return (
    <>
      <div className="backdrop" aria-hidden="true" />
      <main className="plan-page upgrade">
        <header className="shell-top">
          <Brand href="/" />
          <ThemeToggle />
        </header>
        {bought ? null : <button type="button" className="back" onClick={back}>{t.membership.back}</button>}
        {body}
      </main>
    </>
  );
}

/** What the plan picked brings, a few words each: ticked where it has it, locked and quieter where it does not. */
function Gains({ plan, pricing }: { plan: Step; pricing: Pricing }) {
  return (
    <ul className="gains">
      {/* By place, so a line that changes with the plan ticks or locks where it is, not moved. */}
      {gains(plan, pricing).map(({ key, on, share }, at) => {
        // The cards' own words, so the plans read the same here as on the landing page (owner, 2026-12-23:
        // "upgrade pages should carry on wording").
        const words = worded(key, share).text;
        return (
          <li key={at} className={on ? "gain on" : "gain"}>
            <span className="gain-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d={TICK} /></svg>
              <svg viewBox="0 0 24 24"><path d={LOCK} /></svg>
            </span>
            <span>{on ? null : <span className="unseen">{t.offer.notIncluded}</span>}{words}</span>
          </li>
        );
      })}
    </ul>
  );
}
