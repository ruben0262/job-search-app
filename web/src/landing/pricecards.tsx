/** The cards a plan is chosen from, Free, Starter and Member: on the landing page, on the page between the
 * email link and setting up, on the upgrade page, and in Admin's preview of them. Apart from the landing page
 * itself, which is a file of its own that only a visitor is sent (`App.tsx`): these are for somebody signed in
 * too. Their looks are the landing page's (`landing.css`), which comes with them. */
import type { ReactNode } from "react";

import type { Schema } from "../api";
import { locale, t } from "../i18n";
import { money } from "../membership";
import { Explain } from "../ui";
import "./landing.css";

export type Pricing = Schema<"Pricing">;

type Paid = "starter" | "member";
type Said = Pricing["lines"]["free"];
type LineKey = Said["gives"][number];

/** One in how many new jobs a plan gets at once, from Admin's figure (`Pricing.shares`). */
export const shareOf = (pricing: Pricing, plan: "free" | Paid): number => pricing.shares[plan] ?? 0;

/** A line as the language the page is read in says it, its plan's share with that plan's figure (owner,
 * 2026-12-23: "the 1 in 5 and 1 in 2 models are great"). */
export function worded(key: LineKey, share: number): { text: string; more: string } {
  return key === "share" ? t.offer.share(share) : t.offer.lines[key];
}

/** The lines that keep their question mark: what a CV and a cover letter are made with, said before anybody pays
 * (owner, 2026-12-23: "keep the question marks on the ones like cv or cover just for the disclaimer but otherwise
 * ... comment them out, don't fully remove them"). Every other line's words are kept in `t.offer`: a key added here
 * shows its mark again. */
const EXPLAINED = new Set<LineKey>(["cvs", "covers"]);

const LOCK = <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10.5V8a5 5 0 0110 0v2.5M5.5 10.5h13v10h-13z" /></svg>;
/** A tick and a cross, each in its ring: what a card gives, and on the landing page what each way of searching
 * does and leaves to you (`Versus`). */
export const TICK = <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="10" /><path d="M6 10.4l2.6 2.6 5.6-5.6" /></svg>;
export const CROSS = <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="10" /><path d="M7 7l6 6M13 7l-6 6" /></svg>;

/** How much less a plan costs than the price it is shown as reduced from, in whole per cent; null with no
 * such price, or one that is not higher. Worked out here from the two prices, so the card cannot say a saving
 * its own figures do not make. */
export function saving(amount: number, was: number | undefined): number | null {
  return was && was > amount ? Math.round((1 - amount / was) * 100) : null;
}

/** The cards, Free, Starter and Member, as the landing page shows them, Admin previews them (`preview`: their
 * buttons go nowhere) and the plan page offers them (`onChoose`: their buttons pick). What each says of its plan
 * is the server's (`lines`), by name, worked out from the plans fixed in code and how many new jobs each gets
 * at once (`shares`), and worded in the language the page is read in (`t.offer`); a price is Stripe's, the price it is
 * reduced from `price_was` and the free days each plan's own (the membership's `trial_days`; Starter has none,
 * owner 2026-11-17), all filled in here, so no wording can promise what the site does not keep. Starter is shown
 * once it has a price at Stripe (and always in Admin's preview). */
export function PriceCards({ pricing, preview = false, onChoose, busy = false }: {
  pricing: Pricing;
  preview?: boolean;
  onChoose?: (kind: "free" | Paid) => void;
  busy?: boolean;
}) {
  const { lines, plan, starter, trial_days: days, was } = pricing;
  const three = Boolean(starter) || preview;
  // What a paid card says of its price: the one it is reduced from crossed out, the saving, the price itself.
  const cost = (kind: Paid, of: Pricing["plan"]) => {
    if (!of) return null;
    const before = was[kind];
    const off = saving(of.amount, before);
    const per = t.offer.per(of.interval, of.interval_count);
    return (
      <>
        {off && before ? (
          <span className="price-was">
            <span className="unseen">{t.offer.was}</span><s>{money(before, of.currency)}</s>{" "}
            <em>{t.offer.off(off)}</em>
          </span>
        ) : null}
        {/* Spaced for whatever reads the text rather than the layout (a search engine, a screen reader's
            line): "€19.9985% off€2.99" (SEO re-audit, 2026-11-25). Between flex items a space draws nothing. */}
        {" "}<strong>{money(of.amount, of.currency)}</strong><span>/{per}</span>
      </>
    );
  };
  // A plan's own free days, under its price: Stripe's plan says them once it has a price; before, the
  // membership's setting says the membership's, and Starter has none.
  const trial = (of: Pricing["plan"], free: number) =>
    (free ? (of ? t.offer.afterTrial(free) : t.offer.firstDays(free)) : null);
  const memberDays = plan?.trial_days ?? days;
  const cards = t.offer.cards;
  return (
    <div className="price-room">
      <div className={three ? "price-cards three" : "price-cards"}>
        <PriceCard kind="free" lines={lines} button={cards.free.button} share={shareOf(pricing, "free")} href="/signup"
                   preview={preview} busy={busy}
                   onChoose={onChoose && (() => onChoose("free"))}
                   amount={plan ? <><strong>{nothing(plan.currency)}</strong>{" "}<span>{t.offer.forGood}</span></> : null}
                   under={null} />
        {three ? (
          <PriceCard kind="starter" lines={lines} button={cards.starter.button} share={shareOf(pricing, "starter")}
                     href="/signup?plan=starter" preview={preview}
                     busy={busy} onChoose={onChoose && (() => onChoose("starter"))}
                     amount={cost("starter", starter)} under={trial(starter, starter?.trial_days ?? 0)} />
        ) : null}
        <PriceCard kind="member" lines={lines} button={cards.member.button(memberDays)}
                   share={shareOf(pricing, "member")} href="/signup?plan=member" preview={preview} lit busy={busy} onChoose={onChoose && (() => onChoose("member"))}
                   badge={memberDays ? t.offer.daysFree(memberDays) : null}
                   amount={cost("member", plan)} under={trial(plan, memberDays)} />
      </div>
    </div>
  );
}

/** What a card has from the cards before it, line by line: all they give but how many new jobs they see at once,
 * which it says for itself. */
function inherited(lines: Pricing["lines"], kind: "free" | Paid): LineKey[] {
  const { everything_in: before, gives, bonus } = lines[kind];
  return before ? [...lines[before].gives, ...(lines[before].bonus ?? []), ...inherited(lines, before)]
    .filter((key) => key !== "share" && !gives.includes(key) && !bonus?.includes(key)) : [];
}

/** One card: its name and what it is for in a line (owner, 2026-12-23, of heyprosby.com: "quite simple"), what
 * it costs, what it gives, and its button at the foot. A paid card begins with everything in the card before it
 * (owner, 2026-11-16: "so people know what we are referring to"; 2026-11-17: "Everything in Free plan"), then
 * how soon it sees a job, so the three read across at a glance, then what it adds. One under another, where the
 * membership comes first and nobody has read the cards it speaks of, it lists what they give instead
 * (`landing.css`; owner, 2026-12-25). What its plan lacks is not
 * said (owner, 2026-12-23: crossed out, "that might be too much"). Each line is a few words; the CV and cover
 * letter's with a question mark that says more (`EXPLAINED`). */
function PriceCard({ kind, lines, button: does, share, href, preview, onChoose, busy, lit = false, badge = null, amount,
                     under }: {
  kind: "free" | Paid;
  lines: Pricing["lines"];
  /** What its button says. */
  button: string;
  /** One in how many new jobs this plan gets at once: what its `share` line says. */
  share: number;
  href: string;
  preview: boolean;
  onChoose?: () => void;
  busy: boolean;
  lit?: boolean;
  badge?: string | null;
  amount: ReactNode;
  under: string | null;
}) {
  const button = lit ? "btn btn-primary price-cta" : "btn btn-glass price-cta";
  const card = t.offer.cards[kind];
  const said = lines[kind];
  const line = (key: LineKey) => ({ ...worded(key, share), key });
  const more = (text: string, about: string, key?: LineKey) =>
    (key && EXPLAINED.has(key) ? <Explain text={text} about={about} /> : null);
  const everything = said.everything_in ? t.offer.everything(said.everything_in) : null;
  return (
    <article className={lit ? "tile price-card lit" : "tile price-card"}>
      {badge ? <span className="price-badge"><Gift />{badge}</span> : null}
      <h3 className="price-name">{card.name}</h3>
      <p className="price-promise">{card.promise}</p>
      {amount || under ? (
        <div>
          {amount ? <p className="price-amount">{amount}</p> : null}
          {/* Straight under the price it is about: "£4.99/month after your 7-day free trial". */}
          {under ? <p className="price-after">{under}</p> : null}
          {/* What the price is for, in a band read at a glance: "Price locked for life" (`highlight`). */}
          {card.highlight && amount ? <p className="price-band">{LOCK}{card.highlight}</p> : null}
        </div>
      ) : null}
      <ul className="price-list">
        {everything ? (
          <li className="everything">
            {TICK}
            <span className="line">{everything.text}</span>
          </li>
        ) : null}
        {said.gives.map(line).map(({ text, more: said, key }) => (
          <li key={text}>
            {TICK}
            <span><span className="line">{text}</span>{more(said, text, key)}</span>
          </li>
        ))}
        {inherited(lines, kind).map(line).map(({ text, more: said, key }) => (
          <li key={text} className="inherited">
            {TICK}
            <span><span className="line">{text}</span>{more(said, text, key)}</span>
          </li>
        ))}
        {/* A bonus (owner, 2026-11-17: "people tend to react to them great"): given apart, in a box of its own,
            marked so at a glance, after what the plan gives. */}
        {(said.bonus ?? []).map(line).map(({ text, more: said, key }) => (
          <li key={text} className="bonus">
            <span className="bonus-tag"><Gift />{t.offer.bonus}</span>
            {TICK}
            <span><span className="line">{text}</span>{more(said, text, key)}</span>
          </li>
        ))}
      </ul>
      {onChoose ? <button type="button" className={button} disabled={busy} onClick={onChoose}>{does}<Arrow /></button>
        : preview ? <span className={button}>{does}<Arrow /></span>
          : <a className={button} href={href}>{does}<Arrow /></a>}
      {card.note ? <p className="price-note">{card.note}</p> : null}
    </article>
  );
}

/** A present: what a free trial is, here and on the upgrade page's plans. */
export function Gift() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4.5 11h15v9h-15zM3.5 7.5h17V11h-17zM12 7.5V20M12 7.5C10.6 4.2 7 4.3 7 6.2c0 1.3 2.4 1.3 5 1.3zm0 0c1.4-3.3 5-3.2 5-1.3 0 1.3-2.4 1.3-5 1.3z" />
    </svg>
  );
}

/** "£0", in the membership's currency, written the reader's way: Free's price here and on the upgrade page. */
export function nothing(currency: string): string {
  return new Intl.NumberFormat(locale, { style: "currency", currency: currency.toUpperCase(),
                                            maximumFractionDigits: 0 }).format(0);
}

/** The arrow on a button that leads somewhere. */
export function Arrow() {
  return (
    <svg className="arrow" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3 8h10M9 4l4 4-4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
