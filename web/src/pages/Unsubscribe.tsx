/** "Stop these emails" in an email lands here: `/unsubscribe#u=…&t=…`, the account and the tag that proves the link
 * is ours after the `#` (`route.ts`; `libs/mail/unsubscribe.py`). A mail app that opens the link in
 * `List-Unsubscribe` instead of posting to it brings them in the query. One button, never on its own as the page
 * opens: mail scanners open every link in an email, and would take people off the list unasked. */
import { useState } from "react";

import { api } from "../api";
import { t } from "../i18n";
import { Error, useAction } from "../ui";
import { AuthShell } from "./SignIn";

export function Unsubscribe() {
  const [done, setDone] = useState(false);
  const link = new URLSearchParams(window.location.hash.slice(1) || window.location.search);
  const said = t.unsubscribe;
  const stop = useAction(async () => {
    await api.post(`/unsubscribe?${new URLSearchParams({ u: link.get("u") ?? "", t: link.get("t") ?? "" })}`);
    setDone(true);
  });

  if (done) {
    return (
      <AuthShell title={said.doneTitle}>
        <p className="muted">{said.done}</p>
        <p className="muted">{said.again}</p>
        <a className="button secondary" href="/settings">{said.settings}</a>
      </AuthShell>
    );
  }
  return (
    <AuthShell title={said.title}>
      <p className="muted">{said.lede}</p>
      <Error>{stop.error}</Error>
      <button type="button" disabled={stop.busy} onClick={() => void stop.run()}>
        {stop.busy ? said.stopping : said.stop}
      </button>
    </AuthShell>
  );
}
