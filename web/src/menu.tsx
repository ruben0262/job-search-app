/** The menu, one at every size (owner, 2026-12-03: "a lot professional and higher quality menu ... from desktop
 * to mobile"), which `styles.css` lays out three ways: a phone's bar along the bottom, those in `TABS` and then
 * their account, their photo or initials, whose sheet has the rest (owner, 2026-12-12: "just like social media has
 * on tiktok or instagram"); a rail of every place down the side of a tablet or a phone on its side; and a laptop's
 * sidebar, every place by its whole name. At its foot the theme, the way up for a plan short of the membership,
 * and under them their account (owner, 2026-12-11: "a single container with the users name and a pfp"), whose small
 * menu holds Help and support, Discord, Settings and Sign out; on a phone all of them are in the account's sheet. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { api } from "./api";
import { DiscordSheet } from "./discord";
import { t } from "./i18n";
import { DOWN, openInstall } from "./install";
import { LOCKED, type Locked, MemberButton, lacks, openLocked } from "./membership";
import { usePhoto } from "./photo";
import { HELP, PERSON, PLACES, TABS } from "./places";
import { useBack } from "./route";
import { NETWORKS, useSocials } from "./socials";
import { Moon, Sun, useTheme } from "./theme";
import { Error, Prompt, Sheet, useAction } from "./ui";

type Place = [key: string, label: string, icon: ReactNode, short: string];
/** What is open over the page: a phone's account sheet, Discord's steps, the account's menu beside a rail or a
 * sidebar, or the question before signing out. */
type Open = "more" | "discord" | "account" | "leave" | null;

/** Discord, by its own mark (owner, 2026-12-12: "discord can get its own logo in the app"), in the menu's one
 * colour, not its own blue, and a size down: filled, it stands as large as the other pictures' lines. */
const DISCORD = <path className="filled" transform="translate(3 3) scale(0.75)" d={NETWORKS.discord?.mark} />;
/** Sign out: an arrow out of a door. */
const LEAVE = "M10 4.5H5.5v15H10M14.5 8l4 4-4 4M18.5 12H9";
/** The account's menu opens over it: a chevron up over one down. */
const UP_DOWN = "M8.5 9.5L12 6l3.5 3.5M8.5 14.5L12 18l3.5-3.5";
export const CHEVRON = <svg className="chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 6l6 6-6 6" /></svg>;

/** What each row of the account's sheet is for, in a line under its name: a page says what it does. */
const WHAT = t.menu.what;

/** The places a plan may lack, by what they need (`libs.membership.AREAS`): shown with a lock, and tapped, the
 * pop-up that says what they are instead of a page that says the same (owner, 2026-12-22: "a small lock works on
 * those pages i'd even do it to alerts as well, since there's not much to look at there"). */
const NEEDS: Record<string, Locked> = { notifications: "alerts" };
const lockOf = (key: string): Locked | null => (NEEDS[key] && lacks(NEEDS[key]) ? NEEDS[key] : null);

export function Menu({ section, admin, affiliate, applied, asking, asked, name, plan, onAdmin, onSignedOut }: {
  /** The place open: its first word of the address (`App.tsx`). */
  section: string;
  admin: boolean;
  /** An admin made them an affiliate: their page is in the menu. */
  affiliate: boolean;
  /** How many jobs they marked as applied, beside Applied in a laptop's sidebar. */
  applied: number;
  /** About you says too little: a red dot on My documents (owner, 2026-11-22), and on a phone on their account,
   * whose sheet has it. */
  asking: boolean;
  /** This phone is asked to install the app (`install.tsx`): the account's sheet has it. */
  asked: boolean;
  /** Their name and plan, on the account at the foot. */
  name: string | null;
  plan: "free" | "starter" | "member";
  /** Admin's pages, read as the pointer reaches its link. */
  onAdmin: () => void;
  onSignedOut: () => void;
}) {
  const [open, setOpen] = useState<Open>(null);
  const places = PLACES.filter(([key]) => key !== "settings" && (key !== "admin" || admin)
    && (key !== "affiliate" || affiliate));
  const settings = PLACES.find(([key]) => key === "settings") as Place;
  const discord = useSocials().some((social) => social.network === "discord");
  // The account's sheet on a phone, in groups: the places off its bar, My documents first since it left the bar
  // (owner, 2026-12-12), then My search and Alerts (owner, 2026-12-11: "My search and alerts should be first, and
  // the rest should be grouped accordingly"); then the account's own, with an affiliate's page and an admin's Admin.
  const own = ["affiliate", "admin"];
  const off = places.filter(([key]) => !TABS.includes(key) && !own.includes(key));
  const finding = [...off.filter(([key]) => key === "documents"), ...off.filter(([key]) => key !== "documents")];
  const account = [settings, ...places.filter(([key]) => own.includes(key))];
  const close = () => setOpen(null);
  return (
    <nav className="menu" aria-label={t.menu.places}>
      <div className="menu-places">
        {places.map((place) => (
          <PlaceLink key={place[0]} place={place} section={section} inMore={!TABS.includes(place[0])}
                     count={place[0] === "applied" ? applied : 0} dot={place[0] === "documents" && asking}
                     locked={lockOf(place[0])}
                     onPointerEnter={place[0] === "admin" ? onAdmin : undefined} />
        ))}
      </div>
      <div className="menu-foot">
        <ThemeSwitch />
        {/* The way up, for a plan that is not the membership (owner, 2026-12-22: "in the menu both mobile and
            desktop we could encourage users to upgrade"), under the theme and over their account (owner,
            2026-12-23: "add the button below the light and dark mode thing"). */}
        {plan !== "member" ? <MemberButton starter={plan === "starter"} className="menu-way-up" /> : null}
        <Account name={name} plan={plan} here={section === "settings" || section === "help"}
                 open={open === "account"} setOpen={setOpen}>
          <a href="/help" className="account-row" aria-current={section === "help" ? "page" : undefined}
             onClick={close}>
            <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{HELP[2]}</svg>{HELP[1]}
          </a>
          {discord ? (
            <button type="button" className="account-row" onClick={() => setOpen("discord")}>
              <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{DISCORD}</svg>Discord
            </button>
          ) : null}
          <a href="/settings" className="account-row" aria-current={section === "settings" ? "page" : undefined}
             onClick={close}>
            <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{settings[2]}</svg>{settings[1]}
          </a>
          <hr />
          <button type="button" className="account-row" onClick={() => setOpen("leave")}>
            <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={LEAVE} /></svg>
            {t.settings.signOut}
          </button>
        </Account>
      </div>
      {/* Named by its word alone: the dot's meaning is said on the row it is about, in the sheet. */}
      <button type="button" className={[...finding, ...account, HELP].some(([key]) => key === section)
        ? "place account-tab on" : "place account-tab"} aria-label={t.menu.account} aria-haspopup="dialog"
              aria-expanded={open === "more"} onClick={() => setOpen("more")}>
        <Avatar name={name} />
        <span className="place-short">{t.menu.account}</span>
        {asking ? <i className="place-dot" /> : null}
      </button>
      {/* Out of the bar, under the page's body: the bar's own rules are not the sheet's. */}
      {open === "more" ? createPortal(
        <Sheet title={t.menu.account} onClose={close} whole>
          {/* First while this phone is asked to install the app (`install.tsx`): until the app is on it, that is
              the sheet's first job (owner, 2026-11-17, and again 2026-12-11). */}
          {asked ? (
            <div className="more-group">
              <button type="button" className="more-row" onClick={() => {
                close();
                openInstall();
              }}>
                <Row icon={<path d={DOWN} />} name={t.menu.getApp} what={WHAT.app} />
                {CHEVRON}
              </button>
            </div>
          ) : null}
          {plan !== "member" ? <MemberButton starter={plan === "starter"} className="menu-way-up" onClick={close} />
            : null}
          {[finding, account].map((group) => (
            <div key={group[0]![0]} className="more-group">
              {group.map(([key, label, icon]) => {
                const locked = lockOf(key);
                return locked ? (
                  <button key={key} type="button" className="more-row" aria-haspopup="dialog" onClick={() => {
                    close();
                    openLocked(locked);
                  }}>
                    <Row icon={icon} name={label} what={WHAT[key]} />
                    {LOCKED}
                    {CHEVRON}
                  </button>
                ) : (
                  <a key={key} href={`/${key}`} className="more-row"
                     aria-current={key === section ? "page" : undefined} onClick={close}>
                    <Row icon={icon} name={label} what={WHAT[key]} />
                    {key === "documents" && asking
                      ? <i className="place-dot" role="img" aria-label={t.menu.aboutNeedsMore} /> : null}
                    {CHEVRON}
                  </a>
                );
              })}
            </div>
          ))}
          <div className="more-group">
            <a href="/help" className="more-row" aria-current={section === "help" ? "page" : undefined}
               onClick={close}>
              <Row icon={HELP[2]} name={HELP[1]} what={WHAT.help} />
              {CHEVRON}
            </a>
            {discord ? (
              <button type="button" className="more-row" onClick={() => setOpen("discord")}>
                <Row icon={DISCORD} name="Discord" what={WHAT.discord} />
                {CHEVRON}
              </button>
            ) : null}
          </div>
          <div className="more-group">
            <div className="more-theme"><ThemeSwitch /></div>
          </div>
          {/* Last, apart, and asked about before it is done: never tapped by accident (owner, 2026-12-11). */}
          <div className="more-group leave">
            <button type="button" className="more-row" onClick={() => setOpen("leave")}>
              <Row icon={<path d={LEAVE} />} name={t.settings.signOut} />
            </button>
          </div>
        </Sheet>, document.body,
      ) : null}
      {open === "discord" ? createPortal(<DiscordSheet onClose={close} />, document.body) : null}
      {open === "leave" ? createPortal(<SignOut onClose={close} onSignedOut={onSignedOut} />, document.body) : null}
    </nav>
  );
}

/** Their account, at the foot of a tablet's rail and a laptop's sidebar: their photo on this device (`photo.tsx`)
 * or their initials, their name and their plan. Tapped, a small menu over it (`children`); a tap anywhere else,
 * Escape or Back shuts it. Shut, it is hidden, not taken away: its links still say which page is open. Marked as
 * the place open while Help or Settings is. */
function Account({ name, plan, here, open, setOpen, children }: {
  name: string | null;
  plan: "free" | "starter" | "member";
  here: boolean;
  open: boolean;
  setOpen: (open: Open) => void;
  children: ReactNode;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  useBack(() => setOpen(null), open);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!wrap.current?.contains(event.target as Node)) setOpen(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(null);
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open, setOpen]);
  return (
    <div className="account" ref={wrap}>
      <div className="account-menu" id="account-menu" hidden={!open}>{children}</div>
      <button type="button" className={here ? "place account-button on" : "place account-button"}
              aria-label={t.menu.account} aria-expanded={open} aria-controls="account-menu"
              onClick={() => setOpen(open ? null : "account")}>
        <Avatar name={name} />
        <span className="account-text">
          <span className="place-name">{name ?? t.menu.account}</span>
          <span className="account-plan">{t.plans[plan]}</span>
        </span>
        <span className="place-short">{t.menu.account}</span>
        <svg className="account-more" viewBox="0 0 24 24" aria-hidden="true"><path d={UP_DOWN} /></svg>
      </button>
    </div>
  );
}

/** Them: their photo on this device (`photo.tsx`), or the first letters of their first and last names, or with no
 * name a head and shoulders. */
function Avatar({ name }: { name: string | null }) {
  const photo = usePhoto();
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  const initials = [words[0], words.length > 1 ? words[words.length - 1] : undefined]
    .map((word) => (word ? Array.from(word)[0] : "")).join("").toLocaleUpperCase();
  return (
    <span className="avatar" aria-hidden="true">
      {photo ? <img src={photo} alt="" /> : initials || <svg viewBox="0 0 24 24">{PERSON}</svg>}
    </span>
  );
}

/** Signing out, asked first (owner, 2026-12-11: "make sure users don't click the sign out button by accident"):
 * back in takes their password. From the menu and from Settings. */
export function SignOut({ onClose, onSignedOut }: { onClose: () => void; onSignedOut: () => void }) {
  const leave = useAction(async () => {
    await api.post("/auth/logout");
    onSignedOut();
  });
  return (
    <Prompt title={t.menu.signOutAsk} onClose={onClose}>
      <Error>{leave.error}</Error>
      <div className="row">
        <button type="button" disabled={leave.busy} onClick={() => void leave.run()}>{t.settings.signOut}</button>
        <button type="button" className="secondary" onClick={onClose}>{t.menu.stay}</button>
      </div>
    </Prompt>
  );
}

/** A place in the menu: its picture, its name, and the short name a phone's bar and a tablet's rail have room
 * for. Which of them shows is the stylesheet's, by the width of the screen. The place open, tapped again, goes back
 * to its top (`route.ts`). */
function PlaceLink({ place: [key, label, icon, short], section, inMore = false, count = 0, dot = false,
                     locked = null, onPointerEnter }: {
  place: Place;
  section: string;
  /** Off a phone's bar: in the account's sheet there. */
  inMore?: boolean;
  count?: number;
  dot?: boolean;
  /** What their plan lacks of it: a lock, and tapped, the pop-up instead of the page. */
  locked?: Locked | null;
  onPointerEnter?: () => void;
}) {
  const on = section === key;
  const className = `place${inMore ? " in-more" : ""}${on ? " on" : ""}`;
  const inside = (
    <>
      <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>
      <span className="place-name">{label}</span>
      <span className="place-short">{short}</span>
      {locked ? LOCKED : null}
      {count ? <span className="place-count">{count}</span> : null}
      {dot ? <i className="place-dot" role="img" aria-label={t.menu.aboutNeedsMore} /> : null}
    </>
  );
  // A button, not a link: the site takes a link's tap before anything else hears of it (`route.ts`).
  return locked ? (
    <button type="button" className={className} aria-haspopup="dialog" onClick={() => openLocked(locked)}>
      {inside}
    </button>
  ) : (
    <a href={`/${key}`} className={className} aria-current={on ? "page" : undefined} onPointerEnter={onPointerEnter}>
      {inside}
    </a>
  );
}

/** A row of the account's sheet: its picture, its name, and what it is for. */
function Row({ icon, name, what }: { icon: ReactNode; name: string; what?: string }) {
  return (
    <>
      <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>
      <span className="more-text">
        <span className="place-name">{name}</span>
        {what ? <span className="more-what">{what}</span> : null}
      </span>
    </>
  );
}

/** The theme: Light and Dark side by side, each by its picture, the one in use pressed (owner, 2026-12-11), at the
 * foot of the menu and in the account's sheet. The other grows from where it was pressed (`theme.tsx`). */
function ThemeSwitch() {
  const { choice, toggle } = useTheme();
  return (
    <div className="theme-switch" role="group" aria-label={t.menu.theme}>
      {(["light", "dark"] as const).map((side) => (
        <button key={side} type="button" aria-pressed={choice === side} aria-label={t.menu[side]}
                onClick={(event) => choice !== side && toggle(event)}>
          {side === "light" ? <Sun /> : <Moon />}
          <span className="theme-word">{t.menu[side]}</span>
        </button>
      ))}
    </div>
  );
}
