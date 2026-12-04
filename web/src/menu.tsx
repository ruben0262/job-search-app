/** The menu, one at every size (owner, 2026-12-03: "a lot professional and higher quality menu ... from desktop
 * to mobile"), which `styles.css` lays out three ways: a phone's bar along the bottom, the four in `TABS` and More
 * for the rest (owner, 2026-11-17); a rail of every place down the side of a tablet or a phone on its side; and a
 * laptop's sidebar, every place by its whole name. Help and support, Discord, Settings and the theme are at its
 * foot, and in More on a phone: nothing of them in a row of circles up top. */
import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { DiscordSheet } from "./discord";
import { DOWN, openInstall } from "./install";
import { HELP, MORE_ICON, PLACES, TABS } from "./places";
import { useSocials } from "./socials";
import { useTheme } from "./theme";
import { Sheet } from "./ui";

type Place = [key: string, label: string, icon: ReactNode, short: string];

const MOON = "M20 13.4A8 8 0 1110.6 4a6.3 6.3 0 009.4 9.4z";
/** Discord, in the menu's one colour: a speech bubble, where its own mark in its own blue was a second colour. */
const CHAT = "M4.5 5.5h15v10h-9l-4.5 3.8v-3.8h-1.5z";
export const CHEVRON = <svg className="chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 6l6 6-6 6" /></svg>;

/** What each row of More is for, in a line under its name: a page says what it does. */
const WHAT: Record<string, string> = {
  words: "The words that find your jobs",
  admin: "The site, its sources and its accounts",
  settings: "Your AI account, plan and password",
  help: "Quick answers, or write to a person",
  discord: "Talk with members and the team",
  app: "New jobs on your lock screen",
};

export function Menu({ section, admin, applied, asking, asked, onAdmin }: {
  /** The place open: its first word of the address (`App.tsx`). */
  section: string;
  admin: boolean;
  /** How many jobs they marked as applied, beside Applied in a laptop's sidebar. */
  applied: number;
  /** About you says too little: a red dot on My documents (owner, 2026-11-22). */
  asking: boolean;
  /** This phone is asked to install the app (`install.tsx`): More has it first. */
  asked: boolean;
  /** Admin's pages, read as the pointer reaches its link. */
  onAdmin: () => void;
}) {
  const [open, setOpen] = useState<"more" | "discord" | null>(null);
  const places = PLACES.filter(([key]) => key !== "settings" && (key !== "admin" || admin));
  const settings = PLACES.find(([key]) => key === "settings") as Place;
  const discord = useSocials().some((social) => social.network === "discord");
  // More's own: the places off a phone's bar, and the foot.
  const more = [...places.filter(([key]) => !TABS.includes(key)), settings];
  return (
    <nav className="menu" aria-label="Places">
      <div className="menu-places">
        {places.map((place) => (
          <PlaceLink key={place[0]} place={place} section={section} inMore={!TABS.includes(place[0])}
                     count={place[0] === "applied" ? applied : 0} dot={place[0] === "documents" && asking}
                     onPointerEnter={place[0] === "admin" ? onAdmin : undefined} />
        ))}
      </div>
      <div className="menu-foot">
        <PlaceLink place={HELP} section={section} />
        {discord ? (
          <button type="button" className="place" onClick={() => setOpen("discord")}>
            <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={CHAT} /></svg>
            <span className="place-name">Discord</span>
            <span className="place-short">Discord</span>
          </button>
        ) : null}
        <PlaceLink place={settings} section={section} />
        <ThemeRow className="place" />
      </div>
      <button type="button" className={[...more, HELP].some(([key]) => key === section) ? "place more-tab on"
        : "place more-tab"} aria-haspopup="dialog" aria-expanded={open === "more"} onClick={() => setOpen("more")}>
        <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true">{MORE_ICON}</svg>
        <span className="place-short">More</span>
      </button>
      {/* Out of the bar, under the page's body: the bar's own rules are not the sheet's. */}
      {open === "more" ? createPortal(
        <Sheet title="More" onClose={() => setOpen(null)}>
          {asked ? (
            <div className="more-group">
              <button type="button" className="more-row" onClick={() => {
                setOpen(null);
                openInstall();
              }}>
                <Row icon={<path d={DOWN} />} name="Get the app" what={WHAT.app} />
                {CHEVRON}
              </button>
            </div>
          ) : null}
          <div className="more-group">
            {more.map(([key, label, icon]) => (
              <a key={key} href={`/${key}`} className="more-row" aria-current={key === section ? "page" : undefined}
                 onClick={() => setOpen(null)}>
                <Row icon={icon} name={label} what={WHAT[key]} />
                {CHEVRON}
              </a>
            ))}
          </div>
          <div className="more-group">
            <a href="/help" className="more-row" aria-current={section === "help" ? "page" : undefined}
               onClick={() => setOpen(null)}>
              <Row icon={HELP[2]} name={HELP[1]} what={WHAT.help} />
              {CHEVRON}
            </a>
            {discord ? (
              <button type="button" className="more-row" onClick={() => setOpen("discord")}>
                <Row icon={<path d={CHAT} />} name="Discord" what={WHAT.discord} />
                {CHEVRON}
              </button>
            ) : null}
          </div>
          <div className="more-group">
            <ThemeRow className="more-row" />
          </div>
        </Sheet>, document.body,
      ) : null}
      {open === "discord" ? createPortal(<DiscordSheet onClose={() => setOpen(null)} />, document.body) : null}
    </nav>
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
      {dot ? <i className="place-dot" role="img" aria-label="About you needs more" /> : null}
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

/** The theme, a switch on for dark: at the foot of the menu and in More. It grows from the row (`theme.tsx`). */
function ThemeRow({ className }: { className: string }) {
  const { choice, toggle } = useTheme();
  return (
    <button type="button" className={className} role="switch" aria-checked={choice === "dark"}
            aria-label="Dark mode" onClick={toggle}>
      <svg className="place-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={MOON} /></svg>
      <span className="more-text"><span className="place-name">Dark mode</span></span>
      <span className="place-short">Dark</span>
      <i className="knob" aria-hidden="true" />
    </button>
  );
}
