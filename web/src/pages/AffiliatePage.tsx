/** Affiliate (owner, 2026-12-17: "see how many people signed up on their links so they can see their payout
 * transparency broken down"), for the accounts an admin made affiliates: each link with its discount and share, how
 * many it brought, and what a month of their payments earned, as Admin's statement says it
 * (`services/api/codes_routes.py`). Totals only, never who. */
import { useState } from "react";

import { type Schema } from "../api";
import { count, locale, t } from "../i18n";
import { useKept } from "../kept";
import { money } from "../membership";
import { day } from "../time";
import { Card, Error, Field, useAction } from "../ui";

type Code = Schema<"Code">;
type Statement = Schema<"Statement">;

/** This month and the eleven before it, newest first, as the server names them: "2027-02". */
function lastYear(): string[] {
  const now = new Date();
  return Array.from({ length: 12 }, (_, back) =>
    new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - back, 1)).toISOString().slice(0, 7));
}

const named = (month: string) =>
  new Date(`${month}-01T00:00Z`).toLocaleDateString(locale, { month: "long", year: "numeric", timeZone: "UTC" });

export function AffiliatePage() {
  const codes = useKept<Code[]>("/affiliate");
  const said = t.affiliate;
  return (
    <>
      <h1>{said.title}</h1>
      <p className="lede">{said.lede}</p>
      {!codes.data ? (codes.failed ? <p className="error">{said.failed}</p> : <p className="muted">{t.common.loading}</p>)
        : codes.data.length ? codes.data.map((code) => <Link key={code.id} code={code} />) : <p>{said.none}</p>}
      {codes.data?.length ? <Earnings /> : null}
      <p className="facts"><a href="/affiliates">{said.terms}</a></p>
    </>
  );
}

/** One link: shared with a tap, what it gives and earns, and how many it brought. */
function Link({ code }: { code: Code }) {
  const [copied, setCopied] = useState(false);
  const copy = useAction(async () => {
    await navigator.clipboard.writeText(code.link ?? "");
    setCopied(true);
  });
  const said = t.affiliate;
  return (
    <Card>
      <p className="affiliate-link">{code.link}</p>
      {code.active ? (
        <div className="row">
          <button type="button" onClick={() => void copy.run()}>{copied ? said.copied : said.copy}</button>
        </div>
      ) : <p>{said.ended}</p>}
      <Error>{copy.error}</Error>
      <p className="small muted">
        {said.takesOff(code.percent_off, code.duration, code.months)}{" "}
        {said.earns(code.commission_percent ?? 0, code.commission_months ?? 0)}{" "}
        {code.active ? said.code(code.code) : null}
      </p>
      <dl className="sub-dates">
        <div><dt>{said.joined}</dt><dd>{count(code.joined)}</dd></div>
        <div><dt>{said.started}</dt><dd>{count(code.uses)}</dd></div>
      </dl>
    </Card>
  );
}

/** A month of their links' payments, and what it earned them: what counts, what still waits, what was refunded, and
 * when it was or will be paid out. */
function Earnings() {
  const [months] = useState(lastYear);
  const [month, setMonth] = useState(months[0]!);
  const { data, failed } = useKept<Statement>(`/affiliate/statement?month=${month}`);
  const said = t.affiliate;
  return (
    <Card title={said.earnings}>
      <Field label={said.month}>
        <select value={month} onChange={(event) => setMonth(event.target.value)}>
          {months.map((each) => <option key={each} value={each}>{named(each)}</option>)}
        </select>
      </Field>
      {!data ? (failed ? <p className="error">{said.statementFailed}</p> : <p className="muted" role="status">{said.reading}</p>)
        : data.owed.length ? (
          <>
            {data.owed.map((row) => (
              <div key={`${row.code_id}-${row.currency}`} className="affiliate-month">
                <h3>{row.code}</h3>
                <dl className="sub-dates">
                  <div><dt>{said.payments}</dt><dd>{count(row.payments)}</dd></div>
                  <div><dt>{said.paid}</dt><dd>{money(row.paid, row.currency)}</dd></div>
                  <div><dt>{said.earned}</dt><dd>{money(row.commission, row.currency)}</dd></div>
                  <div>
                    <dt>{said.waiting}</dt>
                    <dd>{money(row.waiting_commission, row.currency)}<small>{said.many(row.waiting)}</small></dd>
                  </div>
                  <div><dt>{said.undone}</dt><dd>{count(row.undone)}</dd></div>
                </dl>
                {row.paid_out !== null && row.paid_out_at
                  ? <p>{said.sent(money(row.paid_out, row.currency), day(row.paid_out_at))}</p> : null}
              </div>
            ))}
            {!data.final ? <p className="small muted">{said.waits(data.hold_days, day(data.final_on))}</p>
              : data.owed.some((row) => row.commission && !row.paid_out_at)
                ? <p className="small muted">{said.final(day(data.pay_by))}</p> : null}
          </>
        ) : <p className="muted">{said.nothing}</p>}
    </Card>
  );
}
