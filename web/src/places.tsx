import type { ReactNode } from "react";

import { t } from "./i18n";

/** The places, in order, Settings last. `#/feed` is Jobs too: every alert links there. Admin is only listed
 * for an admin and Affiliate for an affiliate; the API refuses theirs to anybody else on its own. One menu draws them at every size (owner,
 * 2026-12-03, `App.tsx`): a phone's bar along the bottom, those in `TABS` and their account for the rest; a rail of
 * them all down the side of a tablet; and a laptop's sidebar, each by its whole name. The landing page's
 * picture of the app draws the phone's bar. Each picture is the thing its page holds (a briefcase of jobs, a
 * tick for applied…); the Jobs page's Applied mark and the landing page's dock use them too. Saved is the jobs
 * bookmarked, a place of its own and no longer a tab inside Jobs (2026-12-04: one screen, one job). */
export const PLACES: [key: string, label: string, icon: ReactNode, short: string][] = [
  ["jobs", t.places.jobs[0], <path key="i" d="M5.5 7.5h13a2 2 0 012 2v8a2 2 0 01-2 2h-13a2 2 0 01-2-2v-8a2 2 0 012-2zM9 7.5v-2a1 1 0 011-1h4a1 1 0 011 1v2M3.5 12.5h17" />, t.places.jobs[1]],
  ["bookmarks", t.places.bookmarks[0], <path key="i" d="M7 4h10a1 1 0 011 1v15l-6-4-6 4V5a1 1 0 011-1z" />, t.places.bookmarks[1]],
  ["applied", t.places.applied[0], <path key="i" d="M12 3.5a8.5 8.5 0 110 17 8.5 8.5 0 010-17zM8.3 12.3l2.6 2.6 4.9-5.1" />, t.places.applied[1]],
  // A globe: the jobs where they are (owner, 2026-12-05: "call it Map everywhere").
  ["map", t.places.map[0], <path key="i" d="M12 3.5a8.5 8.5 0 110 17 8.5 8.5 0 010-17zM3.5 12h17M12 3.5c2.3 2.3 3.5 5.1 3.5 8.5s-1.2 6.2-3.5 8.5c-2.3-2.3-3.5-5.1-3.5-8.5s1.2-6.2 3.5-8.5z" />, t.places.map[1]],
  ["words", t.places.words[0], <path key="i" d="M10.5 4a6.5 6.5 0 110 13 6.5 6.5 0 010-13zM15.3 15.3L20 20" />, t.places.words[1]],
  ["documents", t.places.documents[0], <path key="i" d="M7 3.5h6.5L18 8v12.5H7zM13.5 3.5V8H18M9.8 12.5h5M9.8 16h5" />, t.places.documents[1]],
  // Notifications, where they are set up (owner, 2026-12-23: "rename alerts to notifications ... all over the
  // site"; "ideally we would add /notifications instead of alerts": `/alerts` is read as it, `route.ts`): a bell
  // ringing ("alerts should have a bell as an icon"), where it was waves going out (2026-12-03). Its two waves tell
  // it from the plain bell at the top, Updates, which holds what has arrived.
  ["notifications", t.places.alerts[0], <path key="i" d="M7 15.5v-5a5 5 0 0110 0v5l1.5 2h-13zM10 20.5a2 2 0 004 0M3.5 9.5a9 9 0 012.6-5.2M20.5 9.5a9 9 0 00-2.6-5.2" />, t.places.alerts[1]],
  // Two links of a chain: theirs to share. Listed only for an account an admin made an affiliate.
  ["affiliate", t.places.affiliate[0], <path key="i" d="M10.2 13.8a4 4 0 005.6 0l2.9-2.9a4 4 0 00-5.6-5.6l-1.3 1.3M13.8 10.2a4 4 0 00-5.6 0l-2.9 2.9a4 4 0 005.6 5.6l1.3-1.3" />, t.places.affiliate[1]],
  ["admin", t.places.admin[0], <path key="i" d="M12 3.5l7 2.8v5.2c0 4.3-2.9 7.6-7 9-4.1-1.4-7-4.7-7-9V6.3z" />, t.places.admin[1]],
  ["settings", t.places.settings[0], <path key="i" d="M10.16 5.35L10.56 2.91L13.44 2.91L13.84 5.35L15.40 5.99L17.41 4.56L19.44 6.59L18.01 8.60L18.65 10.16L21.09 10.56L21.09 13.44L18.65 13.84L18.01 15.40L19.44 17.41L17.41 19.44L15.40 18.01L13.84 18.65L13.44 21.09L10.56 21.09L10.16 18.65L8.60 18.01L6.59 19.44L4.56 17.41L5.99 15.40L5.35 13.84L2.91 13.44L2.91 10.56L5.35 10.16L5.99 8.60L4.56 6.59L6.59 4.56L8.60 5.99ZM15 12a3 3 0 11-6 0 3 3 0 016 0z" />, t.places.settings[1]],
];

/** A phone's tab bar, in order, before their account: the places used every day, which a finger also swipes between
 * (owner, 2026-12-12: "switching from tab to tab a swipe to the side just like instagram or tiktok"). Saved took
 * Alerts' place (2026-12-04): an alert is set up once and then comes to the phone by itself, where saved jobs are
 * opened every day. The map a tab of its own (owner, 2026-12-05: "move the map into its own tab"). The rest are in
 * the account's sheet (`menu.tsx`), My documents first (owner, 2026-12-12: "3 buttons or something and then
 * everything else is elsewhere"). */
export const TABS = ["jobs", "bookmarks", "applied", "map"];

/** Help and support: a page of its own (owner, 2026-12-03: "take help and support away from the top as a circle
 * button"), at the foot of the menu with Settings, and in the account's sheet on a phone. */
export const HELP: [key: string, label: string, icon: ReactNode, short: string] =
  ["help", t.places.help[0], <path key="i" d="M12 3.5a8.5 8.5 0 110 17 8.5 8.5 0 010-17zM9.6 9.4a2.5 2.5 0 114 2c-.9.5-1.6 1.1-1.6 2.1v.4M12 16.8h.01" />, t.places.help[1]];

/** Somebody with no name saved, or no photo: a head and shoulders. */
export const PERSON = <path d="M12 12a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM5.5 19.5a6.5 6.5 0 0113 0" />;
