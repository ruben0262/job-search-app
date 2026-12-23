/** Help and support, a page of its own at the foot of the menu, and in More on a phone (owner, 2026-12-03: "take
 * help and support away from the top as a circle button"; it was a sheet behind a "?" beside the bell since
 * 2026-11-02): the answers people look for first, then the ways to reach a person. */
import { useEffect, useState } from "react";

import { api, type Schema } from "./api";
import { DiscordSteps } from "./discord";
import { t } from "./i18n";
import { CHEVRON } from "./menu";
import { LEGAL_PAGES } from "./pages/LegalPage";
import { SocialMark, useSocials } from "./socials";
import { Error, Field, useAction } from "./ui";

type Receipt = Schema<"ContactReceipt">;

/** The questions shown before "Show all": the ones people ask first, which the dictionaries put first (owner,
 * 2026-12-07: "if the FAQs become long we can collapse them and offer an extension"). */
const FIRST = 6;

/** The page: the answers beside the ways to a person on a laptop, one under the other on a phone. */
export function HelpPage() {
  return (
    <>
      <h1>{t.help.title}</h1>
      <p className="lede">{t.help.lede}</p>
      <HelpAndContact />
    </>
  );
}

function HelpAndContact() {
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [sent, setSent] = useState<Receipt | null>(null);
  // Where to write, and the members' chat for an account whose plan has it (`team_access`), once it is set.
  const [reach, setReach] = useState<Schema<"ContactAddress"> | null>(null);
  useEffect(() => {
    api.get<Schema<"ContactAddress">>("/contact/address").then(setReach).catch(() => undefined);
  }, []);
  const discord = useSocials().find((social) => social.network === "discord");
  const send = useAction(async () => {
    setSent(await api.post<Receipt>("/contact", { subject: subject.trim(), message: message.trim() }));
    setSubject("");
    setMessage("");
  });
  const ready = subject.trim().length >= 3 && message.trim().length >= 10;
  const said = t.help;
  const [all, setAll] = useState(false);

  return (
    <div className="help-page">
      <section className="help-answers" aria-labelledby="quick-answers">
        <h2 id="quick-answers" className="help-head">{said.quick}</h2>
        <div className="answers" id="answers">
          {(all ? said.answers : said.answers.slice(0, FIRST)).map(([question, answer]) => (
            <details key={question}>
              <summary>{question}</summary>
              <p>{answer}</p>
            </details>
          ))}
        </div>
        {said.answers.length > FIRST ? (
          <button type="button" className="secondary small answers-more" aria-expanded={all} aria-controls="answers"
                  onClick={() => setAll(!all)}>
            {all ? said.fewer : said.all(said.answers.length)}
          </button>
        ) : null}
        {/* The legal pages, as rows (2026-12-04): they were a line of links at the end of Settings. */}
        <h2 className="help-head">{said.smallPrint}</h2>
        <div className="more-group">
          {LEGAL_PAGES.map(([name, label]) => (
            <a key={name} href={`/${name}`} className="more-row">
              <span className="more-text"><span className="place-name">{label}</span></span>
              {CHEVRON}
            </a>
          ))}
        </div>
      </section>

      <div className="help-reach">
        {/* A member's way straight to the people who build the site (owner, 2026-11-16): the chat the owner runs. */}
        {reach?.channel ? (
          <section className="contact team">
            <div className="contact-head">
              <span className="contact-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24"><path d="M4.5 5.5h15v10h-9l-4.5 3.8v-3.8h-1.5z" /></svg>
              </span>
              <div>
                <h3>{said.team}</h3>
                <p>{said.teamLede}</p>
              </div>
            </div>
            <a className="button main contact-send" href={reach.channel} target="_blank" rel="noreferrer">
              {said.openChat}
            </a>
          </section>
        ) : null}

        {/* Everybody's way to the people who build it, and to each other (owner, 2026-11-18). */}
        {discord ? (
          <section className="contact social">
            <div className="contact-head">
              <span className="contact-icon social" style={{ color: discord.colour }} aria-hidden="true">
                <SocialMark social={discord} />
              </span>
              <div>
                <h3>{said.discord}</h3>
                <p>{t.discord.why}</p>
              </div>
            </div>
            {/* Discord's link first, so the server gives their plan's role (`discord.tsx`). */}
            <DiscordSteps />
          </section>
        ) : null}

        {/* Its own card: a person at the other end, said so, and a receipt once it is sent. */}
        <section className="contact">
          {sent ? (
            <div className="contact-sent" role="status">
              <span className="contact-icon ok" aria-hidden="true">
                <svg viewBox="0 0 24 24"><path d="M6 12.5l4 4 8-8.5" /></svg>
              </span>
              <h3>{t.landing.received}</h3>
              <p>{t.landing.replyTo(sent.email)}</p>
              <p className="contact-ref">{t.landing.reference} <code>{sent.reference}</code></p>
              <button type="button" className="secondary" onClick={() => setSent(null)}>{said.writeAnother}</button>
            </div>
          ) : (
            <form onSubmit={(event) => {
              event.preventDefault();
              if (ready) void send.run();
            }}>
              <div className="contact-head">
                <span className="contact-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24"><path d="M4 6.5h16v11H4zM4.5 7l7.5 6 7.5-6" /></svg>
                </span>
                <div>
                  <h3>{said.write}</h3>
                  <p>{said.writeLede}</p>
                </div>
              </div>
              <Field label={said.subject} hint={said.subjectHint}>
                <input value={subject} maxLength={120} onChange={(event) => setSubject(event.target.value)} />
              </Field>
              <Field label={said.message} hint={said.messageHint}>
                <textarea rows={6} value={message} maxLength={4000}
                          onChange={(event) => setMessage(event.target.value)} />
              </Field>
              <Error>{send.error}</Error>
              <button type="submit" className="main contact-send" disabled={!ready || send.busy}>
                {send.busy ? t.common.sending : said.send}
              </button>
            </form>
          )}
        </section>
        {reach ? (
          <p className="contact-mail">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6.5h16v11H4zM4.5 7l7.5 6 7.5-6" /></svg>
            <span>{said.ownApp(reach.email)}</span>
            <a className="button secondary small" href={`mailto:${reach.email}`}>{said.emailUs}</a>
          </p>
        ) : null}
      </div>
    </div>
  );
}
