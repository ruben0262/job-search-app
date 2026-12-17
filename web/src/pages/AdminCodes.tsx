/** Admin → Codes (owner, 2026-12-17): discount codes, made here and kept at Stripe, and the affiliates who hand
 * them out, with what each is owed for a month and whether it was paid (`services/api/codes_routes.py`). Who is an
 * affiliate is a switch on the account's page in Admin; their own page shows them the same numbers. */
import { useState } from "react";

import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { PLAN_NAMES, money } from "../membership";
import { day } from "../time";
import { Error, useAction } from "../ui";

type Code = Schema<"Code">;
type Codes = Schema<"Codes">;
type NewCode = Schema<"NewCode">;
type Statement = Schema<"Statement">;

const LASTS: Record<NewCode["duration"], string> = {
  once: "Its first payment", repeating: "Some months", forever: "Every payment",
};

/** "20% off for 3 months". */
function takesOff(code: Code): string {
  const lasts = code.duration === "repeating" ? `for ${code.months} months`
    : code.duration === "once" ? "the first payment" : "every payment";
  return `${code.percent_off}% off ${lasts}`;
}

/** "30% for 12 months", "30% for as long as they pay". */
function earns(code: Code): string {
  if (!code.affiliate) return "—";
  return `${code.affiliate}: ${code.commission_percent}% ${code.commission_months ? `for ${code.commission_months} months`
    : "for as long as they pay"}`;
}

/** Last month, as `<input type="month">` writes it: the one whose statement is asked for most. */
function lastMonth(): string {
  const now = new Date();
  const then = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  return then.toISOString().slice(0, 7);
}

export function AdminCodes() {
  const kept = useKept<Codes>("/admin/codes");
  const end = useAction(async (code: Code) => {
    if (!window.confirm(`Nobody can use ${code.code} from now on. Who used it keeps its discount. End it?`)) return;
    const ended = await api.post<Code>(`/admin/codes/${code.id}/end`);
    kept.set((now) => now && { ...now, codes: now.codes.map((each) => (each.id === ended.id ? ended : each)) });
  });
  return (
    <div className="subs">
      <h2>Codes</h2>
      <section className="card">
        <h2>Every code</h2>
        <p className="hint">
          People type one in the payment form, or come by an affiliate's link, which puts it there. Ending one stops new
          uses only.
        </p>
        {kept.failed && !kept.data ? <p className="error">Could not read the codes from Stripe.</p>
          : !kept.data ? <p className="muted">Loading…</p>
            : kept.data.codes.length ? (
              <div className="table-scroll">
                <table className="subs-table">
                  <thead>
                    <tr>
                      <th scope="col">Code</th>
                      <th scope="col">Takes off</th>
                      <th scope="col">Plans</th>
                      <th scope="col">Used</th>
                      <th scope="col">Affiliate</th>
                      <th scope="col" aria-label="End" />
                    </tr>
                  </thead>
                  <tbody>
                    {kept.data.codes.map((code) => (
                      <tr key={code.id} className={code.active ? undefined : "muted"}>
                        <td><code>{code.code}</code>{code.active ? "" : " · ended"}</td>
                        <td>{takesOff(code)}{code.first_time_only ? ", first-time payers" : ""}</td>
                        <td>{code.plans.map((plan) => PLAN_NAMES[plan as keyof typeof PLAN_NAMES] ?? plan).join(", ")}</td>
                        <td>
                          {code.uses}{code.max_uses ? ` of ${code.max_uses}` : ""}
                          {code.ends_at ? ` · until ${day(code.ends_at)}` : ""}
                          {code.link ? <><br />{code.joined} signed up</> : null}
                        </td>
                        <td>{earns(code)}{code.link ? <><br /><code>{code.link}</code></> : null}</td>
                        <td>
                          {code.active ? (
                            <button type="button" className="secondary" disabled={end.busy}
                                    onClick={() => void end.run(code)}>End</button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="muted">No codes yet.</p>}
        <Error>{end.error}</Error>
      </section>
      <MakeCode affiliates={kept.data?.affiliates ?? []}
                made={(code) => kept.set((now) => now && { ...now, codes: [code, ...now.codes] })} />
      <Owed />
    </div>
  );
}

const BLANK: NewCode = { code: "", percent_off: 10, duration: "once", plans: ["member"], first_time_only: false };

/** A new code, made at Stripe by the site. An affiliate's carries whose account it is and what they earn. */
function MakeCode({ affiliates, made }: { affiliates: Codes["affiliates"]; made: (code: Code) => void }) {
  const [form, setForm] = useState<NewCode>(BLANK);
  const [partner, setPartner] = useState(false);
  const make = useAction(async () => {
    const body: NewCode = {
      ...form, months: form.duration === "repeating" ? form.months ?? 3 : null,
      ...(partner ? { commission_percent: form.commission_percent ?? 20, commission_months: form.commission_months ?? 12 }
        : { affiliate: null, commission_percent: null, commission_months: null }),
    };
    made(await api.post<Code>("/admin/codes", body));
    setForm(BLANK);
    setPartner(false);
  });
  const set = (change: Partial<NewCode>) => setForm((now) => ({ ...now, ...change }));
  const number = (value: string) => (value === "" ? null : Number(value));
  return (
    <section className="card">
      <h2>New code</h2>
      <form className="plan-facts" onSubmit={(event) => { event.preventDefault(); void make.run(); }}>
        <label>
          <span className="label">Code</span>
          <input required value={form.code} maxLength={20} placeholder="SPRING20" disabled={make.busy}
                 onChange={(event) => set({ code: event.target.value.toUpperCase() })} />
          <span className="hint">3 to 20 letters, digits, - or _.</span>
        </label>
        <label>
          <span className="label">Takes off</span>
          <input type="number" min={1} max={100} required value={form.percent_off} disabled={make.busy}
                 onChange={(event) => set({ percent_off: Number(event.target.value) })} />
          <span className="hint">Per cent of the price.</span>
        </label>
        <label>
          <span className="label">For</span>
          <select value={form.duration} disabled={make.busy}
                  onChange={(event) => set({ duration: event.target.value as NewCode["duration"] })}>
            {Object.entries(LASTS).map(([key, words]) => <option key={key} value={key}>{words}</option>)}
          </select>
          {form.duration === "repeating" ? (
            <input type="number" min={1} max={36} required aria-label="Months" value={form.months ?? 3}
                   disabled={make.busy} onChange={(event) => set({ months: Number(event.target.value) })} />
          ) : null}
          <span className="hint">The first payment is the one after any free trial.</span>
        </label>
        <div role="group" aria-labelledby="code-plans">
          <span className="label" id="code-plans">Plans</span>
          {(["member", "starter"] as const).map((plan) => (
            <label key={plan} className="row">
              <input type="checkbox" checked={form.plans.includes(plan)} disabled={make.busy}
                     onChange={(event) => set({ plans: event.target.checked ? [...form.plans, plan]
                       : form.plans.filter((each) => each !== plan) })} />
              {PLAN_NAMES[plan]}
            </label>
          ))}
        </div>
        <label>
          <span className="label">Uses at most</span>
          <input type="number" min={1} value={form.max_uses ?? ""} placeholder="No limit" disabled={make.busy}
                 onChange={(event) => set({ max_uses: number(event.target.value) })} />
        </label>
        <label>
          <span className="label">Last day</span>
          <input type="date" value={form.last_day ?? ""} disabled={make.busy}
                 onChange={(event) => set({ last_day: event.target.value || null })} />
          <span className="hint">Empty: until it is ended.</span>
        </label>
        <div role="group" aria-labelledby="code-who">
          <span className="label" id="code-who">Who can use it</span>
          <label className="row">
            <input type="checkbox" checked={form.first_time_only} disabled={make.busy}
                   onChange={(event) => set({ first_time_only: event.target.checked })} />
            Only people who never paid before
          </label>
        </div>
        <div role="group" aria-labelledby="code-affiliate">
          <span className="label" id="code-affiliate">Affiliate</span>
          <label className="row">
            <input type="checkbox" checked={partner} disabled={make.busy}
                   onChange={(event) => setPartner(event.target.checked)} />
            An affiliate hands it out
          </label>
          {partner ? (
            <>
              <select required aria-label="Affiliate's account" value={form.affiliate ?? ""} disabled={make.busy}
                      onChange={(event) => set({ affiliate: event.target.value || null })}>
                <option value="">Their account…</option>
                {affiliates.map((each) => <option key={each.id} value={each.id}>{each.email}</option>)}
              </select>
              <span className="hint">
                {affiliates.length ? "Somebody missing?" : "Nobody is an affiliate yet."} Turn Affiliate on, on their
                page in Accounts.
              </span>
              <label className="row">
                <input type="number" min={1} max={100} required value={form.commission_percent ?? 20}
                       disabled={make.busy} onChange={(event) => set({ commission_percent: Number(event.target.value) })} />
                % of each payment, less tax
              </label>
              <label className="row">
                <input type="number" min={0} max={120} required value={form.commission_months ?? 12}
                       disabled={make.busy} onChange={(event) => set({ commission_months: Number(event.target.value) })} />
                months from when it is used
              </label>
              <span className="hint">
                0 months: as long as they pay. Agree these with them in writing first, as the Affiliate Terms say.
              </span>
            </>
          ) : null}
        </div>
        <div>
          <button type="submit" disabled={make.busy || !form.plans.length}>Make the code</button>
          <Error>{make.error}</Error>
        </div>
      </form>
    </section>
  );
}

/** What each affiliate's code earned on a month's payments, worked out from Stripe when asked, and marked as paid
 * once the money is sent, which their page then says. */
function Owed() {
  const [month, setMonth] = useState(lastMonth);
  const kept = useKept<Statement>(`/admin/codes/statement?month=${month}`);
  const statement = kept.data;
  const pay = useAction(async (row: Statement["owed"][number], on: boolean) => {
    const sum = money(on ? row.commission : row.paid_out ?? 0, row.currency);
    if (!window.confirm(on ? `You have sent ${row.affiliate} ${sum} for ${month}? Their page will say it was paid.`
      : `${sum} to ${row.affiliate} for ${month} was not paid after all? Their page will stop saying so.`)) return;
    const now = await api.put<Statement>("/admin/codes/paid",
                                         { code_id: row.code_id, month, currency: row.currency, on });
    kept.set(() => now);
  });
  return (
    <section className="card">
      <h2>What affiliates are owed</h2>
      <label className="row">
        <span className="label">Month</span>
        <input type="month" value={month} max={new Date().toISOString().slice(0, 7)}
               onChange={(event) => event.target.value && setMonth(event.target.value)} />
      </label>
      {kept.failed && !statement ? <p className="error">Could not read the month's payments from Stripe.</p>
        : !statement ? <p className="muted">Reading the month's payments from Stripe…</p> : (
          <>
            <p className="hint">
              {statement.final ? `Final. Pay these by ${day(statement.pay_by)}, then mark each one.`
                : `Not final until ${day(statement.final_on)}: a payment counts once it has stood `
                  + `${statement.hold_days} days without a refund or a dispute.`}
            </p>
            {statement.owed.length ? (
              <div className="table-scroll">
                <table className="subs-table">
                  <thead>
                    <tr>
                      <th scope="col">Affiliate</th>
                      <th scope="col">Payments</th>
                      <th scope="col">Paid, less tax</th>
                      <th scope="col">Owed</th>
                      <th scope="col">Still waiting</th>
                      <th scope="col">Refunded</th>
                      <th scope="col">Paid out</th>
                    </tr>
                  </thead>
                  <tbody>
                    {statement.owed.map((row) => (
                      <tr key={`${row.code_id}-${row.currency}`}>
                        <td>{row.affiliate} <span className="muted">· {row.code}</span></td>
                        <td>{row.payments}</td>
                        <td>{money(row.paid, row.currency)}</td>
                        <td><strong>{money(row.commission, row.currency)}</strong></td>
                        <td>{row.waiting ? `${row.waiting}, ${money(row.waiting_commission, row.currency)}` : "—"}</td>
                        <td>{row.undone || "—"}</td>
                        <td>
                          {row.paid_out_at ? `${money(row.paid_out ?? 0, row.currency)}, ${day(row.paid_out_at)} ` : null}
                          {row.paid_out_at || (statement.final && row.commission) ? (
                            <button type="button" className="secondary" disabled={pay.busy}
                                    onClick={() => void pay.run(row, !row.paid_out_at)}>
                              {row.paid_out_at ? "Not paid" : "Mark as paid"}
                            </button>
                          ) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="muted">No payments from an affiliate's code that month.</p>}
            <Error>{pay.error}</Error>
          </>
        )}
    </section>
  );
}
