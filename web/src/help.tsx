/** Help and support, a page of its own at the foot of the menu, and in More on a phone (owner, 2026-12-03: "take
 * help and support away from the top as a circle button"; it was a sheet behind a "?" beside the bell since
 * 2026-11-02): the answers people look for first, then the ways to reach a person. */
import { useEffect, useState } from "react";

import { api, type Schema } from "./api";
import { DiscordSteps, WHY_DISCORD } from "./discord";
import { CHEVRON } from "./menu";
import { LEGAL_PAGES } from "./pages/LegalPage";
import { SocialMark, useSocials } from "./socials";
import { Error, Field, useAction } from "./ui";

type Receipt = Schema<"ContactReceipt">;

const ANSWERS: [string, string][] = [
  ["How are my jobs chosen?",
   "A job shows up when one of your green words is in it, and none of your red words is in its " +
   "title or company. It also has to be in a place, language and way of working you picked. You " +
   "can change all of them in My search."],
  // What a plan gives is `libs.membership.PLANS`: said here where people look, as the cards say it.
  ["How do I make a CV or a cover letter?",
   "CVs and cover letters come with a membership. Link your own AI account in Settings: sign in to Claude or " +
   "ChatGPT, or add an API key. Upload your CV in My documents, and a cover letter for cover " +
   "letters. Then tap “Make my CV” or “Make my cover letter” under any job. It is written with that account " +
   "and downloads as a PDF. If something is missing, the button tells you what."],
  // Nobody applies through the site (owner, 2026-11-06): it says so where people look first.
  ["Can I apply to jobs here?",
   "No, you apply on the job's own site, and we make that quick. Tap “Apply on …” " +
   "under the job: it opens on the site it was posted on, and you apply there. Then tap “Mark as applied”."],
  ["How do I get new jobs on my phone?",
   "Alerts come with a paid plan. On the Alerts page, make an alert for the words, companies or places you " +
   "want, then turn on notifications on this phone or connect Telegram. An alert can also send one email each " +
   "morning. All are optional, and your Jobs page fills up either way. On a phone, tap “Get the app” first: " +
   "on an iPhone, notifications only arrive through the app."],
  ["How do I stop seeing a job?",
   "Tap “Skip”. It leaves your Jobs page and does not come back, even after a refresh. Tapped it by mistake? " +
   "Tap “Undo” on the line it leaves behind."],
  ["Where are the jobs I applied to?",
   "Tap “Mark as applied” on a job. It leaves your Jobs page and is kept in Applied, even after it stops " +
   "matching your search."],
  ["I forgot my password.",
   "Sign out, then tap “Forgot your password?” on the sign-in page. We email you a link to set a new one."],
];

/** The page: the answers beside the ways to a person on a laptop, one under the other on a phone. */
export function HelpPage() {
  return (
    <>
      <h1>Help and support</h1>
      <p className="lede">The quick answers first. If yours is not here, write to us and a person replies.</p>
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
    api.get<Schema<"ContactAddress">>("/contact").then(setReach).catch(() => undefined);
  }, []);
  const discord = useSocials().find((social) => social.network === "discord");
  const send = useAction(async () => {
    setSent(await api.post<Receipt>("/contact", { subject: subject.trim(), message: message.trim() }));
    setSubject("");
    setMessage("");
  });
  const ready = subject.trim().length >= 3 && message.trim().length >= 10;

  return (
    <div className="help-page">
      <section className="help-answers" aria-labelledby="quick-answers">
        <h2 id="quick-answers" className="help-head">Quick answers</h2>
        <div className="answers">
          {ANSWERS.map(([question, answer]) => (
            <details key={question}>
              <summary>{question}</summary>
              <p>{answer}</p>
            </details>
          ))}
        </div>
        {/* The legal pages, as rows (2026-12-04): they were a line of links at the end of Settings. */}
        <h2 className="help-head">The small print</h2>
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
                <h3>Talk to the team</h3>
                <p>Your members' chat with the people who build Mahoraga.</p>
              </div>
            </div>
            <a className="button main contact-send" href={reach.channel} target="_blank" rel="noreferrer">
              Open the members' chat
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
                <h3>Join us on Discord</h3>
                <p>{WHY_DISCORD}</p>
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
              <h3>Message received</h3>
              <p>We will reply to {sent.email}.</p>
              <p className="contact-ref">Your reference <code>{sent.reference}</code></p>
              <button type="button" className="secondary" onClick={() => setSent(null)}>Write another</button>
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
                  <h3>Write to us</h3>
                  <p>A person reads every message and replies by email.</p>
                </div>
              </div>
              <Field label="Subject" hint="A few words about what it is.">
                <input value={subject} maxLength={120} onChange={(event) => setSubject(event.target.value)} />
              </Field>
              <Field label="Message"
                     hint="What you were trying to do, and what happened. Please leave out passwords and keys.">
                <textarea rows={6} value={message} maxLength={4000}
                          onChange={(event) => setMessage(event.target.value)} />
              </Field>
              <Error>{send.error}</Error>
              <button type="submit" className="main contact-send" disabled={!ready || send.busy}>
                {send.busy ? "Sending…" : "Send message"}
              </button>
            </form>
          )}
        </section>
        {reach ? (
          <p className="contact-mail">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6.5h16v11H4zM4.5 7l7.5 6 7.5-6" /></svg>
            <span>Prefer your own email app? Write to {reach.email}.</span>
            <a className="button secondary small" href={`mailto:${reach.email}`}>Email us</a>
          </p>
        ) : null}
      </div>
    </div>
  );
}
