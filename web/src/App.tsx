/** Routing, and the one decision the whole app hangs off: where a signed-in user belongs. */
import { Suspense, lazy, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { needsMore } from "./about";
import { ApiError, DASHBOARD, api, type Dashboard } from "./api";
import { sayBackFromDiscord } from "./discord";
import { AskForMissing, Making, forgetBuilds, resumeBuilds } from "./documents";
import { HelpPage } from "./help";
import { bare, t } from "./i18n";
import { InstallSheet, useAsked } from "./install";
import { forgetMarks } from "./marks";
import { LockedSheet, MEMBERSHIP, backFromStripe } from "./membership";
import { forgetKept, keep, peek, readAhead } from "./kept";
import { forgetPhoto } from "./photo";
import { ADDED, AddJobPage } from "./pages/AddJobPage";
import { AffiliatePage } from "./pages/AffiliatePage";
import { ALERTS, AlertsPage } from "./pages/AlertsPage";
import { BOOKMARKED, BookmarksPage } from "./pages/BookmarksPage";
import { APPLIED, AppliedPage } from "./pages/AppliedPage";
import { DOCUMENTS, DocumentsPage, HISTORY, IDENTITY, SAVED } from "./pages/DocumentsPage";
import { FILTERS, JobsPage } from "./pages/JobsPage";
import { Onboarding } from "./pages/Onboarding";
import { PlanPage } from "./pages/PlanPage";
import { LEGAL_PAGES, LegalPage, UNLISTED_LEGAL } from "./pages/LegalPage";
import { ForgotPassword, ResetPassword } from "./pages/ResetPassword";
import { ACCOUNT, SettingsPage } from "./pages/SettingsPage";
import { SignIn } from "./pages/SignIn";
import { UpgradePage } from "./pages/UpgradePage";
import { Unsubscribe } from "./pages/Unsubscribe";
import { Verify } from "./pages/Verify";
import { REVIEW, WordsPage } from "./pages/WordsPage";
import { NotificationBell } from "./notifications";
import { Menu } from "./menu";
import { HELP, PLACES, TABS } from "./places";
import { arrived, go, useRoute } from "./route";
import { markSignedIn, markSignedOut, onSessionChanged, wasSignedIn } from "./session";
import { readLimitsAhead } from "./aiaccounts";
import { TEMPLATES } from "./templates";
import { OpenDocument } from "./opened";
import { Toasts } from "./toast";
import { Brand } from "./wheel";
import { sectionAt } from "./landing/sections";
import { useSwipe } from "./drag";

// The landing page is a file of its own, for a visitor: somebody signed in was sent it on every visit, to a
// site whose pages they already had (owner, 2026-11-21). A browser nobody was signed in on asks for it at
// once, and sooner still from the page itself (`public/theme.js`), beside the site's script and not after it.
// Drawn the moment it is here, by hand and not through `lazy`: React holds a page it waited for back for
// some 300 ms, which the page that sells would have paid on every visit (measured: 3.0 s became 3.5).
type LandingPage = typeof import("./landing/Landing").Landing;
let Landing: LandingPage | null = null;
const landing = () => import("./landing/Landing").then((page) => (Landing = page.Landing));
if (!wasSignedIn()) void landing();

/** The landing page, once its file is here: nothing until then, which is a moment. */
function useLanding(wanted: boolean): LandingPage | null {
  const [page, setPage] = useState<LandingPage | null>(() => Landing);
  useEffect(() => {
    if (wanted && !page) void landing().then((loaded) => setPage(() => loaded));
  }, [wanted, page]);
  return page;
}

// Admin's pages come in a file of their own, to somebody who opens Admin and to nobody else: they were a sixth
// of what every visitor and every member downloaded to see a page they have no way into.
const admin = () => import("./pages/AdminPage");
const AdminPage = lazy(() => admin().then((pages) => ({ default: pages.AdminPage })));
const AdminUserPage = lazy(() => import("./pages/AdminUserPage").then((pages) => ({ default: pages.AdminUserPage })));
// The map comes in a file of its own too: a canvas and its feed nobody downloads as the site opens. Read ahead with
// its outlines once the first page has its answer (`ahead`), so the first tap on Map draws it at once: a file that is
// here is handed to React there and then, as a page it waits for at all it holds back 300 ms (2026-12-30).
type MapFile = { default: typeof import("./pages/MapPage")["MapPage"] };
let mapFile: MapFile | null = null;
const map = () => import("./pages/MapPage").then((pages) => {
  mapFile = { default: pages.MapPage };
  return pages;
});
const MapPage = lazy(() => (mapFile ? { then: (take: (file: MapFile) => void) => take(mapFile!) } as Promise<MapFile>
  : map().then(() => mapFile!)));

/** What the pages kept dies with the session: the next account must not be drawn this one's, or send its marks. */
function forget(): void {
  forgetKept();
  forgetMarks();
  forgetBuilds();
  forgetPhoto();
}

type Session =
  | { state: "loading" } | { state: "down"; why: string } | { state: "out" } | { state: "in"; dashboard: Dashboard };

export function App() {
  const route = useRoute();
  // A browser nobody was signed in on is a visitor's: the landing page at once, and the server asked behind
  // it. It was drawn only after two answers in a row, the page and then the sign-in refused (`session.ts`).
  // Somebody's, with their account kept on this device (`kept.ts`): their pages at once, and the server asked
  // behind them. They waited for the account's answer, and Jobs then for its list's, a second each (2026-12-15).
  const [session, setSession] = useState<Session>(() => {
    const opened = peek<Dashboard>(DASHBOARD);
    return !wasSignedIn() ? { state: "out" } : opened ? { state: "in", dashboard: opened } : { state: "loading" };
  });
  // The Jobs filters this device opened with: set otherwise on another device since, those are taken when the
  // server first answers, and the list drawn again with them (owner, 2026-11-07: "here or on another device").
  const openedWith = useRef(peek<Record<string, unknown>>(FILTERS));
  const [filtersFrom, setFiltersFrom] = useState(0);
  // The Jobs list has its first answer: what the other tabs read ahead waits for it.
  const [fed, setFed] = useState(false);
  const onFed = useCallback(() => setFed(true), []);
  // Whether the server has said who this is, signed in or not, since the page was opened.
  const answered = useRef(false);

  const reload = useCallback(async () => {
    try {
      // Back from Stripe's form or portal: Stripe is read again first, so what they did there shows now,
      // not when its webhook arrives.
      if (backFromStripe()) await api.post("/billing/refresh").catch(() => undefined);
      sayBackFromDiscord();
      const dashboard = await api.get<Dashboard>(DASHBOARD);
      answered.current = true;
      markSignedIn();
      keep(DASHBOARD, dashboard);
      const canon = (filters: object) => JSON.stringify(Object.entries(filters).sort());
      if (openedWith.current && dashboard.stage === "ready"
          && canon(openedWith.current) !== canon(dashboard.job_filters)) {
        keep(FILTERS, dashboard.job_filters);
        setFiltersFrom((times) => times + 1);
      }
      openedWith.current = null;
      setSession({ state: "in", dashboard });
    } catch (error) {
      // 401 is the ordinary signed-out case — `request` has already tried a refresh.
      if (error instanceof ApiError && error.status === 401) {
        answered.current = true;
        // What the pages kept dies with the session.
        forget();
        markSignedOut();
        setFed(false);
        setSession({ state: "out" });
        return;
      }
      // Before the first answer there is nothing else to show, so say so rather than "Loading…" forever.
      const why = error instanceof ApiError ? t.app.serverAnswered(error.status) : t.app.noConnection;
      // And over the landing page drawn on a guess, when the server has never answered: its buttons would lead
      // nowhere.
      setSession((now) => (now.state === "loading" || !answered.current ? { state: "down", why } : now));
      throw error;
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  // The installed app's opening screen (`index.html`) gives way to the page under it: at once on a device that
  // kept what the site opens with, otherwise when the server has said who this is.
  const drawn = session.state !== "loading";
  useEffect(() => {
    if (drawn) document.getElementById("boot")?.classList.add("gone");
  }, [drawn]);

  // A session that begins here, by signing in or by a confirmation link: whatever this tab kept was somebody
  // else's, and the other tabs are told. A link opened where another account was signed in drew that account's
  // pages for the new one.
  const begin = useCallback(() => {
    forget();
    markSignedIn(true);
    return reload();
  }, [reload]);
  // And one that began, ended or changed hands in another tab: nothing kept here is drawn again, and the
  // server is asked who this is now.
  useEffect(() => onSessionChanged(() => {
    forget();
    setSession({ state: "loading" });
    void reload().catch(() => undefined);
  }), [reload]);

  // Telegram's Start is pressed outside this tab, so coming back is when the banners change.
  const signedIn = session.state === "in";
  // The tab says the site's name and no more (owner, 2026-11-25), where it was opened as the landing page or a section
  // of it, whose title is what a search result says.
  useEffect(() => {
    if (signedIn) document.title = "Mahoraga";
  }, [signedIn]);
  useEffect(() => {
    if (!signedIn) return;
    const again = () => void reload();
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [signedIn, reload]);

  const Visitors = useLanding(session.state === "out");
  const [path = "/", query = ""] = route.split("?");
  // The place the address is in: its first word. `/`, `/jobs` and anything unknown are Jobs.
  const section = ["bookmarks", "applied", "map", "words", "notifications", "documents", "affiliate", "admin",
                   "settings", "help"]
    .find((name) => path === `/${name}` || path.startsWith(`/${name}/`)) ?? "jobs";
  // Every other tab's first read, once, so the first visit to each draws at once too. Not the jobs list: Jobs
  // is where everybody lands, and it reads that itself. After its first answer, not beside it: the list was the
  // last of some eighteen requests to leave, behind reads that open a hundred postings or parse a CV.
  const ready = session.state === "in" && session.dashboard.stage === "ready";
  const listing = section === "jobs" && !["/add", "/upgrade"].some((other) => path.startsWith(other));
  const ahead = ready && (fed || !listing);
  const isAdmin = session.state === "in" && session.dashboard.stage === "ready" && session.dashboard.is_admin;
  // Whether to ask this phone to install the app (`install.tsx`): here, before any page returns, as a hook is.
  const asked = useAsked(session.state === "in" && session.dashboard.stage === "ready" ? session.dashboard : null);
  useEffect(() => {
    if (ahead) {
      readAhead([ADDED, BOOKMARKED, APPLIED, REVIEW, ALERTS, DOCUMENTS, SAVED, HISTORY, IDENTITY, TEMPLATES, ACCOUNT,
                 MEMBERSHIP]);
      readLimitsAhead();
      // The map's page and its outlines, most of what its first opening waited for on a slow connection (owner,
      // 2026-12-08: "loading the map data while on other pages"). A read that fails here is read again by the map.
      void map().then((pages) => pages.readWorld()).catch(() => undefined);
      // An admin's own pages too, so Admin opens as any other tab does.
      if (isAdmin) void admin();
    }
  }, [ahead, isAdmin]);
  useEffect(() => {
    // A CV still being made when the page was loaded again is said again, wherever they are.
    if (ready) resumeBuilds();
  }, [ready]);
  // A tab's own page: not one opened from it (Add a job).
  const tab = TABS.includes(section) && !path.startsWith("/add");
  // On a phone, a tab's page swiped sideways opens the tab beside it (`useSwipe`); drawn at once, so the page that
  // comes in is the new one.
  const [frame, setFrame] = useState<HTMLElement | null>(null);
  useSwipe(frame, (way) => {
    const to = tab ? TABS[TABS.indexOf(section) + way] : undefined;
    return to ? () => flushSync(() => go(`/${to}`)) : null;
  });
  // A tab opened again is where it was left, as a phone's own apps keep theirs (owner, 2026-12-12: "build the scroll
  // memory too"); any other page starts at its top (`go`). Once it is drawn: a list is drawn at once from what it
  // read last (`kept.ts`), so it is as long as it was.
  useLayoutEffect(() => {
    const y = arrived();
    if (y && tab) window.scrollTo(0, y);
  }, [path, tab]);
  // Public, and reachable signed out: signup and the landing page's foot link them before anybody has an account.
  const legal = [...LEGAL_PAGES.map(([name]) => name), ...UNLISTED_LEGAL].find((name) => path === `/${name}`);
  if (legal) return <LegalPage name={legal} />;
  if (path === "/verify") return <Verify onDone={begin} />;
  if (path === "/forgot") return <ForgotPassword />;
  if (path === "/reset") return <ResetPassword onDone={reload} />;
  if (path === "/unsubscribe") return <Unsubscribe />;

  if (session.state === "loading") return <main className="centered">{t.common.loading}</main>;
  if (session.state === "down") {
    return (
      <main className="centered">
        <p>{t.app.cantReach}</p>
        <p>{session.why}</p>
        <button type="button" onClick={() => { setSession({ state: "loading" }); void reload(); }}>
          {t.common.tryAgain}
        </button>
      </main>
    );
  }

  if (session.state === "out") {
    // The landing page, for anybody signed out; sign in and sign up behind its buttons.
    if (path === "/signin" || path === "/signup") {
      // Keyed by the address, so the address alone says which: going back from one to the other kept the
      // first one's title on the second one's page.
      const mode = path === "/signup" ? "up" : "in";
      return <SignIn key={mode} onSignedIn={begin} mode={mode} />;
    }
    // A section of it at its own address (`/how`), keyed so that each starts as a page does, at its top.
    const only = sectionAt(bare(path));
    return Visitors ? <Visitors key={only ?? "landing"} only={only} /> : null;
  }

  const { dashboard } = session;
  // Free or the membership, picked first, whatever the address (owner, 2026-11-12): nothing else until then.
  if (dashboard.stage === "plan") return <PlanPage onChanged={reload} />;
  if (path === "/upgrade") return <UpgradePage onChanged={reload} />;
  if (dashboard.stage === "onboarding") {
    // Deliberately not routable past: a half-configured account produces a bad feed and the user concludes.
    return <Onboarding state={dashboard.onboarding} onChanged={reload} />;
  }

  const focus = Number(new URLSearchParams(query).get("job")) || null;
  // About you says too little: a red dot on My documents until it says enough (owner, 2026-11-22: "a
  // notification red circle next to the tab that needs attention").
  const asking = needsMore(dashboard.about);

  // The page's name, in the bar up top on a tablet and a phone on its side. Add a job is a page of Jobs, opened from
  // its head.
  const title = path.startsWith("/add") ? t.menu.addJob
    : [...PLACES, HELP].find(([key]) => key === section)?.[1] ?? t.places.jobs[0];

  return (
    <>
      <div className="app">
        {/* Up top: the wheel, the page's name and the bell on a tablet, and on a laptop the name and the bell over
            the sidebar (owner, 2026-12-03); on a phone held upright, the bell alone, beside the page's own title
            (owner, 2026-12-12). Nothing else: help, Discord, the theme and "Get the app" are in the menu. */}
        <header className="topbar">
          <Brand href="/jobs" />
          <span className="topbar-title">{title}</span>
          <NotificationBell about={dashboard.about} areas={dashboard.areas} />
        </header>
        <Menu section={section} admin={dashboard.is_admin} affiliate={dashboard.affiliate}
              applied={dashboard.applied} asking={asking} asked={asked} name={dashboard.name}
              plan={dashboard.plan} onSignedOut={reload}
              onAdmin={() => void admin().then((pages) => readAhead(pages.ADMIN_READS))} />
        {/* No fade between places: it began each one invisible, and switching tabs showed nothing for
            a moment (owner, 2026-11-03). Each page draws at once from what it read last (`kept.ts`). */}
        <main ref={setFrame} className={section === "admin" ? "admin" : section === "map" ? "map-main" : undefined}>
          <Making />
          {path.startsWith("/add") ? (
            // A page of Jobs, not a place of its own: its button is at the head of the list.
            <AddJobPage onChanged={reload} can={dashboard.areas.includes("add_job")}
                        starter={dashboard.plan === "starter"} />
          ) : section === "bookmarks" ? (
            <BookmarksPage onChanged={reload} />
          ) : section === "applied" ? (
            <AppliedPage />
          ) : section === "map" ? (
            <Suspense fallback={null}>
              <MapPage starter={dashboard.plan === "starter"} onChanged={reload} />
            </Suspense>
          ) : section === "words" ? (
            <WordsPage />
          ) : section === "notifications" ? (
            <AlertsPage onChanged={reload} query={query} jobFilters={dashboard.job_filters} />
          ) : section === "documents" ? (
            <DocumentsPage areas={dashboard.areas} about={dashboard.about} onChanged={reload}
                           focus={new URLSearchParams(query).has("about")} starter={dashboard.plan === "starter"} />
          ) : section === "settings" ? (
            <SettingsPage onSignedOut={reload} />
          ) : section === "help" ? (
            <HelpPage />
          ) : section === "affiliate" && dashboard.affiliate ? (
            <AffiliatePage />
          ) : section === "admin" ? (
            <Suspense fallback={<p className="muted">{t.common.loading}</p>}>
              {/* `/admin/users/<id>` is its own page, not a panel that unfolds inside the list. */}
              {path.startsWith("/admin/users/") ? (
                <AdminUserPage userId={path.slice("/admin/users/".length)} />
              ) : (
                <AdminPage tab={path.slice("/admin/".length)} />
              )}
            </Suspense>
          ) : (
            <JobsPage key={filtersFrom} dashboard={dashboard} focus={focus} onChanged={reload} onRead={onFed} />
          )}
        </main>
      </div>
      <Toasts />
      <AskForMissing />
      <OpenDocument />
      <InstallSheet asked={asked} />
      <LockedSheet />
    </>
  );
}
