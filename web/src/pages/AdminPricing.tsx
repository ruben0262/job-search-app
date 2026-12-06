/** Admin → Subscriptions: what each pricing card on the landing page crosses out and gives apart as a bonus
 * (`pricing_cards`), saved together and shown beside the choices as a visitor will see the cards (owner, 2026-11-12, 2026-11-16 and
 * 2026-11-17: "make sure the bullet points and the benefits as well as the crossed out sections appear in admin all
 * the time"). The words are the site's, in each language it is read in (`web/src/i18n`, `offer`; owner,
 * 2026-12-05: "the offer should be translated too"), and which card ticks a line follows the plans, fixed in code;
 * the preview is worked out by the server as the landing page's cards are (`/admin/pricing/preview`). A price is
 * Stripe's, and the price it is reduced from and the free days are their own settings (above). */
import { useEffect, useState } from "react";

import { ApiError, api, type Schema } from "../api";
import { useKept } from "../kept";
import { PriceCards, type Pricing } from "../landing/pricecards";
import { PLAN_NAMES } from "../membership";
import { Error, useAction } from "../ui";

type Editor = Schema<"PricingEditor">;
type Cards = Editor["cards"];
type Kind = keyof Cards;

/** What each area is, as this page names it; one the page does not know is named by its key. */
const AREA_NAMES: Record<string, string> = {
  early_jobs: "New jobs right away", alerts: "Alerts", match_scores: "Match score", cvs: "CVs",
  covers: "Cover letters", ats_checks: "ATS check", add_job: "Add a job",
  team_access: "Members' chat, shown once its link is set",
};

export function AdminPricing() {
  const editor = useKept<Editor>("/admin/pricing");
  const shown = useKept<Pricing>("/pricing");
  // What is being changed, until it is saved; null is the choices saved.
  const [draft, setDraft] = useState<Cards | null>(null);
  const [preview, setPreview] = useState<Pricing | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [kind, setKind] = useState<Kind>("free");
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    setProblem(null);
    if (!draft) {
      setPreview(null);
      return;
    }
    const timer = window.setTimeout(() => {
      api.post<Pricing>("/admin/pricing/preview", draft).then(setPreview).catch((caught) => setProblem(
        caught instanceof ApiError ? caught.detail : "The preview did not load. Try again."));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [draft]);
  const save = useAction(async (cards: Cards) => {
    const body = await api.put<Pricing>("/admin/pricing", cards);
    shown.set(() => body);
    editor.set((now) => now && { ...now, cards });
    setDraft(null);
    setSaved(true);
  });
  if (!editor.data || !shown.data) {
    return editor.failed || shown.failed ? <p className="error">Could not read the pricing.</p> : null;
  }

  const { ticked_on: tickedOn } = editor.data;
  const cards = draft ?? editor.data.cards;
  const card = cards[kind];
  const edit = (field: Partial<Cards[Kind]>) => {
    setDraft({ ...cards, [kind]: { ...card, ...field } });
    setSaved(false);
  };
  // What this card's plan lacks and has: for what it crosses out and its bonus. How soon it sees a job is
  // lacked by every plan that waits.
  const lacking = [...(shown.data.waits[kind] ? ["early_jobs"] : []),
                   ...Object.entries(tickedOn).filter(([, plans]) => !plans.includes(kind)).map(([area]) => area)];
  const having = Object.entries(tickedOn).filter(([, plans]) => plans.includes(kind)).map(([area]) => area);
  const flip = (list: string[], area: string) => (list.includes(area) ? list.filter((each) => each !== area)
    : [...list, area]);
  const choices = (title: string, hint: string, areas: string[], list: "crossed" | "bonus", max: number) => (
    areas.length ? (
      <fieldset className="line-group">
        <legend>{title}</legend>
        <p className="hint">{hint}</p>
        {areas.map((area) => {
          const on = card[list].includes(area);
          return (
            <label key={area} className="pick">
              <input type="checkbox" role="switch" checked={on} disabled={!on && card[list].length >= max}
                     onChange={() => edit({ [list]: flip(card[list], area) })} />
              <span>{AREA_NAMES[area] ?? area}</span>
            </label>
          );
        })}
      </fieldset>
    ) : null
  );

  return (
    <div className="card pricing-admin">
      <h2 style={{ marginTop: 0 }}>Pricing on the landing page</h2>
      <p className="hint">
        The cards visitors choose between. What each plan gives is ticked and the words are the site&apos;s own, in
        every language: here, what each card crosses out and gives as a bonus. Prices come from Stripe and the free
        days from their own setting. Starter&apos;s card shows to visitors once it has a price at Stripe.
      </p>
      <div className="pricing-edit">
        <form onSubmit={(event) => {
          event.preventDefault();
          void save.run(cards);
        }}>
          <div className="toggles" role="group" aria-label="Card" style={{ marginBottom: "1rem" }}>
            {(["free", "starter", "member"] as const).map((each) => (
              <button key={each} type="button" className="toggle" aria-pressed={kind === each}
                      onClick={() => setKind(each)}>{PLAN_NAMES[each]}</button>
            ))}
          </div>
          {choices("Crossed out on this card", `Three or four of the most telling things ${PLAN_NAMES[kind]} does `
            + "not give, at most four.", lacking, "crossed", 4)}
          {choices("Given as a bonus on this card", "Shown apart at the end of what it gives, marked Bonus. At most "
            + "two.", having, "bonus", 2)}
          <div className="pricing-save">
            <button type="submit" disabled={!draft || save.busy || problem !== null}>
              {save.busy ? "Saving…" : "Save the cards"}
            </button>
            {draft ? <button type="button" className="secondary" onClick={() => setDraft(null)}>Undo changes</button> : null}
            {saved ? <span className="muted small" role="status">Saved. The landing page shows it now.</span> : null}
          </div>
          <Error>{problem ?? save.error}</Error>
        </form>
        {/* As a visitor sees them: the landing page's own cards, in the landing page's styles. */}
        <div className="landing pricing-preview" aria-label="Preview">
          <PriceCards pricing={preview ?? shown.data} preview />
        </div>
      </div>
    </div>
  );
}
