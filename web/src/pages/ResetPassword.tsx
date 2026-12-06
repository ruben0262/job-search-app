/** Forgot (ask for a link) and Reset (the link lands here: `/reset#token=…`). */
import { useState } from "react";

import { api } from "../api";
import { t } from "../i18n";
import { Error, Field, useAction, useNewPassword } from "../ui";
import { AuthShell } from "./SignIn";

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);

  const submit = useAction(async () => {
    await api.post("/auth/forgot", { email });
    setSent(true);
  });

  if (sent) {
    return (
      <AuthShell title={t.auth.checkEmail}>
        <p className="muted">{t.auth.resetSent(email)}</p>
      </AuthShell>
    );
  }

  return (
    <AuthShell title={t.auth.resetTitle}>
      <p className="muted" style={{ marginBottom: "1.75rem" }}>{t.auth.resetLede}</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit.run();
        }}
      >
        <Field label={t.auth.email}>
          <input
            type="email"
            value={email}
            autoComplete="email"
            required
            autoFocus
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Error>{submit.error}</Error>
        <button type="submit" disabled={submit.busy}>
          {submit.busy ? t.auth.sending : t.auth.sendResetLink}
        </button>
      </form>
      <p className="facts" style={{ marginTop: "2rem" }}>
        {t.auth.remembered(<a href="/signin">{t.auth.signIn}</a>)}
      </p>
    </AuthShell>
  );
}

export function ResetPassword({ onDone }: { onDone: () => void }) {
  const chosen = useNewPassword(t.auth.newPassword);
  const [done, setDone] = useState(false);

  const submit = useAction(async () => {
    const token = new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "";
    await api.post("/auth/reset", { token, new_password: chosen.check() });
    // The token is spent: out of the address, and so out of the history, a bookmark, a screen shared.
    window.history.replaceState(null, "", "/reset");
    setDone(true);
    // The reset revoked every session, so any signed-in state this app still holds is stale.
    onDone();
  });

  if (done) {
    return (
      <AuthShell title={t.auth.passwordReset}>
        <p className="muted" style={{ marginBottom: "1.75rem" }}>{t.auth.signedOutEverywhere}</p>
        <a href="/signin">
          <button>{t.auth.signIn}</button>
        </a>
      </AuthShell>
    );
  }

  return (
    <AuthShell title={t.auth.chooseNew}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit.run();
        }}
      >
        {chosen.fields}
        <Error>{submit.error}</Error>
        <button type="submit" disabled={submit.busy || !chosen.filled}>
          {submit.busy ? t.auth.setting : t.auth.setPassword}
        </button>
      </form>
      <p className="facts" style={{ marginTop: "2rem" }}>
        {t.auth.linkExpired(<a href="/forgot">{t.auth.requestAnother}</a>)}
      </p>
    </AuthShell>
  );
}
