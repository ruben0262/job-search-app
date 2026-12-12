/** The menu, one at every size (owner, 2026-12-03: "a lot professional and higher quality menu ... from desktop
 * to mobile"), which `styles.css` lays out three ways: a phone's bar along the bottom, those in `TABS` and More
 * for the rest (owner, 2026-11-17); a rail of every place down the side of a tablet or a phone on its side; and a
 * laptop's sidebar, every place by its whole name. At its foot the theme, and under it their account (owner,
 * 2026-12-11: "a single container with the users name and a pfp"), whose small menu holds Help and support,
 * Discord, Settings and Sign out; on a phone all of them are in More. */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { api } from "./api";
import { DiscordSheet } from "./discord";
import { t } from "./i18n";
import { DOWN, openInstall } from "./install";
import { usePhoto } from "./photo";
import { HELP, MORE_ICON, PLACES, TABS } from "./places";
import { useBack } from "./route";
import { NETWORKS, useSocials } from "./socials";
import { Moon, Sun, useTheme } from "./theme";
import { Error, Prompt, Sheet, useAction } from "./ui";

type Place = [key: string, label: string, icon: ReactNode, short: string];
/** What is open over the page: More, Discord's steps, the account's menu, or the question before signing out. */
type Open = "more" | "discord" | "account" | "leave" | null;

/** Discord, by its own mark (owner, 2026-12-12: "discord can get its own logo in the app"), in the menu's one
 * colour, not its own blue, and a size down: filled, it stands as large as the other pictures' lines. */
const DISCORD = <path className="filled" transform="translate(3 3) scale(0.75)" d={NETWORKS.discord?.mark} />;
/** Sign out: an arrow out of a door. */
const LEAVE = "M10 4.5H5.5v15H10M14.5 8l4 4-4 4M18.5 12H9";
/** Somebody with no name saved: a head and shoulders. */
const PERSON = "M12 12a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM5.5 19.5a6.5 6.5 0 0113 0";
/** The account's menu opens over it: a chevron up over one down. */
const UP_DOWN = "M8.5 9.5L12 6l3.5 3.5M8.5 14.5L12 18l3.5-3.5";
export const CHEVRON = <svg className="chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 6l6 6-6 6" /></svg>;

/** What each row of More is for, in a line under its name: a page says what it does. */
const WHAT = t.menu.what;

export function Menu({ section, admin, applied, asking, asked, name, plan, onAdmin, onSignedOut }: {
  /** The place open: its first word of the address (`App.tsx`). */
  section: string;
  admin: boolean;
  /** How many jobs they marked as applied, beside Applied in a laptop's sidebar. */
  applied: number;
  /** About you says too little: a red dot on My documents (owner, 2026-11-22). */
  asking: boolean;
  /** This phone is asked to install the app (`install.tsx`): More has it. */
  asked: boolean;
  /** Their name and plan, on the account at the foot. */
  name: string | null;
  plan: "free" | "starter" | "member";
  /** Admin's pages, read as the pointer reaches its link. */
  onAdmin: () => void;
  onSignedOut: () => void;
}) {
  const [open, setOpen] = useState<Open>(null);
  const places = PLACES.filter(([key]) => key !== "settings" && (key !== "admin" || admin));
  const settings = PLACES.find(([key]) => key === "settings") as Place;
  const discord = useSocials().some((social) => social.network === "discord");
  // More's own on a phone, in groups (owner, 2026-12-11: "My search and alerts should be first, and the rest should
  // be grouped accordingly"): the places off its bar, then the account's own, an admin's Admin with it.
  const finding = places.filter(([key]) => !TABS.includes(key) && key !== "admin");
  const account = [settings, ...places.filter(([key]) => key === "admin")];
  const close = () => setOpen(null);
  return (
    <nav className="menu" aria-label={t.menu.places}>
      <div className="menu-places">
        {places.map((place) => (
          <PlaceLink key={place[0]} place={place} section={section} inMore={!TABS.includes(place[0])}
                     count={place[0] === "applied" ? applied : 0} dot={place[0] === "documents" && asking}
                     onPointerEnter={place[0] === "admin" ? onAdmin : undefined} />
        ))}
      </div>
      <div className="menu-foot">
        <ThemeSwitch />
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
      <button type="button" className={[...finding, ...account, HELP].some(([key]) => key === section)
        ? "place more-tab on" : "place more-tab"} aria-haspopup="dialog" aria-expanded={open === "more"}
              onClick={() => setOpen("more")}>
        <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{MORE_ICON}</svg>
        <span className="place-short">{t.menu.more}</span>
      </button>
      {/* Out of the bar, under the page's body: the bar's own rules are not the sheet's. */}
      {open === "more" ? createPortal(
        <Sheet title={t.menu.more} onClose={close} whole>
          {/* First while this phone is asked to install the app (`install.tsx`): until the app is on it, that is
              More's first job (owner, 2026-11-17, and again 2026-12-11). */}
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
          {[finding, account].map((group) => (
            <div key={group[0]![0]} className="more-group">
              {group.map(([key, label, icon]) => (
                <a key={key} href={`/${key}`} className="more-row" aria-current={key === section ? "page" : undefined}
                   onClick={close}>
                  <Row icon={icon} name={label} what={WHAT[key]} />
                  {CHEVRON}
                </a>
              ))}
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
  const photo = usePhoto();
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
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  const initials = [words[0], words.length > 1 ? words[words.length - 1] : undefined]
    .map((word) => (word ? Array.from(word)[0] : "")).join("").toLocaleUpperCase();
  return (
    <div className="account" ref={wrap}>
      <div className="account-menu" id="account-menu" hidden={!open}>{children}</div>
      <button type="button" className={here ? "place account-button on" : "place account-button"}
              aria-label={t.menu.account} aria-expanded={open} aria-controls="account-menu"
              onClick={() => setOpen(open ? null : "account")}>
        <span className="avatar" aria-hidden="true">
          {photo ? <img src={photo} alt="" /> : initials || <svg viewBox="0 0 24 24"><path d={PERSON} /></svg>}
        </span>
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
 * for. Which of them shows is the stylesheet's, by the width of the screen. */
function PlaceLink({ place: [key, label, icon, short], section, inMore = false, count = 0, dot = false,
                     onPointerEnter }: {
  place: Place;
  section: string;
  /** Off a phone's bar: in More there. */
  inMore?: boolean;
  count?: number;
  dot?: boolean;
  onPointerEnter?: () => void;
}) {
  const on = section === key;
  return (
    <a href={`/${key}`} className={`place${inMore ? " in-more" : ""}${on ? " on" : ""}`}
       aria-current={on ? "page" : undefined} onPointerEnter={onPointerEnter}>
      <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>
      <span className="place-name">{label}</span>
      <span className="place-short">{short}</span>
      {count ? <span className="place-count">{count}</span> : null}
      {dot ? <i className="place-dot" role="img" aria-label={t.menu.aboutNeedsMore} /> : null}
    </a>
  );
}

/** A row of More: its picture, its name, and what it is for. */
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
 * foot of the menu and in More. The other grows from where it was pressed (`theme.tsx`). */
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
