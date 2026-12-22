/**
 * Admin → Emails (owner, 2026-12-22: "an email section"): every email the platform sends to people
 * (`libs/mail/catalogue.py`), each with a test sent to your own address, the hour the daily email goes
 * (`email_digest_hour`) and the switch of any that has one: the review request's (`review_email`). Their words
 * are `libs/mail/templates.py`.
 */
import { useState } from "react";

import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { Error, useAction } from "../ui";

type Email = Schema<"EmailRow">;
type Settings = Schema<"PlatformSettings">;

const HOURS = [6, 7, 8, 9, 10, 12, 18];

export function AdminEmails({ settings, busy, save }: {
  settings: Settings;
  busy: boolean;
  save: (key: string, value: number) => Promise<void>;
}) {
  const { data: emails } = useKept<Email[]>("/admin/emails");
  const [asked, setAsked] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const test = useAction(async (email: Email) => {
    setAsked(email.key);
    setSent(null);
    try {
      const answer = await api.post<Schema<"TestSent">>(`/admin/emails/${email.key}/test`);
      setSent(`${email.name}: sent to ${answer.to}.`);
    } finally {
      setAsked(null);
    }
  });
  const turn = useAction(save);
  const hour = settings.email_digest_hour;

  return (
    <div className="card" style={{ marginBottom: "1.5rem" }}>
      <label className="label" htmlFor="email_digest_hour">Daily email at</label>
      <span className="hint">In each person&apos;s own time.</span>
      <select id="email_digest_hour" value={hour} disabled={busy || turn.busy} style={{ maxWidth: "12rem" }}
              onChange={(event) => void turn.run("email_digest_hour", Number(event.target.value))}>
        {[...new Set([...HOURS, hour])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n}:00</option>)}
      </select>

      <div className="table-scroll" style={{ marginTop: "1.5rem" }}><table>
        <thead><tr><th>Email</th><th>Who gets it, and when</th><th>On</th><th /></tr></thead>
        <tbody>
          {(emails ?? []).map((email) => {
            const on = email.switch ? Boolean(settings[email.switch as keyof Settings]) : true;
            return (
              <tr key={email.key}>
                <td>{email.name}</td>
                <td className="small muted">{email.when}</td>
                <td>
                  {email.switch ? (
                    <input type="checkbox" role="switch" checked={on} disabled={busy || turn.busy}
                           aria-label={`${email.name} on`}
                           onChange={() => void turn.run(email.switch as string, on ? 0 : 1)} />
                  ) : "Always"}
                </td>
                <td>
                  <button type="button" className="secondary" disabled={test.busy} onClick={() => void test.run(email)}>
                    {asked === email.key ? "Sending…" : "Send me a test"}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table></div>
      {sent ? <p className="small" role="status">{sent}</p> : null}
      <Error>{test.error ?? turn.error}</Error>
    </div>
  );
}
