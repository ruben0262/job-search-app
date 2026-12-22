/** Settings: AI writing, your plan, the daily email and your account. Help, Discord and the legal pages are on the
 * Help page and in the menu (2026-12-04); alerts are a page of their own (owner, 2026-11-17). */
import { useState } from "react";

import { AiAccounts } from "../aiaccounts";
import { api, type Schema } from "../api";
import { t } from "../i18n";
import { LanguagePicker } from "../i18n/offer";
import { useKept } from "../kept";
import { MembershipCard } from "../membership";
import { SignOut } from "../menu";
import { Card, Error, Field, Prompt, useAction, useNewPassword } from "../ui";

type Account = Schema<"AccountOut">;

/** What Settings reads, as `kept.ts` keeps it: shown at once on every visit. */
export const ACCOUNT = "/account";

export function SettingsPage({ onSignedOut }: { onSignedOut: () => void }) {
  const { data: account, set } = useKept<Account>(ACCOUNT);
  const [leaving, setLeaving] = useState(false);

  const said = t.settings;
  if (!account) return <p className="muted">{said.loading}</p>;

  return (
    <>
      <h1>{said.title}</h1>
      <p className="lede">{said.lede}</p>

      <Card title={said.ai}>
        <AiAccounts />
      </Card>

      <MembershipCard />

      <DailyEmail on={account.daily_email}
                  onTurned={(daily_email) => set((now) => now && { ...now, daily_email })} />

      <Card title={t.language.label}>
        <LanguagePicker />
      </Card>

      <Card title={said.account}>
        <p>{account.email}</p>
        <Password onChanged={onSignedOut} />
        <div className="row">
          <button type="button" className="secondary" onClick={() => setLeaving(true)}>{said.signOut}</button>
          <DeleteAccount onDeleted={onSignedOut} />
        </div>
        {leaving ? <SignOut onClose={() => setLeaving(false)} onSignedOut={onSignedOut} /> : null}
      </Card>
    </>
  );
}

/** The daily email of new jobs, which everybody starts with and leaves here or from the email itself (owner,
 * 2026-12-22): its one switch (`libs/mail/unsubscribe.py`). */
function DailyEmail({ on, onTurned }: { on: boolean; onTurned: (on: boolean) => void }) {
  const turn = useAction(async (next: boolean) => {
    const answer = await api.put<Schema<"OnList">>("/account/daily-email", { daily_email: next });
    onTurned(answer.daily_email);
  });
  const said = t.settings;
  return (
    <Card title={said.dailyEmail}>
      <label className="pick">
        <input type="checkbox" role="switch" checked={on} disabled={turn.busy} onChange={() => void turn.run(!on)} />
        <span>{said.dailyEmailOn}</span>
      </label>
      <p className="small muted">{said.dailyEmailWhy}</p>
      <Error>{turn.error}</Error>
    </Card>
  );
}

function Password({ onChanged }: { onChanged: () => void }) {
  const [current, setCurrent] = useState("");
  const chosen = useNewPassword(t.auth.newPassword);
  const [done, setDone] = useState(false);
  const change = useAction(async () => {
    await api.put("/account/password", { current_password: current, new_password: chosen.check() });
    setDone(true);
    // A beat to read the sentence before the reload lands on the sign-in page.
    window.setTimeout(onChanged, 1500);
  });

  const said = t.settings;
  if (done) return <p className="small muted">{said.changed}</p>;
  return (
    <details className="fold-plain">
      <summary>{said.changePassword}</summary>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void change.run();
        }}
      >
        <Field label={said.current}>
          <input type="password" value={current} autoComplete="current-password"
                 onChange={(event) => setCurrent(event.target.value)} />
        </Field>
        {chosen.fields}
        <Error>{change.error}</Error>
        <p className="small muted">{said.everywhere}</p>
        <button type="submit" className="secondary" disabled={change.busy || !current || !chosen.filled}>
          {change.busy ? said.changing : said.change}
        </button>
      </form>
    </details>
  );
}

function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState("");
  const remove = useAction(async () => {
    await api.del("/account", { password });
    onDeleted();
  });

  const said = t.settings;
  return (
    <>
      <button type="button" className="danger" onClick={() => setAsking(true)}>
        {said.deleteMine}
      </button>
      {asking ? (
        <Prompt title={said.deleteTitle} onClose={() => setAsking(false)}>
            <p className="small muted">{said.deleteBody}</p>
            <Field label={said.typePassword}>
              <input type="password" value={password} autoFocus autoComplete="current-password"
                     onChange={(event) => setPassword(event.target.value)}
                     onKeyDown={(event) => {
                       if (event.key === "Enter" && password && !remove.busy) void remove.run();
                     }} />
            </Field>
            <Error>{remove.error}</Error>
            <div className="row">
              <button type="button" className="danger" disabled={remove.busy || !password}
                      onClick={() => void remove.run()}>
                {remove.busy ? t.common.deleting : said.forGood}
              </button>
              <button type="button" className="secondary" onClick={() => setAsking(false)}>
                {said.keep}
              </button>
            </div>
        </Prompt>
      ) : null}
    </>
  );
}
