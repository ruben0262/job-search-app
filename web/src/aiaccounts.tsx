/** Your AI accounts, in Settings (owner, 2026-11-09), and in the sheet a Make button opens when there is none
 * (2026-12-04): what writes your CVs and cover letters. Sign in to
 * your own Claude or ChatGPT account, or add an API key. Link as many as you like; one is in use, and
 * switching one on switches the others off. Nothing of a key or a sign-in is ever shown back: each is its
 * name and when it was linked. Gemini is not offered (owner, 2026-11-22: "its not configured and it probably
 * won't be").
 *
 * Said in the order someone new needs it (owner, 2026-11-10: "so people understand what this section
 * is"): what it is for, the ones linked, and the ways to link one, each by its provider's mark. */
import { useEffect, useRef, useState } from "react";

import { ApiError, api, type Schema } from "./api";
import { count, locale, said, t } from "./i18n";
import { keep, readAhead, useKept } from "./kept";
import { Error, Field, Prompt, useAction } from "./ui";

type Accounts = Schema<"AiAccounts">;
type Account = Schema<"AiAccount">;
type LoginKind = "claude_login" | "codex_login";
type KeyKind = "claude_api" | "openai_api";

/** What this card reads, as `kept.ts` keeps it. */
export const AI_ACCOUNTS = "/ai-accounts";

const SIGN_IN: Record<LoginKind, { name: string; who: string; page: string }> = {
  claude_login: { name: "Claude", who: t.ai.who.claude_login, page: "Claude" },
  codex_login: { name: "ChatGPT", who: t.ai.who.codex_login, page: "OpenAI" },
};

/** The two providers, and which each account kind is. A Gemini account linked before has no mark. */
export type Provider = "anthropic" | "openai";
const PROVIDER: Partial<Record<Account["kind"], Provider>> = {
  claude_login: "anthropic", claude_api: "anthropic", codex_login: "openai", openai_api: "openai",
};

/** Each provider's own mark, so the one they use is found at a glance: Claude's in its orange, OpenAI's
 * in the text colour (its guidelines ask for black or white). The shapes are Simple Icons'. On each sign-in
 * and on each account linked (owner, 2026-11-10), and beside "ChatGPT or Claude" on the landing page's
 * comparison (owner, 2026-12-12). */
export function ProviderMark({ provider }: { provider?: Provider }) {
  return provider === "anthropic" ? (
    <svg viewBox="0 0 24 24"><path fill="#D97757" d="m4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z" /></svg>
  ) : provider === "openai" ? (
    <svg viewBox="0 0 24 24"><path fill="currentColor" d="M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z" /></svg>
  ) : null;
}

/** An account's provider's mark, on a tile of its own. */
function Mark({ kind }: { kind: Account["kind"] }) {
  return <span className="ai-mark" aria-hidden="true"><ProviderMark provider={PROVIDER[kind]} /></span>;
}

const KEYS: Record<KeyKind, [string, string, string]> = {
  claude_api: [...t.ai.keys.claude_api, "sk-ant-…"],
  openai_api: [...t.ai.keys.openai_api, "sk-…"],
};

/** The least a switch takes to say it has switched, so it is seen to move (owner, 2026-11-10: "we
 * cannot properly see if they switch at all"). The knob's own glide is in `styles.css`. */
const SWITCH_MS = 900;

const linked = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" });
const again = new Intl.DateTimeFormat(locale, { weekday: "short", hour: "2-digit", minute: "2-digit" });

/** Where an account's plan limits are read: a Claude sign-in's (owner, 2026-11-14) and a ChatGPT one's
 * (2026-11-19), as the server says in `plan_limits`. An API key has no plan. */
const limitsOf = (account: Account) => `${AI_ACCOUNTS}/${account.id}/limits`;

/** Every plan's limits read before Settings opens, so they are there at once (owner, 2026-11-19: "faster"). */
export function readLimitsAhead(): void {
  api.get<Accounts>(AI_ACCOUNTS).then((list) => {
    keep(AI_ACCOUNTS, list);
    readAhead(list.accounts.filter((each) => each.plan_limits).map(limitsOf));
  }).catch(() => undefined);
}

/** What the account in use has left, said as a document is ready: its plan's limits, read again then, or
 * what the document cost an API key (owner, 2026-11-19). */
export function InUse({ tokens }: { tokens?: number | null }) {
  const { data } = useKept<Accounts>(AI_ACCOUNTS);
  const account = data?.accounts.find((each) => each.in_use);
  if (!account) return null;
  if (account.plan_limits) return <PlanLimits account={account} named />;
  return tokens ? <span className="ai-limits small muted">{t.ai.used(count(tokens), said(account.label))}</span> : null;
}

/** Where a plan's limits stand: the 5-hour one and the weekly one (owner, 2026-11-14), as the provider's
 * own usage page gives them. Asked when the card opens, and drawn at once from what was read ahead. A
 * sign-in not used for some hours has none to show until the next document is made with it, and says so. */
function PlanLimits({ account, named }: { account: Account; named?: boolean }) {
  const { data } = useKept<Schema<"Limits">>(limitsOf(account));
  if (!data) return null;
  if (!data.windows.length) {
    return named ? null : <span className="small muted">{t.ai.limitsLater}</span>;
  }
  return (
    <span className="ai-limits">
      {data.windows.map((each) => (
        <span key={each.id} className="small muted ai-limit">
          <span>
            {named ? `${SIGN_IN[account.kind as LoginKind].name} ` : ""}{t.ai.windows[each.id] ?? each.label}:{" "}
            <strong>{t.ai.percentUsed(Math.round(each.percent))}</strong>
            {each.resets_at ? t.ai.startsAgain(again.format(new Date(each.resets_at))) : ""}
          </span>
          <span className="storage-bar" aria-hidden="true">
            <span style={{ width: `${Math.min(each.percent, 100)}%` }} className={each.percent >= 90 ? "full" : ""} />
          </span>
        </span>
      ))}
    </span>
  );
}
const wait = (ms: number) => new Promise((done) => window.setTimeout(done, ms));

/** A tab opened in the click itself, or Safari blocks it; the sign-in sends it to the provider's page. */
function openTab(): Window | null {
  const tab = window.open("", "_blank");
  if (!tab) return null;
  tab.opener = null;
  tab.document.title = t.ai.opening;
  tab.document.body.textContent = t.ai.openingPage;
  return tab;
}

export function AiAccounts({ onLinked }: {
  /** One was linked, by a sign-in or a key, and is in use: what a Make button was waiting for. Given, the sheet
   * says what this is for, so the lead line is left out. */
  onLinked?: () => void;
} = {}) {
  const { data, set } = useKept<Accounts>(AI_ACCOUNTS);
  const [signing, setSigning] = useState<{ kind: LoginKind; tab: Window | null } | null>(null);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Account | null>(null);
  // The one switch on its way, shown moving before the list says it has moved.
  const [moving, setMoving] = useState<{ id: string; on: boolean } | null>(null);
  // Every change answers with the list as it now is: one in use is what a Make button waits for.
  const changed = (next: Accounts) => {
    set(() => next);
    if (next.accounts.some((each) => each.in_use)) onLinked?.();
  };
  const switchTo = useAction(async (account: Account, on: boolean) => {
    setMoving({ id: account.id, on });
    try {
      const [next] = await Promise.all([api.put<Accounts>(`${AI_ACCOUNTS}/${account.id}`, { in_use: on }),
                                        wait(SWITCH_MS)]);
      changed(next);
    } finally {
      setMoving(null);
    }
  });
  const remove = useAction(async (account: Account) => {
    setRemoving(null);
    changed(await api.del<Accounts>(`${AI_ACCOUNTS}/${account.id}`));
  });

  if (!data) return <p className="muted small">{t.common.loading}</p>;
  return (
    <>
      {onLinked ? null : (
        <p className="ai-lead">{t.ai.lead(<strong>{t.card.make.cv}</strong>)}</p>
      )}

      {data.accounts.length ? (
        <>
          <ul className="ai-accounts" aria-label={t.ai.linkedList}>
            {data.accounts.map((account) => {
              const going = moving?.id === account.id ? moving : null;
              return (
                <li key={account.id} className={account.in_use ? "in-use" : undefined}>
                  <Mark kind={account.kind} />
                  <span className="ai-account-name">
                    <strong>{said(account.label)}</strong>
                    <span className="small muted">
                      {account.kind.endsWith("_api") ? t.ai.apiKey : t.ai.signedIn}
                      {t.ai.linkedOn(linked.format(new Date(account.linked_at)))}
                    </span>
                    {/* The models its provider writes with, picked by us, not by them (owner, 2026-11-10); a CV's
                        and a letter's may differ (2026-11-30). */}
                    <span className="small muted">
                      {account.cv_model === account.cover_model ? t.ai.writesWith(<code>{account.cv_model}</code>)
                        : t.ai.writesBoth(<code>{account.cv_model}</code>, <code>{account.cover_model}</code>)}
                    </span>
                    {account.plan_limits ? <PlanLimits account={account} /> : null}
                  </span>
                  <label className="ai-switch">
                    {/* Not disabled while one moves, which would grey every switch out: a click then is
                        simply not taken. */}
                    <input type="checkbox" role="switch" aria-label={t.ai.use(said(account.label))}
                           checked={going ? going.on : account.in_use}
                           onChange={(event) => {
                             if (!moving) void switchTo.run(account, event.target.checked);
                           }} />
                    <span className={going ? "ai-switch-word moving" : "ai-switch-word"}>
                      {going ? (going.on ? t.ai.turningOn : t.ai.turningOff) : account.in_use ? t.ai.inUse : t.ai.off}
                    </span>
                  </label>
                  <button type="button" className="secondary small" disabled={remove.busy}
                          onClick={() => setRemoving(account)}>
                    {t.common.remove}
                  </button>
                </li>
              );
            })}
          </ul>
          {data.accounts.length > 1 ? (
            <p className="small muted">{t.ai.oneAtATime}</p>
          ) : null}
        </>
      ) : null}
      <Error>{switchTo.error ?? remove.error}</Error>

      {/* A sign-in goes on in the place of the ways to link one, not in a box over the page (2026-12-04). */}
      {signing ? (
        <SignIn kind={signing.kind} tab={signing.tab} onClose={() => setSigning(null)} onLinked={(next) => {
          setSigning(null);
          changed(next);
        }} />
      ) : (
        <>
          <h3 className="ai-heading">{data.accounts.length ? t.ai.linkAnother : t.ai.linkYours}</h3>
          <div className="ai-providers">
            {(Object.keys(SIGN_IN) as LoginKind[]).map((kind) => (
              <button key={kind} type="button" className="secondary ai-provider"
                      aria-label={t.ai.signInWith(SIGN_IN[kind].name)}
                      onClick={() => setSigning({ kind, tab: openTab() })}>
                <Mark kind={kind} />
                <span className="ai-provider-text">
                  <strong>{SIGN_IN[kind].name}</strong>
                  <span className="small muted">{SIGN_IN[kind].who}</span>
                  <span className="ai-provider-go" aria-hidden="true">{t.ai.signIn}</span>
                </span>
              </button>
            ))}
          </div>
          <p className="small muted">{t.ai.privacy}</p>

          <details className="fold-plain" open={adding} onToggle={(event) => setAdding(event.currentTarget.open)}>
            <summary>{t.ai.useKey}</summary>
            <p className="small muted">{t.ai.forDevelopers}</p>
            {adding ? <AddKey onAdded={(next) => {
              setAdding(false);
              changed(next);
            }} /> : null}
          </details>
        </>
      )}

      {removing ? (
        <Prompt title={t.ai.removeTitle(said(removing.label))} onClose={() => setRemoving(null)}>
          <p className="small muted">{t.ai.removeBody}</p>
          <div className="row">
            <button type="button" className="danger" autoFocus onClick={() => void remove.run(removing)}>
              {t.ai.removeIt}
            </button>
            <button type="button" className="secondary" onClick={() => setRemoving(null)}>{t.settings.keep}</button>
          </div>
        </Prompt>
      ) : null}
    </>
  );
}

/** An API key: checked with its provider before it is kept, and in use from then on. */
function AddKey({ onAdded }: { onAdded: (next: Accounts) => void }) {
  const [kind, setKind] = useState<KeyKind>("claude_api");
  const [value, setValue] = useState("");
  const save = useAction(async (anyway: boolean) => {
    onAdded(await api.post<Accounts>(`${AI_ACCOUNTS}/keys`, { kind, value: value.trim(), allow_unvalidated: anyway }));
    setValue("");
  });
  const [label, hint, placeholder] = KEYS[kind];
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      void save.run(false);
    }}>
      <Field label={t.ai.which}>
        <select value={kind} onChange={(event) => setKind(event.target.value as KeyKind)}>
          {(Object.keys(KEYS) as KeyKind[]).map((each) => <option key={each} value={each}>{KEYS[each][0]}</option>)}
        </select>
      </Field>
      <Field label={label} hint={hint}>
        <input type="password" value={value} placeholder={placeholder} autoComplete="off"
               onChange={(event) => setValue(event.target.value)} />
      </Field>
      <Error>{save.error}</Error>
      <div className="row">
        <button type="submit" disabled={save.busy || value.trim().length < 8}>
          {save.busy ? t.ai.checkingIt : t.ai.addKey}
        </button>
        {/* An outage at the provider must not stop someone linking a key they know is right. */}
        {save.error ? (
          <button type="button" className="secondary small" disabled={save.busy} onClick={() => void save.run(true)}>
            {t.ai.anyway}
          </button>
        ) : null}
      </div>
    </form>
  );
}

/** "ended": the provider turned the code down, or the sign-in ran out; only a new link carries on. */
type Phase = "starting" | "waiting" | "finishing" | "ended" | "done";

/** One sign-in, from opening the provider's page to the account being linked, in the place of the ways to link
 * one. Claude shows a code to paste back here; ChatGPT shows one here, to enter on OpenAI's page, and this waits
 * for it. Gone before it is done (Cancel, or the sheet it is in closed), the sign-in is called off. */
function SignIn({ kind, tab, onClose, onLinked }: {
  kind: LoginKind;
  /** The tab opened in the click, which the sign-in page goes into. */
  tab: Window | null;
  onClose: () => void;
  onLinked: (next: Accounts) => void;
}) {
  const [phase, setPhase] = useState<Phase>("starting");
  const [started, setStarted] = useState<Schema<"SignInStarted"> | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const opened = useRef(tab);
  const now = useRef({ started, phase });
  now.current = { started, phase };
  const { name, page } = SIGN_IN[kind];
  const pasted = kind !== "codex_login";

  const begin = async () => {
    setError(null);
    setCode("");
    setStarted(null);
    setPhase("starting");
    try {
      const body = await api.post<Schema<"SignInStarted">>(`${AI_ACCOUNTS}/signin/${kind}`, {});
      setStarted(body);
      setPhase("waiting");
      if (opened.current && !opened.current.closed) opened.current.location.replace(body.url);
    } catch (caught) {
      opened.current?.close();
      setPhase("ended");
      setError(caught instanceof ApiError ? caught.detail : t.ai.couldNotStart);
    }
  };

  // Once, when the sheet opens.
  useEffect(() => {
    void begin();
  }, []);

  // A refusal says whether the same link still takes a code (400) or the sign-in has ended (410).
  const refused = (caught: unknown) => {
    const gone = !(caught instanceof ApiError) || caught.status === 410;
    setPhase(gone ? "ended" : "waiting");
    setError(caught instanceof ApiError ? caught.detail : t.ai.stopped);
  };

  const finish = async (typed: string | null) => {
    if (!started) return null;
    const result = await api.post<Schema<"SignInResult">>(`${AI_ACCOUNTS}/signin/${kind}/finish`,
                                                           { session_id: started.session_id, code: typed });
    return result.status === "done" ? result.accounts ?? null : null;
  };

  const done = (next: Accounts) => {
    setPhase("done");
    // Held a moment, so the confirmation is read rather than flashed.
    window.setTimeout(() => onLinked(next), 1200);
  };

  // ChatGPT: ask until OpenAI's page has been given the code. Each ask waits up to twenty seconds there.
  useEffect(() => {
    if (pasted || phase !== "waiting" || !started) return;
    let live = true;
    const ask = async () => {
      while (live) {
        try {
          const next = await finish(null);
          if (next) {
            if (live) done(next);
            return;
          }
        } catch (caught) {
          if (live) refused(caught);
          return;
        }
      }
    };
    void ask();
    return () => {
      live = false;
    };
  }, [pasted, phase, started]);

  const submit = async () => {
    if (!code.trim()) return;
    setError(null);
    setPhase("finishing");
    try {
      const next = await finish(code.trim());
      if (next) done(next);
      else setPhase("waiting");
    } catch (caught) {
      refused(caught);
    }
  };

  const again = () => {
    opened.current = openTab();
    void begin();
  };

  // However it goes away: one left half done is not left waiting at the server.
  useEffect(() => () => {
    const { started: was, phase: at } = now.current;
    if (was && at !== "done" && at !== "ended") {
      void api.post(`${AI_ACCOUNTS}/signin/cancel`, { session_id: was.session_id });
    }
  }, []);

  const title = phase === "starting" ? t.ai.openingName(name) : phase === "done" ? t.ai.isLinked(name)
    : phase === "ended" ? t.ai.didNotWork : t.ai.signInTo(name);
  return (
    <section className="ai-signin" aria-label={title}>
      <h3 className="ai-heading">{title}</h3>
      {phase === "starting" ? (
        <p className="small muted">{t.ai.gettingReady}</p>
      ) : phase === "done" ? (
        <p className="ai-linked">{t.ai.nowInUse}</p>
      ) : phase === "ended" ? null : (
        <ol className="ai-steps">
          <li>
            {pasted ? t.ai.approveOn(page) : t.ai.signInOn(page)}
            {started ? (
              <span className="small muted">{t.ai.notThere}
                <a className="button secondary small" href={started.url} target="_blank" rel="noopener noreferrer">
                  {t.ai.openHere}
                </a>
              </span>
            ) : null}
          </li>
          {pasted ? (
            <>
              <li>{t.ai.showsCode(page)}</li>
              <li>
                <Field label={t.ai.pasteCode}>
                  <input value={code} autoFocus autoComplete="off" spellCheck={false}
                         disabled={phase === "finishing"}
                         onChange={(event) => setCode(event.target.value)}
                         onKeyDown={(event) => {
                           if (event.key === "Enter") void submit();
                         }} />
                </Field>
              </li>
            </>
          ) : (
            <>
              <li>
                {t.ai.typeCode}
                <span className="row">
                  <span className="device-code" aria-label={t.ai.theCode}>{started?.code}</span>
                  <button type="button" className="secondary small" onClick={() => {
                    if (started?.code) void navigator.clipboard?.writeText(started.code).then(() => setCopied(true));
                  }}>
                    {copied ? t.ai.copied : t.ai.copy}
                  </button>
                </span>
              </li>
              <li className="muted">{t.ai.waitingFor(page)}</li>
            </>
          )}
        </ol>
      )}
      {error ? <p className="error">{error}</p> : null}
      {phase !== "done" ? (
        <div className="row">
          <button type="button" className="secondary" onClick={onClose}>{t.common.cancel}</button>
          {phase === "ended" ? (
            <button type="button" onClick={again}>{t.ai.newLink}</button>
          ) : pasted ? (
            <button type="button" disabled={phase !== "waiting" || !code.trim()} onClick={() => void submit()}>
              {phase === "finishing" ? t.ai.checking : t.ai.linkIt}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
