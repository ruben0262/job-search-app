/** Every word the site says, in Hungarian (owner, 2026-12-05): checked against English when the site is built,
 * so a phrase missing here fails the build.
 *
 * How it is written, so the next phrase reads like the last (the owner's rules, 2026-12-06 and 2026-12-07):
 * - Casual and conversational, the way a Hungarian would say it to a friend: never a translation of the English
 *   sentence. Second person singular ("Töltsd fel", "az önéletrajzod"), told by the endings alone: no "te".
 * - Few commas: short sentences, and no comma before an "és" or a "vagy" the reader does not need. A comma the
 *   grammar requires stays: around a clause of "ha", "hogy", "mert", "ami", "ahol", "amint" and the like.
 * - A title has no full stop, and neither a title nor a button has a question or an exclamation mark.
 * - "Kattints" and "kattintás", never "koppints".
 * - A short button is a noun where Hungarian sites use one ("Mentés", "Jelentkezés").
 * - Never tell the reader we answer in English: support does, and the page does not say so.
 * - The made-up cover letter stays formal: it is written to an employer.
 * - The words the site uses for its own things, the same everywhere: állás (job), álláshirdetés (posting),
 *   önéletrajz (CV), motivációs levél (cover letter), jelentkezés (applying, an application), mentett (saved),
 *   kihagyás (skip), állásfigyelő (alert), kulcsszó (a search word), zöld/piros szavak (green/red words),
 *   illeszkedés (match), Rólad (About you), tagság (membership), csomag (plan), AI-fiók (AI account), ATS.
 * - "Próbaidő" is never the free trial: on a job site it reads as a job's probation. The trial is "ingyenes
 *   kipróbálás".
 * - No place or name is put into a sentence that would need an ending on it ("Budapesten", "Győrben"): the
 *   ending depends on the word. A place stands alone, after a colon or a dot.
 * - A number keeps its noun singular ("3 állás"), and a suffix on a number or a percentage takes a hyphen
 *   ("99%-a").
 * - The made-up examples are set where a Hungarian reader lives: Hungarian names, family name first, towns and
 *   forints. */
import type { ReactNode } from "react";

import type { Messages } from "./en";

type Kind = "cv" | "cover";

const span = (hours: number) => (hours < 48 || hours % 24 ? `${hours} óra` : `${hours / 24} nap`);

const NAMES = { free: "Ingyenes", starter: "Alap", member: "Tagság" };

export const hu: Messages = {
  // The server's messages a person may read, in Hungarian. One not here is shown as the server said it. "{}" is
  // where the server puts a number or a name, given back in the same order (`said` in `index.ts`).
  said: {
    // Signing in and up.
    "Tick the box to agree to the Terms.": "A feltételek elfogadásához jelöld be a négyzetet.",
    "Our terms changed since this page opened. Reload it and read them again.":
      "Az oldal megnyitása óta változtak a feltételeink. Töltsd újra és olvasd el őket még egyszer.",
    "Password": "A jelszó",
    "must be at least {} characters": "legalább {} karakter hosszú legyen",
    "must be at most {} characters": "legfeljebb {} karakter hosszú lehet",
    "must not start or end with a space": "ne kezdődjön és ne végződjön szóközzel",
    "is too common": "túl gyakori",
    "must not contain your email address": "ne legyen benne az e-mail-címed",
    "email or password is incorrect": "Hibás e-mail-cím vagy jelszó.",
    "confirm your email address first": "Előbb erősítsd meg az e-mail-címedet.",
    "this account is not active": "Ez a fiók nem aktív.",
    "account no longer exists": "Ez a fiók már nem létezik.",
    "this link is invalid or has expired — request another": "Ez a link érvénytelen vagy lejárt. Kérj újat.",
    "too many attempts — wait and try again": "Túl sok próbálkozás. Várj egy kicsit és próbáld újra.",
    "not signed in": "Nem vagy bejelentkezve.",
    "your session has ended": "Kijelentkeztél.",
    "your session has expired": "Lejárt a munkameneted.",
    "that password is not correct": "Nem jó a jelszó.",
    "the new password must be different from the current one": "Az új jelszó nem lehet a mostani.",
    // Leaving the daily email from its link.
    "That link doesn't work. Sign in and switch the daily email off in Settings.":
      "Ez a link nem működik. Jelentkezz be és kapcsold ki a napi e-mailt a Beállításokban.",
    // The membership.
    "Payments aren't set up yet. Try again later.": "A fizetés még nincs beállítva. Próbáld újra később.",
    "That plan is not on offer.": "Ez a csomag nem választható.",
    "Stripe didn't answer. Try again in a minute.": "A Stripe nem válaszolt. Próbáld újra egy perc múlva.",
    "You already have a membership. Manage it in Settings.": "Már van tagságod. A Beállításokban tudod kezelni.",
    "There's no membership to manage yet.": "Még nincs tagságod.",
    "There's no plan to change.": "Nincs módosítható csomagod.",
    "This page is for our affiliates.": "Ez az oldal a partnereinknek készült.",
    // Jobs, alerts and documents.
    "Telegram stopped taking our messages.": "A Telegram már nem fogadja az üzeneteinket.",
    "no description for that job": "Ehhez az álláshoz nincs leírás.",
    "no such job": "Nincs ilyen állás.",
    "that job is no longer here": "Ez az állás már nincs itt.",
    "Job alerts come with Starter and the membership.": "Állásfigyelő az Alap csomaggal és a tagsággal jár.",
    "You have {} alerts, the most you can have. Delete one to make another.":
      "Elérted a maximumot: {} állásfigyelőd van. Új létrehozásához törölj egyet.",
    "Unknown job sites: {}.": "Ismeretlen állásoldalak: {}.",
    "Add a word or a company, or pick a match score, so the alert knows what to look for.":
      "Adj meg egy kulcsszót, céget vagy pontszámot. Az állásfigyelő ebből tudja, mit keressen.",
    "Match scores come with a paid plan.": "Az illeszkedési pontszám fizetős csomaggal jár.",
    "no such alert": "Nincs ilyen állásfigyelő.",
    "Making CVs and cover letters comes with a membership.":
      "Önéletrajzot és motivációs levelet a tagsággal készíthetsz.",
    "you have {} documents, the limit is {} — remove one first":
      "{} dokumentumod van és {} a határ. Előbb törölj egyet.",
    "no such document": "Nincs ilyen dokumentum.",
    "this document is not ready, or was deleted — build it again":
      "Ez a dokumentum még nem készült el vagy törölték. Készítsd el újra.",
    "this document was deleted — make it again": "Ezt a dokumentumot törölték. Készítsd el újra.",
    "There is nothing left in it. Close it without saving, or make it again.":
      "Nem maradt benne semmi. Zárd be mentés nélkül vagy készítsd el újra.",
    "This one was made before documents could be changed here. Make it again from its job, and the new one can be.":
      "Ez egy régebbi dokumentum, ezért itt nem szerkeszthető. Készítsd el újra az állásánál és az újat már "
      + "szerkesztheted.",
    "That adds {} words. One change can add up to {}. Take some out, then save again.":
      "Ez {} új szó, egy mentésbe viszont legfeljebb {} fér. Vegyél ki belőle és mentsd újra.",
    "This document is not here any more. Make it again from its job.":
      "Ez a dokumentum már nincs meg. Készítsd el újra az állásánál.",
    "This document was made again while you were changing it. Open the new one.":
      "Ezt a dokumentumot közben újra elkészítetted. Nyisd meg az újat.",
    "Saving changes is paused for a moment. Try again soon.":
      "A mentés most szünetel egy kicsit. Próbáld újra hamarosan.",
    "Your last change is still being saved. Try again in a moment.":
      "Az előző módosításod mentése még tart. Próbáld újra egy pillanat múlva.",
    "you have had your {} documents for today — the count starts again at midnight":
      "Elfogyott a mai keret ({} dokumentum). Éjfélkor újraindul.",
    "building documents is paused for a moment — try again soon":
      "A dokumentumkészítés most szünetel egy kicsit. Próbáld újra hamarosan.",
    "That is more than the {} MB this takes.": "Ez nagyobb a megengedett {} MB-nál.",
    // Reading an uploaded file.
    "this file is {} MB; the limit is {} MB": "A fájl {} MB. Legfeljebb {} MB lehet.",
    "{} is not a format this can read — use {}": "Ezt a formátumot nem tudjuk beolvasni: {}. Ezek közül válassz: {}.",
    "{} could not be read — it may be corrupt, password-protected, or a scan with no text layer":
      "Nem sikerült beolvasni: {}. Talán sérült, jelszóval védett vagy szöveg nélküli szkennelt kép.",
    "{} contains no readable text — if it is a scan, upload a text version":
      "Nincs benne olvasható szöveg: {}. Szkennelt kép helyett tölts fel szöveges változatot.",
    "this PDF is password-protected — save an unprotected copy and upload that":
      "Ez a PDF jelszóval védett. Ments róla egy védelem nélküli példányt és azt töltsd fel.",
    "this file unpacks to more than a document holds — save it again from Word, or as a PDF":
      "Ez a fájl kibontva túl nagy egy dokumentumnak. Mentsd el újra Wordből vagy PDF-ként.",
    ["This file is longer than we read. We kept the first {} characters and everything after that was not stored. "
      + "You can carry on, or shorten the file to the parts that matter most and upload it again."]:
      "A fájl túl hosszú. Az első {} karaktert megtartottuk, a többit nem. Folytathatod így is. Vagy rövidítsd "
      + "a lényegre és töltsd fel újra.",
    "About you takes up to {} words, and this has {}. Make it a little shorter to save it.":
      "A Rólad rész legfeljebb {} szó lehet. Ez most {}. Rövidíts rajta egy kicsit a mentéshez.",
    "you have {} search terms and the limit is {} — remove a few, or ask us to raise it":
      "{} keresőszavad van és {} a határ. Törölj néhányat vagy kérd tőlünk a határ emelését.",
    "some pages are not finished yet": "Néhány lépés még nincs kész.",
    // Adding a job.
    "Paste the whole description from the job's page. A CV is made from it, so it needs at least {} characters.":
      "Másold be a teljes leírást az állás oldaláról. Ebből készül az önéletrajz, legalább {} karakter kell.",
    "Adding a job by its link comes with a membership.": "Állást linkkel a tagsággal adhatsz hozzá.",
    "That is not a link. Copy the address from the job's page and paste it.":
      "Ez nem link. Másold ki a címet az állás oldaláról és illeszd be ide.",
    "That link is not to a public web page.": "Ez a link nem nyilvános weboldalra mutat.",
    // AI accounts, notifications, Discord and Telegram.
    "Signing in is unavailable right now. Please try again in a minute.":
      "A bejelentkezés most nem működik. Próbáld újra egy perc múlva.",
    "that account is not linked here": "Ez a fiók nincs itt összekapcsolva.",
    "This phone is not signed up yet. Turn notifications off and on again.":
      "Ez a telefon még nincs feliratkozva. Kapcsold ki és újra be az értesítéseket.",
    "This phone stopped taking notifications. Turn them off and on again.":
      "Ez a telefon már nem fogad értesítéseket. Kapcsold ki és újra be őket.",
    "This phone's notification service said no ({}). Try again in a minute.":
      "A telefon értesítési szolgáltatása nemet mondott ({}). Próbáld újra egy perc múlva.",
    "Linking Discord isn't set up yet. Try again later.":
      "A Discord összekapcsolása még nincs beállítva. Próbáld újra később.",
    ["That does not look like a bot token. Copy the whole line BotFather sent after “Use this token to access the "
      + "HTTP API”."]: "Ez nem tűnik bot tokennek. Másold ki a BotFather teljes sorát a „Use this token to access "
      + "the HTTP API” után.",
    "Connect your bot first.": "Előbb kapcsold össze a botodat.",
    "Add your bot's token first.": "Előbb add meg a botod tokenjét.",
    "Telegram did not accept that token: {}": "A Telegram nem fogadta el ezt a tokent: {}",
    "Telegram said: {}": "A Telegram válasza: {}",
    // An AI account's name, where the server has nothing better (`libs.llm.accounts.KIND_NAMES`).
    "Claude API key": "Claude API-kulcs",
    "OpenAI API key": "OpenAI API-kulcs",
    // The groups of looks (`libs.templates.SECTORS`).
    "Most popular": "Legnépszerűbbek",
    "IT and software": "IT és szoftverfejlesztés",
    "Engineering": "Mérnöki terület",
    "Finance and accounting": "Pénzügy és számvitel",
    "Business and management": "Üzlet és menedzsment",
    "Sales and customer service": "Értékesítés és ügyfélszolgálat",
    "Marketing, media and design": "Marketing, média és design",
    "Healthcare and care": "Egészségügy és gondozás",
    "Teaching and education": "Oktatás és nevelés",
    "Science and research": "Tudomány és kutatás",
    "Law": "Jog",
    "Government and charities": "Közszféra és civil szervezetek",
    "Hospitality and retail": "Vendéglátás és kiskereskedelem",
    "Building, trades and logistics": "Építőipar, szakmák és logisztika",
    "Office and admin": "Irodai és adminisztratív munka",
    // Why a word is suggested on My search (`libs.suggestions`).
    "Your job title at {}": "A munkaköröd itt: {}",
    "A job title from your CV": "Munkakör az önéletrajzodból",
    "One of your skills, and in {} job title here, like “{}”": "Az egyik készséged és {} itteni munkakörben is "
      + "szerepel, például „{}”",
    "One of your skills, and in {} job titles here, like “{}”": "Az egyik készséged és {} itteni munkakörben is "
      + "szerepel, például „{}”",
    "In your documents, and in {} job titles here": "Szerepel a dokumentumaidban és {} itteni munkakörben",
    "You have {} year of experience, and these jobs are usually for people with more":
      "{} év tapasztalatod van. Ezek az állások általában tapasztaltabbaknak szólnak",
    "You have {} years of experience, and these jobs are usually for people with more":
      "{} év tapasztalatod van. Ezek az állások általában tapasztaltabbaknak szólnak",
    "You have {} year of experience, and these jobs are usually for people just starting out":
      "{} év tapasztalatod van. Ezek az állások általában pályakezdőknek szólnak",
    "You have {} years of experience, and these jobs are usually for people just starting out":
      "{} év tapasztalatod van. Ezek az állások általában pályakezdőknek szólnak",
    "In {} of the {} jobs your words find, like “{}”, and nowhere in your documents":
      "{} állásban szerepel a szavaiddal talált {} közül (például „{}”), de a dokumentumaidban sehol",
    // The help chat.
    "Wait for the answer you are getting to finish first.": "Várd meg az éppen érkező válasz végét.",
    "Wait for the answer to finish first.": "Várd meg a válasz végét.",
    "That button is not there any more.": "Ez a gomb már nincs itt.",
    "pick a word for the jobs you want first — a red word only hides jobs your green words find":
      "Előbb adj meg egy szót a keresett állásokhoz. A piros szó csak a zöld szavaiddal talált állásokat rejti el.",
  },

  language: {
    label: "Nyelv",
  },

  common: {
    loading: "Betöltés…",
    tryAgain: "Próbáld újra",
    wrong: "Hiba történt. Próbáld újra.",
    close: "Bezárás",
    undo: "Visszavonás",
    cancel: "Mégse",
    save: "Mentés",
    saving: "Mentés…",
    sending: "Küldés…",
    deleting: "Törlés…",
    saved: "Mentve",
    remove: "Eltávolítás",
    and: " és ",
    span,
  },

  time: {
    justNow: "épp most",
    minutes: (n: number) => `${n} perce`,
    hours: (n: number) => `${n} órája`,
    days: (n: number) => `${n} napja`,
    weeks: (n: number) => `${n} hete`,
  },

  // Each its name, and the short name a phone's bar has room for (about eight letters).
  places: {
    jobs: ["Állások", "Állások"], bookmarks: ["Mentett", "Mentett"], applied: ["Jelentkezések", "Beadva"],
    map: ["Térkép", "Térkép"], words: ["Keresésem", "Keresés"], documents: ["Dokumentumaim", "Fájlok"],
    alerts: ["Állásfigyelők", "Figyelők"], affiliate: ["Partnerprogram", "Partner"],
    admin: ["Admin", "Admin"], settings: ["Beállítások", "Beállítások"],
    help: ["Súgó és támogatás", "Súgó"],
  },

  menu: {
    places: "Oldalak",
    getApp: "Alkalmazás telepítése",
    theme: "Téma",
    light: "Világos",
    dark: "Sötét",
    aboutNeedsMore: "Írj még a Rólad részbe",
    addJob: "Állás hozzáadása",
    account: "Fiók",
    signOutAsk: "Kijelentkezés",
    stay: "Bejelentkezve maradok",
    what: {
      documents: "Önéletrajzaid, leveleid és a Rólad rész",
      words: "Szavak az állásaid kereséséhez",
      alerts: "Szólunk, amint megjelenik egy új állás",
      admin: "Az oldal, a források és a fiókok",
      settings: "Nyelv, AI-fiók, csomag és jelszó",
      affiliate: "A linked, a csatlakozók és a kereseted",
      help: "Gyors válaszok és üzenet a csapatnak",
      discord: "Beszélgess a tagokkal és a csapattal",
      app: "Új állások a zárolási képernyőn",
    },
  },

  card: {
    movedToApplied: "Áthelyezve a Jelentkezések közé",
    skipped: "Kihagyva",
    label: { cv: "Önéletrajz", cover: "Motivációs levél" },
    open: { cv: "Önéletrajz megnyitása", cover: "Motivációs levél megnyitása" },
    make: { cv: "Önéletrajz készítése", cover: "Motivációs levél készítése" },
    makeAgain: { cv: "Önéletrajz újrakészítése", cover: "Motivációs levél újrakészítése" },
    making: { cv: "Önéletrajz készül…", cover: "Motivációs levél készül…" },
    notKept: "Nincs elmentve: megtelt a tárhelyed.",
    makeRoom: "Hely felszabadítása",
    unsave: "Eltávolítás a mentettek közül",
    save: "Mentés későbbre",
    savedTitle: "Mentve",
    new: "Új",
    yourWords: "A szavaid:",
    didYouApply: "Jelöld, ha jelentkeztél",
    iApplied: "Jelentkeztem",
    notYet: "Még nem",
    applyOn: (board: string) => `Jelentkezés: ${board}`,
    skip: "Kihagyás",
    matchTitle: "1-től 10-ig: mennyire illik az állás az önéletrajzodhoz, a motivációs leveledhez és a Rólad "
      + "részhez",
    matchLabel: (fit: number) => `Illeszkedési pontszám: ${fit} a 10-ből`,
    match: (fit: number) => `Illeszkedés ${fit}/10`,
    matchLocked: "Illeszkedés ?/10",
    matchLockedLabel: "Illeszkedési pontszám, tagsággal",
    remote: "Távmunka",
    posted: (age: string) => `Megjelent ${age}`,
    found: (age: string) => `Megtaláltuk ${age}`,
    gone: "Ez az állás már nincs a listádon. Talán kihagytad, jelentkeztél rá vagy túl régi.",
    // "60–80 ezer €/év", "650–750 ezer Ft/hó": the currency after the number, as Hungarian writes it.
    salary: (min: number, max: number, currency: string, period: string) => {
      const unit = { EUR: "€", USD: "$", GBP: "£", HUF: "Ft" }[currency] ?? currency;
      const short = (value: number) => (value >= 1_000_000
        ? `${(value / 1_000_000).toLocaleString("hu", { maximumFractionDigits: 1 })} millió`
        : value >= 10_000 ? `${Math.round(value / 1000)} ezer` : value.toLocaleString("hu"));
      const range = max !== min ? `${short(min)}–${short(max)}` : short(min);
      const per = { year: "/év", month: "/hó", day: "/nap", hour: "/óra" }[period] ?? "";
      return `${range} ${unit}${per}`;
    },
  },

  jobs: {
    posted: [["Bármikor", null], ["Elmúlt 24 óra", 24], ["Elmúlt 3 nap", 72], ["Elmúlt hét", 168],
             ["Elmúlt 2 hét", 336]],
    orders: {
      best: ["A legtöbb szavaddal", "Elöl a legtöbb szavadat tartalmazó állások."],
      newest: ["Legújabb az állásoldalon", "Az állásoldalon való megjelenés szerint."],
      arrived: ["Legújabb a listádon", "A listádra kerülés szerint. Az oldal akár napokkal korábban is kitehette."],
    },
    fixIt: "Javítás az Állásfigyelőkben",
    fresh: (n: number) => `${n} új állás · Megjelenítés`,
    finding: "Állásaid keresése…",
    heading: (total: string, _one: boolean, filtered: boolean) =>
      (filtered ? `${total} állás felel meg a keresésnek` : `${total} állás illik a kulcsszavaidhoz`),
    addJob: "+ Állás hozzáadása",
    lede: "Állások a kulcsszavaiddal. Jelentkezz, mentsd el későbbre vagy hagyd ki.",
    search: "Keresés az állásaid között",
    postedLabel: "Megjelenés",
    failed: "Az állásaid nem töltődtek be. Frissítsd az oldalt és próbáld újra.",
    noneFiltered: "Ezekkel a szűrőkkel még nincs találat. Kisebb településen most lehet, hogy egy sincs, de egész nap "
      + "jönnek újak. Vegyél le egy szűrőt vagy próbálj más kulcsszavakat a Keresésemben.",
    clearFilters: "Szűrők törlése",
    noneIn: (hours: number) => `Az elmúlt ${span(hours)} alatt még nem jelent meg a keresésedhez illő állás. `
      + "Válassz hosszabb időt a „Megjelenés” alatt vagy próbálj más kulcsszavakat a Keresésemben.",
    addWords: "Keresésem megnyitása",
    none: "Itt még nincs állás. Kisebb településen kevés lehet. Egész nap jönnek újak, ezért nézz vissza később. Addig "
      + "is nézd át a kulcsszavaidat a Keresésemben: próbálj ki más szavakat és figyeld, melyik talál többet.",
    loadingMore: "További állások betöltése…",
    showMore: "További állások",
    onlyWith: "Csak ezeket tartalmazó állások",
    howMany: "Hány szavadat tartalmazza legalább egy állás",
    anyOne: "Bármelyiket",
    atLeast: (n: number) => `Legalább ${n}`,
    yourCv: "Önéletrajzod",
    noCvYet: "Csak ahol még nincs önéletrajzod",
    sortBy: "Rendezés",
    chipWords: (n: number) => `Legalább ${n} szavad`,
    chipNoCv: "Még nincs önéletrajz",
  },

  map: {
    live: "Élő",
    jobs: "állás",
    searching: "keresés…",
    justFound: "Épp most találtuk",
    find: "Állások keresése a térképen",
    showJobs: "Állások mutatása",
    showMap: "Térkép mutatása",
    search: "Állás vagy város",
    towns: "Városok",
    townJobs: (_n: number, shown: string) => `${shown} állás`,
    whereOnMap: "Hol a térképen",
    world: "Világ",
    theWorld: "A világ",
    hints: { world: "Kattints egy kontinensre és megjelennek az állásai.",
             continent: "Kattints egy országra és megjelennek az állásai.", country: "Kattints a tengerre és visszajutsz." },
    pickContinent: "Kontinens választása",
    pickCountry: "Ország választása",
    pickRegion: "Régió választása",
    pickTown: "Város választása",
    whereHint: "Kattints a térképen egy kontinensre, aztán egy országra.",
    scoreHint: "Mennyire illik egy állás az önéletrajzodhoz. Pontszámot csak az Állások oldaladon lévő állások "
      + "kapnak.",
    mine: "Bármelyik kulcsszavammal",
    mineHint: "A Keresésem kulcsszavai.",
    mineChip: "Kulcsszavaim",
    waiting: (n: string) => `Itt ${n} újabb állás egyelőre csak tagoknak érhető el.`,
    noneFor: (q: string) => `Itt még nincs állás erre: „${q}”.`,
    none: "Itt még nincs állás.",
    jobsHere: (n: string) => `${n} ÁLLÁS`,
    stages: ["Elfogás", "Kódtörés", "Ellenőrzés", "Bemérés", "Térképre"],
    places: "Helyek",
    outlines: "Körvonalak",
  },

  membership: {
    moveUp: "Váltás Tagságra",
    become: "Legyél tag",
    waiting: (n: string, hours: number) => <><b>{n}</b> új állás az elmúlt {hours} órában</>,
    unlock: "Feloldás",
    notNow: "Most nem",
    tryFree: (days: number) => `Próbáld ki ${days} napig ingyen`,
    locked: {
      alerts: ["Állásfigyelők", "Szólunk a telefonodon vagy Telegramon, amint megjelenik egy új állás."],
      match_scores: ["Illeszkedési pontszám",
        "Minden állásnál látod, mennyire illik hozzád 10-ből, és szűrhetsz is rá."],
      cvs: ["Önéletrajz és motivációs levél",
        "Minden álláshoz külön önéletrajz és motivációs levél a saját önéletrajzodból."],
      add_job: ["Állás hozzáadása",
        "Máshol talált állást is hozzáadhatsz. Az önéletrajzot és a levelet itt készíted el hozzá."],
    },
    givenByTeam: "A csapattól kapott tagság.",
    givenOnHold: "A csapattól kapott tagság. A saját előfizetésed addig szünetel és nem fizetsz érte.",
    trial: (starter: boolean) => (starter ? "Alap, ingyenes kipróbálás" : "Ingyenes kipróbálás"),
    active: (starter: boolean) => (starter ? "Alap, aktív" : "Aktív"),
    // A date is written with its closing dot ("december 18."), so none follows it.
    wontRenew: (name: string, date: string) => `${name} eddig: ${date} Nem újul meg.`,
    until: (name: string, date: string | null, then: string | null) =>
      `${name}${date ? ` eddig: ${date}` : "."}${then ? ` Utána ${then}.` : ""}`,
    activeNext: (name: string, next: string | null) => `${name}.${next ? ` Következő fizetés: ${next}` : ""}`,
    pastDue: "Az utolsó fizetésed nem sikerült. Rendezésig a fiókod az ingyenes csomagon marad.",
    paused: "Szünetel. Addig a fiókod az ingyenes csomagon van.",
    ended: (date: string | null) => `${date ? `Megszűnt: ${date}` : "Megszűnt."} A fiókod az ingyenes csomagon van.`,
    admin: "Adminisztrátorként hozzáférsz.",
    free: "Az ingyenes csomag.",
    // "4,99 € havonta", "25 € 3 havonta".
    price: (amount: string, interval: string, count: number) => {
      const every = { day: "naponta", week: "hetente", month: "havonta", year: "évente" }[interval] ?? interval;
      return `${amount} ${count === 1 ? every : `${count} ${every}`}`;
    },
    stripeFailed: "A Stripe fizetési oldala nem töltődött be. Nézd meg az internetkapcsolatodat és töltsd újra az "
      + "oldalt.",
    openingCheckout: "A Stripe biztonságos fizetési oldalának megnyitása…",
    cardTitle: "Tagságod",
    lastPayment: (amount: string, date: string) => `Utolsó fizetés: ${amount}, ${date}`,
    openingStripe: "A Stripe megnyitása…",
    invoices: "Számláid",
    manage: "Tagság kezelése",
    backToPlans: "← Vissza a csomagokhoz",
    back: "← Vissza",
    startStarter: "Kezdd az Alap csomaggal",
    startMembership: "Tagság indítása",
    afterDaysFree: (days: number) => `, ${days} nap ingyenes kipróbálás után`,
    cardKept: "A bankkártyádat a Stripe kezeli. Az ingyenes napok végéig semmit sem vonunk le.",
    paidSecurely: "Biztonságos fizetés a Stripe-on keresztül. Bármikor lemondható.",
    notSetUpPickFree: "A fizetés még nincs beállítva. Egyelőre válaszd az Ingyenes csomagot.",
    notSetUp: "A fizetés még nincs beállítva. Próbáld újra később.",
    choose: "Válassz csomagot",
    chooseLede: "Kezdd ingyen vagy lásd elsőként az összes állást. Bármikor válthatsz.",
    plansFailed: "A csomagok nem töltődtek be. Töltsd újra az oldalt.",
    changePlan: "Csomag módosítása",
    switchTo: { member: "Váltás Tagságra", starter: "Váltás az Alap csomagra" },
    switchNow: (amount: string) => `Ma fizetendő: ${amount}. Ezzel ma új hónap indul. A mostani csomagodból `
      + "megmaradt napok árát nem számítjuk be.",
    stay: "Maradok a Tagságnál",
    cancel: "Tagság lemondása",
    youreMember: "Tag vagy",
    youreOnStarter: "Az Alap csomag a tiéd",
    gains: {
      now: "Azonnali állások",
      alerts: "Állásfigyelők",
      match_score: "Illeszkedési pontszám",
      match_filter: "Szűrés pontszám szerint",
      cvs: "Önéletrajz állásonként",
      covers: "Motivációs levél",
      add_job: "Állás hozzáadása linkkel",
      ats_checks: "ATS-ellenőrzés",
      team_access: "Csevegés a csapattal",
    },
    gainWait: (wait: string) => `Állások ${wait} késéssel`,
    joined: (n: string) => `${n} új állás került a listádra`,
    seeJobs: "Mutasd az állásaimat",
    paymentFailed: "Az utolsó fizetésed nem sikerült",
    pausedTitle: "Tagságod szünetel",
    settleAt: (owed: boolean) => (owed ? "Fizesd ki a Stripe-on és minden újra elérhető lesz."
      : "Folytasd a Stripe-on és minden újra elérhető lesz."),
    payNow: "Fizetés most",
    resume: "Folytatás",
    plan: "Csomag",
  },

  affiliate: {
    title: "Partnerlinked",
    lede: "Oszd meg. Ha valaki ezzel csatlakozik és fizet, minden fizetéséből részesedsz.",
    terms: "Partneri feltételek (angolul)",
    none: "A linked még nem készült el. Elkészítjük, amint megbeszéltük a részesedésedet.",
    failed: "A linkjeid nem töltődtek be. Töltsd újra az oldalt.",
    copy: "Link másolása",
    copied: "Másolva",
    code: (code: string) => `Fizetéskor kóddal is beírható: ${code}`,
    takesOff: (percent: number, duration: string, months: number | null) => `${percent}% kedvezményt kapnak ${
      duration === "repeating" ? `${months} hónapig`
        : duration === "once" ? "az első fizetésükre" : "minden fizetésükre"}.`,
    earns: (percent: number, months: number) => `Minden fizetésük ${percent}%-a a tiéd${
      months ? ` ${months} hónapig` : ""}.`,
    ended: "Ez a link már nem működik. Akik ezzel jöttek, azok után továbbra is részesedsz.",
    joined: "Regisztráltak",
    started: "Előfizettek",
    earnings: "Kereseted",
    month: "Hónap",
    reading: "A hónap összesítése…",
    statementFailed: "Ez a hónap nem töltődött be. Töltsd újra az oldalt.",
    nothing: "Ebben a hónapban nem volt fizetés.",
    payments: "Beszámított fizetések",
    paid: "Összegük adó nélkül",
    earned: "Részesedésed",
    waiting: "Még függőben",
    many: (n: number) => `${n} fizetés`,
    undone: "Visszatérítve",
    waits: (days: number, date: string) => `Egy fizetés akkor számít bele, ha ${days} napig nem térítik vissza. `
      + `A hónap lezárul: ${date}`,
    final: (date: string) => `Ez a hónap lezárult. Az utalás határideje: ${date}`,
    sent: (amount: string, date: string) => `Kifizettük: ${amount}, ${date}`,
  },
  auth: {
    checkEmail: "Nézd meg a postafiókodat",
    signupSent: (email: ReactNode) => <>Ha ez a cím regisztrálható, küldtünk ide egy megerősítő linket:{" "}
      <strong>{email}</strong>. Nyisd meg és visszahoz ide a csomagválasztáshoz.</>,
    nothingArriving: "Nem jött meg? Nézd meg a spam mappát vagy kérj új linket.",
    signIn: "Bejelentkezés",
    createYourAccount: "Fiók létrehozása",
    email: "E-mail-cím",
    password: "Jelszó",
    // The documents are in English (`legal.englishOnly`), and the box says so.
    agree: (page: (name: "terms" | "privacy" | "cookies" | "data", label: string) => ReactNode) => <>
      Elfogadom a {page("terms", "Felhasználási feltételeket")} a felelősségünk korlátozásával együtt. Elolvastam
      az {page("privacy", "Adatvédelmi szabályzatot")}, a {page("cookies", "Sütikről szóló tájékoztatót")}{" "}
      és az {page("data", "Adathasználati szabályzatot")} (angol nyelvűek).</>,
    working: "Folyamatban…",
    createAccount: "Fiók létrehozása",
    withCode: (code: string) => <>Kódod: <strong>{code}</strong>. Elmentjük a fiókodhoz és az első fizetésednél
      használjuk, ha még érvényes.</>,
    newHere: "Új vagy itt? ",
    haveAccount: "Már van fiókod? ",
    createAnAccount: "Hozz létre egy fiókot",
    signInInstead: "Inkább bejelentkezem",
    forgot: "Elfelejtett jelszó",
    tickBox: "A feltételek elfogadásához jelöld be a négyzetet.",
    termsFailed: "A feltételeink nem töltődtek be. Töltsd újra az oldalt és próbáld újra.",
    resent: "Elküldtük. Mindig a legújabb link működik.",
    sending: "Küldés…",
    sendNewLink: "Új link küldése",
    missingToken: "A linkből hiányzik a kód. Használd az e-mailben kapott linket.",
    linkFailed: "Ez a link nem működött.",
    linkFailedTitle: "Ez a link nem működött",
    confirming: "Megerősítés…",
    checkingLink: "A link ellenőrzése.",
    alreadyConfirmed: "Már megerősítetted az e-mail-címedet? ",
    resetSent: (email: ReactNode) => <>Ha van fiók ehhez a címhez, már úton a jelszó-visszaállító link:{" "}
      <strong>{email}</strong>. Egyszer használható és egy óra múlva lejár. Mindig a legújabb számít.</>,
    resetTitle: "Jelszó visszaállítása",
    resetLede: "Add meg a regisztrációs e-mail-címedet és küldünk egy visszaállító linket.",
    sendResetLink: "Visszaállító link küldése",
    remembered: (link: ReactNode) => <>Eszedbe jutott? {link}</>,
    newPassword: "Új jelszó",
    passwordReset: "Jelszó visszaállítva",
    signedOutEverywhere: "Minden eszközödön kijelentkeztettünk. Jelentkezz be az új jelszóval.",
    chooseNew: "Új jelszó megadása",
    setting: "Beállítás…",
    setPassword: "Jelszó beállítása",
    linkExpired: (link: ReactNode) => <>Lejárt a link? {link}</>,
    requestAnother: "Kérj újat",
    atLeast: "Legalább 9 karakter.",
    confirm: (label: string) => `${label} még egyszer`,
    notSame: "A két jelszó nem egyezik.",
  },

  setup: {
    steps: { documents: "Önéletrajz", review: "Keresés" },
    title: "Profilod beállítása",
    upload: "Töltsd fel az önéletrajzodat",
    uploadLede: "Sok állásoldal új állásait gyűjtjük egy listába neked. Az önéletrajzodból tudjuk meg, melyek "
      + "kellenek: elolvassuk és beállítjuk belőle a keresésedet.",
    next: "Tovább",
    backToCv: "← Önéletrajz",
    right: "Nézd át a keresésedet",
    rightLede: "Az önéletrajzodból töltöttük ki. Ez dönti el, milyen állásokat látsz. Javítsd ki, ami nem stimmel. "
      + "Utána jöhetnek az állásaid. Bármikor átírhatod a Keresésem oldalon.",
  },

  legal: {
    names: { terms: "Felhasználási feltételek", privacy: "Adatvédelem", cookies: "Sütik", data: "Adathasználat" },
    back: "← Vissza",
    failed: "Az oldal most nem tölthető be. Nézd meg az internetkapcsolatodat és próbáld újra.",
    englishOnly: "Jogi dokumentumaink egyelőre csak angol nyelven érhetők el.",
  },

  app: {
    serverAnswered: (status: number) => `A szerver hibakóddal válaszolt: ${status}.`,
    noConnection: "Nincs kapcsolat a szerverrel.",
    cantReach: "A Mahoraga most nem érhető el.",
    checkBrowser: "Az oldalnak előbb ellenőriznie kell ezt a böngészőt. Töltsd újra az oldalt és próbáld újra.",
    wentWrong: (status: number) => `Hiba történt (hibakód: ${status}). Töltsd újra az oldalt és próbáld újra.`,
    notSaved: "Nincs mentve. Nézd meg az internetkapcsolatodat és módosítsd újra.",
    switchTo: (dark: boolean) => (dark ? "Váltás sötét módra" : "Váltás világos módra"),
    noThanks: (term: string) => `Nem kérem: ${term}`,
    typeWord: "Írj be egy szót",
    removeWord: (word: string) => `Eltávolítás: ${word}`,
    longWords: (words: string) => `A hosszú kifejezések kevesebb állást találnak: ${words}. Egy-két szó működik a `
      + "legjobban.",
    suggestedHide: "Javaslatok: kattints egyre és elrejtjük az ilyen állásokat",
    suggestedAdd: "Javaslatok: kattints egyre a hozzáadáshoz",
    addTo: (label: string) => `Hozzáadás ide: ${label}`,
    tooShort: (n: number) => `A kulcsszó legalább ${n} betűs legyen.`,
    tooLong: (n: number) => `A kulcsszó legfeljebb ${n} betűs lehet. Próbálj rövidebbet.`,
    tooMany: (n: number) => `Elérted a maximumot: ${n} kulcsszavad van. Új hozzáadásához vegyél ki egyet.`,
    add: "+ Hozzáadás",
    typeToFind: "Kezdj el gépelni",
    tips: "Tippek",
    matching: "Találatok: kattints egyre a hozzáadáshoz",
    mostPicked: (most: number) => `Ennél többet nem választhatsz: ${most}.`,
    readingFile: "A fájl beolvasása…",
    dropHint: "vagy húzd ide · PDF, Word vagy szövegfájl",
    joinDiscord: "Csatlakozz a Discordunkhoz",
    loadingJob: "A teljes álláshirdetés betöltése…",
    noText: "Az állásoldal nem adta meg a hirdetés szövegét. Nyisd meg és olvasd el ott.",
  },

  saved: {
    title: "Mentett",
    count: (n: number) => `${n} mentett állás`,
    match: (n: number) => `${n} mentett állás felel meg a keresésnek`,
    none: "Még nincs mentett állásod",
    lede: "Kattints egy állásnál a „Mentés későbbre” gombra és itt marad.",
    search: "Keresés a mentett állások között",
    noneMatch: "Egyik mentett állásod sem felel meg.",
    failed: "A mentett állásaid nem töltődtek be. Frissítsd az oldalt és próbáld újra.",
  },

  applied: {
    steps: { applied: "Jelentkezve", interview: "Interjú", offer: "Ajánlat", hired: "Felvettek" },
    next: { applied: "Behívtak interjúra", interview: "Ajánlatot kaptam", offer: "Megkaptam az állást" },
    standings: { applied: "Még nincs válasz", interview: "Interjú", offer: "Ajánlat", hired: "Felvettek",
                 rejected: "Most nem jött össze" },
    appliedOn: (date: string) => `Jelentkezés napja: ${date}`,
    applications: (n: number) => `${n} jelentkezés`,
    loading: "Jelentkezéseid…",
    someOf: (shown: number, total: number) => `${total} jelentkezésedből ${shown}`,
    appliedTo: (n: number) => `${n} állásra jelentkeztél`,
    failed: "A jelentkezéseid nem töltődtek be. Frissítsd az oldalt és próbáld újra.",
    lede: "A „Jelentkeztem” gombbal jelölt állások. Ha válaszolnak, kattints a következő lépésre.",
    emptyLede: "Ha jelentkeztél egy állásra, kattints rajta a „Jelentkeztem” gombra és itt megőrizzük.",
    seeJobs: "Állásaid megtekintése",
    search: "Keresés a jelentkezések között",
    show: (n: number) => `${n} jelentkezés megjelenítése`,
    whereItStands: "Hol tart",
    stepsHint: "Csak a kiválasztott lépésnél tartó jelentkezéseidet látod.",
    noneMatch: "Egyik jelentkezésed sem felel meg.",
    weekdays: ["H", "K", "Sze", "Cs", "P", "Szo", "V"],
    calendar: "Naptár",
    inMonth: (month: string) => `Jelentkezéseid: ${month}`,
    monthBefore: "Előző hónap",
    monthAfter: "Következő hónap",
    onDay: (date: string, n: number) => `${date}: ${n ? `${n} jelentkezés` : "nincs"}`,
    sums: ["Jelentkezések", "Napok jelentkezéssel", "Egymást követő napok"],
    appliedAgo: (age: string) => `Jelentkeztél ${age}`,
    openJob: "Az állás megnyitása",
    didNotApply: "Nem jelentkeztem",
    takeOffTitle: "Eltávolítás a Jelentkezések közül",
    leaves: (title: ReactNode) => <><strong>{title}</strong>: lekerül a Jelentkezések közül és újra megjelenhet az
      állásaid között.</>,
    takeOff: "Eltávolítás",
    keep: "Megtartás",
    track: "Hol tart ez a jelentkezés",
    notThisTime: "Most nem jött össze",
    notThisTimeHint: "Most nem jött össze: elutasítás vagy nem jött válasz",
    ended: "Lezárva",
    undoStep: "Az utolsó lépés visszavonása",
  },

  documents: {
    title: "Dokumentumaim",
    lede: "Az önéletrajzod, az adatok, amikből írunk, és minden önéletrajz és motivációs levél, amit az állásaidhoz "
      + "készítettünk.",
    madeForYou: "Önéletrajzok és motivációs levelek",
    yourDetails: "Amiből megírjuk őket",
    detailsLede: "A saját önéletrajzod, a neved, a linkjeid és amit még magadról írsz. Minden önéletrajzot és "
      + "motivációs levelet ezekből írunk, ezért tartsd őket naprakészen.",
    looks: "Önéletrajzaid és motivációs leveleid megjelenése",
    foundWords: (n: number) => `${n} új szót találtunk.`,
    seeInSearch: "Megtekintés a Keresésemben",
    ages: [["Bármikor készült", null], ["Több mint egy hete készült", 7], ["Több mint egy hónapja készült", 30],
           ["Több mint 3 hónapja készült", 90]],
    keptHere: "Kattints egy állásnál az „Önéletrajz készítése” vagy a „Motivációs levél készítése” gombra és az új "
      + "dokumentum ide kerül. Megnyithatod, átírhatod vagy letöltheted PDF-ben. Minden álláshoz mindkettőből a "
      + "legújabbat őrizzük meg.",
    storageUsed: "Felhasznált tárhely",
    used: (used: string, of: string, full: boolean) =>
      `${used} / ${of} felhasználva${full ? ": megtelt. Új dokumentumot csak törlés után őrzünk meg" : ""}`,
    needMembership: "Önéletrajz és motivációs levél minden álláshoz a tagsággal jár.",
    noneYet: (makes: boolean) => `Még nincs ilyen.${makes
      ? " Kattints az „Önéletrajz készítése” gombra egy állásnál és itt megőrizzük." : ""}`,
    showAll: (n: number) => `Az összes (${n}) megjelenítése`,
    searchMade: "Keresés állás vagy cég szerint",
    searchLabel: "Keresés a dokumentumaid között",
    made: "Készült",
    noneMatch: "Egyik sem felel meg.",
    goneJob: "Már nem szereplő állás",
    editDoc: (name: string) => `Szerkesztés: ${name}`,
    deleteDoc: (name: string) => `Törlés: ${name}`,
    download: "Letöltés",
    delete: "Törlés",
    deleting: "Törlés…",
    keep: "Megtartás",
    deleteShown: (n: number, all: boolean) => (n === 1 ? "Ennek törlése" : all ? `Az összes (${n}) törlése`
      : `Ezek (${n}) törlése`),
    deleteShownTitle: (n: number) => (n === 1 ? "Dokumentum törlése" : `${n} dokumentum törlése`),
    goneForGood: "Véglegesen törlődnek. Bármelyiket újra elkészítheted az állásánál.",
    kinds: { cv: "Önéletrajz", cover_letter: "Motivációs levél" },
    otherFile: "Egyéb fájl",
    uploadedAgo: (age: string) => `Feltöltve ${age}`,
    charsRead: (n: string) => `${n} karakter beolvasva`,
    everyFile: "Minden bekapcsolt fájlból írunk. Ha kikapcsolsz egyet, megmarad, csak nem használjuk.",
    uploaded: "Feltöltött fájlok",
    useFile: (name: string) => `Használat: ${name}`,
    inUse: "Használatban",
    notUsed: "Nincs használatban",
    downloadFile: (name: string) => `Letöltés: ${name}`,
    removeFile: (name: string) => `Eltávolítás: ${name}`,
    whatFile: "Válaszd ki a fájl típusát",
    isIt: (name: string) => <><strong>{name}</strong>: ez az önéletrajzod vagy egy motivációs levél?</>,
    myCv: "Az önéletrajzom",
    aCover: "Motivációs levél",
    uploadCover: "Motivációs levél feltöltése",
    uploadCv: "Önéletrajz feltöltése",
    uploadFile: "Fájl feltöltése",
    removeTitle: (name: string) => `Eltávolítás: ${name}`,
    removeBody: "Törlődik a dokumentumaid közül. Ha újra kell, töltsd fel ismét.",
    removeIt: "Eltávolítás",
    aboutYou: "Rólad",
    words: (n: number) => `${n.toLocaleString("hu")} szó`,
    over: (count: string, most: string) =>
      `${count}. Legfeljebb ${most} szó lehet. Rövidíts rajta egy kicsit a mentéshez.`,
    enough: (count: string, most: string) => `${count}. Ez elég a munkához. Legfeljebb ${most} szót írhatsz.`,
    short: (count: string, enough: number) => `${count}. Írj ${enough} szónál többet.`,
    empty: (enough: number) => `Írj ${enough} szónál többet.`,
    yourName: "A neved",
    nameHint: "Ez kerül minden önéletrajzod tetejére.",
    yourLinks: "Linkjeid",
    linksHint: "LinkedIn, portfólió vagy saját weboldal. Nem kötelező.",
    linksPlaceholder: "linkedin.com/in/nev",
    notSavedName: "Még nincs mentve: írd be a neved.",
  },

  addJob: {
    back: "← Állásaid",
    title: "Adj hozzá egy máshol talált állást",
    lede: "Illeszd be ide a linkjét. Ha már megvan nálunk, megmutatjuk. Ha nincs, beolvassuk az oldaláról és "
      + "hozzáadjuk.",
    link: "Az állás linkje",
    reading: "Az állás beolvasása…",
    find: "Állás keresése",
    forMembers: "Állást linkkel a tagsággal adhatsz hozzá.",
    added: "Hozzáadott állásaid",
    failed: "A hozzáadott állásaid nem töltődtek be. Frissítsd az oldalt és próbáld újra.",
    openPage: "Az oldal megnyitása",
    known: "Ez az állás már megvan nálunk. Itt van.",
    typed: "Elmentettük. Csak a fiókodban látszik és már készülhet hozzá önéletrajz.",
    read: "Hozzáadtuk. Itt van és már készülhet hozzá önéletrajz.",
    closed: "Erre az állásra már nem lehet jelentkezni.",
    nothing: "Nem tudtuk beolvasni azt az oldalt. Másold át róla az állást az alábbi mezőkbe.",
    part: "Csak egy részét tudtuk beolvasni. Nézd át, töltsd ki a hiányzó részt és mentsd el.",
    jobTitle: "Munkakör",
    company: "Cég",
    where: "Hol",
    whereHint: "Város, ország vagy Távmunka.",
    what: "Miről szól az állás",
    whatHint: "Másold be a teljes leírást az állás oldaláról.",
    save: "Állás mentése",
  },

  bell: {
    events: {
      "telegram.broken": ["Leállt a Telegram-kézbesítés", "A Telegram már nem fogadja az üzeneteinket. Ha letiltottad "
        + "a botot, kapcsold össze újra az Állásfigyelők oldalon."],
      "account.password_changed": ["Megváltozott a jelszavad", "Minden munkamenetből kijelentkeztettünk. Ha nem tudsz "
        + "róla, azonnal állíts be új jelszót a bejelentkezési oldalon."],
      "document.not_ready": ["Egy dokumentumot nem sikerült elkészíteni"],
      "documents.storage_full": ["Megtelt a dokumentumtárhelyed", "Az új önéletrajzokat és motivációs leveleket most "
        + "nem mentjük el. Törölj néhányat a Dokumentumaim oldalon. Addig mindegyik csak rövid ideig tölthető le az "
        + "elkészülte után."],
      "document.needs_ai_account": ["Kapcsold össze az AI-fiókodat a dokumentumokhoz", "A Beállításokban kapcsold össze "
        + "az AI-fiókodat és kattints újra a készítés gombra."],
      "document.needs_upload": ["Töltsd fel, amiből a dokumentum készül", "Töltsd fel vagy kapcsold be az önéletrajzodat "
        + "vagy motivációs leveledet a Dokumentumaim oldalon. Utána kattints újra a készítés gombra."],
      "document.needs_membership": ["Önéletrajzot és motivációs levelet a tagsággal készíthetsz"],
    },
    label: "Értesítések",
    unread: (n: number) => `${n} olvasatlan értesítés`,
    markAll: "Összes megjelölése olvasottként",
    deleteAll: "Összes értesítés törlése",
    deleteAllShort: "Összes törlése",
    writeNow: "Megírom most",
    empty: "Még semmi. Itt jelenik meg minden, amit érdemes tudnod a fiókodról.",
    dismissOne: (title: string) => `Elvetés: ${title}`,
    dismiss: "Elvetés",
  },

  about: {
    uses: { scores: "pontozzuk az állásokat", find: "több illő állást találjunk",
            write: "megírjuk az önéletrajzaidat és motivációs leveleidet" },
    why: (uses: string, enough: number) => `Arra használjuk, hogy ${uses}. Írj ${enough} szónál többet.`,
    context: (uses: string) => `Amit ide írsz, azt arra használjuk, hogy ${uses}. Minél többet írsz, annál jobb.`,
    helps: "Ezek segítenek a legtöbbet",
    kinds: [
      "Amit munkán kívül csináltál: projektek, önkéntesség, mellékállás, versenyek.",
      "Hogyan végezted a munkádat és mi változott tőle. A számok sokat segítenek.",
      "Amit még nem csináltál vagy csak kipróbáltál. Így sosem írjuk rólad, hogy csináltad.",
    ],
    quick: "A leggyorsabb út",
    quickHow: "Kérd meg az AI-t, amit már használsz (például a ChatGPT-t vagy a Claude-ot), hogy írja meg veled. "
      + "Másold ki a kérdésünket, illeszd be oda, aztán a válaszát másold ide.",
    copy: "Kérdés másolása",
    copied: "Kimásolva",
    ask: "Egy álláskereső oldal „Rólad” részét töltöm ki. Ebből írja meg az önéletrajzaimat és a motivációs "
      + "leveleimet. Segíts megírni. Használd, amit már tudsz rólam, és kérdezz egyesével, amíg meg nem tudod:\n"
      + "- minden munkahelyemet: mit csináltam, hogyan csináltam és mi változott tőle, számokkal, ahol tudom\n"
      + "- amit a munkáimon kívül csináltam: projektek, önkéntesség, mellékállás, versenyek\n"
      + "- a végzettségemet, a bizonyítványaimat, az eszközöket, amiket használok, és a nyelveket, amiket beszélek\n"
      + "- milyen állást szeretnék legközelebb, és miért\n"
      + "- amit még nem csináltam vagy csak kipróbáltam\n"
      + "Aztán írd meg az egészet egyes szám első személyben, egyszerű mondatokban. Csak azt írd le, amit "
      + "elmondtam vagy biztosan tudsz rólam. A címemet és a telefonszámomat hagyd ki.",
    check: "Mielőtt beilleszted, olvasd el a válaszát. Ebből írjuk az önéletrajzaidat. Húzz ki belőle mindent, "
      + "ami nem igaz.",
    addMore: "Írj többet magadról",
    written: (n: number, why: string) => `Eddig ${n} szót írtál. ${why}`,
    tellUs: "Mesélj magadról",
  },

  looks: {
    what: { cv: "Önéletrajzaid", cover: "Motivációs leveleid" },
    change: { cv: "Önéletrajzaid kinézetének módosítása", cover: "Motivációs leveleid kinézetének módosítása" },
    pick: { cv: "Válaszd ki az önéletrajzaid kinézetét", cover: "Válaszd ki a motivációs leveleid kinézetét" },
    now: (kind: Kind, look: string) => `${kind === "cv" ? "Önéletrajzaid" : "Motivációs leveleid"} mostantól így `
      + `néznek ki: ${look}.`,
    intro: "Minden önéletrajzod és motivációs leveled a választott kinézetben és színben készül.",
    own: "A kinézet saját színe",
    colour: (name: ReactNode) => <>Szín: <strong>{name}</strong></>,
    colours: { navy: "Sötétkék", blue: "Kék", teal: "Kékeszöld", green: "Zöld", purple: "Lila", wine: "Bordó",
               rust: "Rozsdabarna", graphite: "Grafitszürke" },
    tapOne: "Kattints egyre és azt használjuk. Mindegyiket könnyen olvassa ember és gép is.",
  },

  photo: {
    onCvs: "Fénykép az önéletrajzaidon",
    offer: "Fénykép az önéletrajzaidon, ha szeretnéd",
    why: "Magyarországon és Németországban sok munkaadó fényképes önéletrajzot vár.",
    choose: "Fénykép kiválasztása",
    change: "Fénykép cseréje",
    remove: "Fénykép törlése",
    yours: "A fényképed",
    onlyHere: "Soha nem tároljuk a fényképedet. Csak ezen a telefonon vagy gépen marad, ezért minden eszközödön külön "
      + "add hozzá. Kijelentkezéskor törlődik.",
    fromNow: "Mostantól az új önéletrajzaidon lesz hely a fényképednek.",
    notHere: "A fényképed nincs ezen a telefonon vagy gépen, ezért ez az önéletrajz nélküle töltődik le.",
    notAPicture: "Ezt a képet nem tudtuk megnyitni. Próbáld meg egy JPG vagy PNG fotóval.",
    notKept: "Ez a böngésző nem tudta megőrizni a fényképedet. Ha privát ablakot használsz, nyisd meg egy normál "
      + "ablakban.",
  },

  build: {
    ready: (kind: Kind, title?: string | null) => `Elkészült ${kind === "cv" ? "az önéletrajzod" : "a motivációs "
      + "leveled"} ehhez az álláshoz${title ? `: ${title}` : ""}.`,
    failed: (kind: Kind, title?: string | null) => `Nem sikerült elkészíteni ${kind === "cv" ? "az önéletrajzodat"
      : "a motivációs leveledet"} ehhez az álláshoz${title ? `: ${title}` : ""}.`,
    notStarted: (kind: Kind) => `Nem sikerült elindítani ${kind === "cv" ? "az önéletrajzod" : "a motivációs leveled"} `
      + "készítését. Kattints újra a készítés gombra.",
    today: "Mára ennyi dokumentumot készíthettél. Holnap újra készíthetsz.",
    paused: "A dokumentumkészítés most szünetel egy kicsit. Próbáld újra hamarosan.",
    didNotWork: "Ez nem sikerült. Próbáld újra.",
    notThisTime: "Ezúttal nem sikerült elkészíteni. Próbáld újra.",
    deleted: "Ezt törölték. Készítsd el újra.",
    linkFirst: "Előbb kapcsold össze az AI-fiókodat",
    linkFirstBody: (kind: Kind) => `${kind === "cv" ? "Önéletrajzodat" : "Motivációs leveledet"} egy már meglévő AI-fiók `
      + "írja. Kapcsold össze egyszer és indul a készítés.",
    uploadFirst: (cv: boolean) => (cv ? "Előbb töltsd fel az önéletrajzodat" : "Előbb tölts fel egy motivációs levelet"),
    writtenFrom: (cv: boolean) => (cv ? "Az új önéletrajzokat a saját önéletrajzodból írjuk."
      : "A motivációs leveleket egy korábbi leveledből írjuk."),
    making: (kind: Kind, title: ReactNode) => <>{kind === "cv" ? "Önéletrajzod" : "Motivációs leveled"} készül
      {title ? <> ehhez: <strong>{title}</strong></> : null}…</>,
    view: "Megnyitás",
  },

  docview: {
    edit: "Szerkesztés",
    pages: (n: number) => `${n} oldal`,
    tapToRead: "Kattints az oldalra és nagyobb betűkkel olvashatod.",
    tapForPage: "Kattints rá újra és a teljes oldalt látod.",
    bigger: "Szerkesztéshez felnagyítottuk. Mentés után ugyanúgy néz ki, mint eddig.",
    typeHere: "Kattints az oldalra és írj.",
    page: (n: number) => `${n}. oldal`,
    madeBefore: "Ez egy régebbi dokumentum. Itt nem nyitható meg, de letöltheted vagy újra elkészítheted az állásánál.",
    notOpened: "Nem sikerült megnyitni. Próbáld újra vagy készítsd el újra az állásánál.",
    saveTitle: "Módosítások mentése",
    saveBody: () => "A módosított változat kerül a régi helyére és ezt töltheted le.",
    dontSave: "Elvetés",
    keepEditing: "Szerkesztés folytatása",
    saved: (pages: number | null, changed: boolean) => `Mentve.${changed && pages ? ` Most ${pages} oldalas.` : ""}`,
    notSaved: "Nem sikerült menteni. Próbáld újra.",
  },

  install: {
    added: "A Mahoraga a kezdőképernyődön van. Nyisd meg onnan.",
    title: "Töltsd le a Mahoraga alkalmazást",
    lede: "Ott lesz a kezdőképernyődön, mint bármelyik másik alkalmazás. Áruházból sem kell letölteni.",
    lockScreen: "Értesítések a zárolási képernyőn",
    lockScreenMore: (apple: boolean) => `Amint megjelenik egy állás, amit keresel, már szólunk is.${apple
      ? " iPhone-on csak az alkalmazásban kapsz értesítést." : ""}`,
    oneTap: "Egy kattintásra az állásaid",
    oneTapMore: "Rögtön a kezdőképernyőről, címet sem kell beírnod.",
    full: "Teljes képernyő",
    fullMore: "Böngészősávok nélkül, csak az állásaid.",
    how: "Így teheted ki",
    gotIt: "Értem",
    apple: [
      ["Kattints a Megosztás gombra", " A négyzet a nyíllal a böngésző sávjában vagy a ⋯ alatt."],
      ["Kattints a Főképernyőhöz adás pontra", " Ha nem látod, görgess lejjebb a listában."],
      ["Nyisd meg a Mahoragát a kezdőképernyőről", " Ott jelentkezz be egyszer és kész."],
    ],
    other: [
      ["Kattints a böngésző menüjére", " A ⋮ a képernyő tetején vagy alján."],
      ["Kattints az Alkalmazás telepítése vagy a Hozzáadás a kezdőképernyőhöz pontra", ""],
      ["Nyisd meg a Mahoragát a kezdőképernyőről", ""],
    ],
  },

  discord: {
    back: {
      linked: "Összekapcsoltuk a Discord-fiókodat. Csatlakozz a szerverhez, ott vár a csomagodhoz tartozó szerep.",
      cancelled: "Nem kapcsoltuk össze a Discord-fiókodat.",
      failed: "Nem sikerült összekapcsolni a Discord-fiókodat. Próbáld újra egy perc múlva.",
    },
    why: "Kérj segítséget a jelentkezéseidhez, beszélgess más álláskeresőkkel és mondd el nekünk, mit szeretnél "
      + "legközelebb.",
    linkedAs: (name: string) => `Összekapcsolva: ${name}`,
    link: "Kapcsold össze a Discord-fiókodat",
    roleWaiting: "A csomagodhoz tartozó szerep vár a szerveren.",
    unlink: "Leválasztás",
    soItKnows: "Így a szerver látja a csomagodat és megkapod a hozzá tartozó szerepet.",
    linkMine: "Discord-fiókom összekapcsolása",
    join: "Csatlakozás a szerverhez",
    hello: "Aztán gyere és köszönj be.",
  },

  help: {
    title: "Súgó és támogatás",
    lede: "Elöl a gyors válaszok. Ha nem találod, amit keresel, írj nekünk és válaszolunk.",
    answers: [
      ["Üres Állások oldal",
       "Az Állások oldalon azok az állások vannak, amelyekben benne van valamelyik zöld szavad és a Keresésem "
       + "oldalon kiválasztott országokban és nyelveken vannak. Ha kevés van vagy egy sincs, adj hozzá több szót "
       + "vagy több országot. Az Ingyenes és az Alap csomaggal az új állások később érnek el hozzád mint a tagokhoz, "
       + "ezért lassabban telik meg az oldalad."],
      ["Így választjuk ki az állásaidat",
       "Egy állást akkor mutatunk, ha benne van valamelyik zöld szavad, a címében vagy a cég nevében pedig egyik "
       + "piros szavad sincs. A helynek, a nyelvnek és a munkavégzés módjának is egyeznie kell azzal, amit "
       + "kiválasztottál. Mindezt a Keresésem oldalon állíthatod át."],
      ["Jelentkezés az állásokra",
       "Az állás saját oldalán jelentkezel, mi csak gyorsabbá tesszük. Kattints az állásnál a „Jelentkezés: …” "
       + "gombra. Megnyílik az oldal, ahol meghirdették, és ott jelentkezel. Utána kattints a „Jelentkeztem” "
       + "gombra."],
      ["Önéletrajz és motivációs levél készítése",
       "Ez a tagsággal jár. A Beállításokban kapcsold össze a saját AI-fiókodat: jelentkezz be a Claude-ba vagy "
       + "a ChatGPT-be, vagy adj meg egy API-kulcsot. A Dokumentumaim oldalon töltsd fel az önéletrajzodat. A "
       + "motivációs levelekhez egy korábbi leveledet is. Utána bármelyik állásnál kattints az „Önéletrajz "
       + "készítése” vagy a „Motivációs levél készítése” gombra. A dokumentumot az AI-fiókod írja és PDF-ben "
       + "töltheted le. Ha valami hiányzik, a gomb megmondja, mi az."],
      ["Új állások a telefonodon",
       "Az állásfigyelők a fizetős csomagokkal járnak. Az Állásfigyelők oldalon hozz létre egyet a szavaidra, "
       + "cégekre vagy helyekre. Utána kapcsold be az értesítéseket ezen a telefonon vagy kapcsold össze a "
       + "Telegramot. Egyik sem kötelező: az Állások oldalad enélkül is megtelik. Telefonon előbb kattints az "
       + "„Alkalmazás telepítése” gombra, mert iPhone-on csak az alkalmazásban kapsz értesítést."],
      ["Új állások e-mailben",
       "Minden csomaggal jár. Reggelente küldünk egy rövid e-mailt az Állások oldalad új állásaival. Ha nincs új, "
       + "aznap nem küldünk. A leiratkozáshoz kattints az e-mail alján a „Stop these emails” linkre vagy kapcsold "
       + "ki a Beállításokban. Ott bármikor újra bekapcsolhatod."],
      ["A csomagok",
       "Az Ingyenes csomaggal látod a szavaidhoz illő állásokat. Az Alap ehhez állásfigyelőket és illeszkedési "
       + "pontszámot ad minden állásnál. A Tagsággal minden álláshoz önéletrajzot és motivációs levelet is "
       + "készíthetsz. A tagok minden új állást azonnal látnak, az Ingyenes és az Alap csomaggal később érkeznek. "
       + "Az árakat a „Legyél tag” gombra kattintva látod."],
      ["A tagság lemondása",
       "A Beállításokban kattints a „Tagság kezelése” gombra. Megnyílik a Stripe, amelyen keresztül fizetsz, és ott "
       + "lemondhatod. A tagságod a kifizetett időszak végéig megmarad és többé nem vonunk le érte pénzt."],
      ["Saját AI-fiók",
       "Csak az önéletrajzhoz és a motivációs levélhez kell. Ezeket a saját Claude- vagy ChatGPT-fiókod írja: "
       + "kapcsold össze a Beállításokban bejelentkezéssel vagy egy API-kulccsal. Mindegyik egy kicsit használ a "
       + "fiókodból, mintha magad kérted volna tőle. Minden más nélküle is működik."],
      ["Állás mentése későbbre",
       "Kattints az állás tetején a könyvjelzőre. A menüben a Mentett oldalon találod. Ha újra rákattintasz, "
       + "kikerül onnan."],
      ["Egy állás eltüntetése",
       "Kattints a „Kihagyás” gombra. Az állás eltűnik az Állások oldalról és frissítés után sem jön vissza. Ha "
       + "véletlenül kattintottál rá, a helyén maradó sorban kattints a „Visszavonás” gombra."],
      ["Az állások, amelyekre jelentkeztél",
       "Kattints egy állásnál a „Jelentkeztem” gombra. Az állás átkerül a Jelentkezések közé és ott is marad, "
       + "akkor is, ha már nem felel meg a keresésednek."],
      ["Eltűnt állások",
       "Egy állás akkor tűnik el az Állások oldalról, ha a hirdető oldal leveszi, ha már régi vagy ha már nem illik "
       + "a keresésedhez. Amit kihagytál, az végleg eltűnik. Amire jelentkeztél, az átkerül a Jelentkezések közé."],
      ["Honnan jönnek az állások",
       "A LinkedInről, állásoldalakról és a cégek saját karrieroldalairól, amelyeket egész nap újra és újra "
       + "átnézünk. Minden állás arra az oldalra visz, ahonnan jött, és ott jelentkezel."],
      ["A térkép használata",
       "A térképen minden beérkező állást ott látsz, ahol van. Kattints egy kontinensre és megjelennek az állásai, "
       + "utána egy országra. A tengerre kattintva visszajutsz. A Szűrőkkel csak a kulcsszavaidat tartalmazó vagy a "
       + "távmunkás állásokat látod."],
      ["Az illeszkedési pontszám",
       "Egy 10-es skálán mért szám minden állásnál: mennyire illik a feltöltött önéletrajzodhoz. Az Alap csomaggal "
       + "és a Tagsággal jár, ha már feltöltötted az önéletrajzodat a Dokumentumaim oldalon. Az Állások oldal "
       + "Szűrőivel elrejtheted az adott pontszám alatti állásokat."],
      ["A nyelv átállítása",
       "A Beállításokban válaszd ki a listából. A kezdőoldal tetején ugyanez a lista van."],
      ["Elfelejtett jelszó",
       "Jelentkezz ki, majd a bejelentkezésnél kattints az „Elfelejtett jelszó” linkre. Küldünk egy e-mailt egy "
       + "linkkel és azzal új jelszót állíthatsz be."],
      ["Fiókod törlése",
       "A Beállításokban kattints a „Fiókom törlése” gombra és írd be a jelszavadat. A dokumentumaidat, a szavaidat "
       + "és a kulcsaidat töröljük. A tagságod azonnal megszűnik és többé nem vonunk le érte pénzt. Ezt nem lehet "
       + "visszavonni."],
    ],
    quick: "Gyors válaszok",
    all: (n: number) => `Összes kérdés (${n})`,
    fewer: "Kevesebb kérdés",
    smallPrint: "Jogi tudnivalók",
    team: "Beszélj velünk",
    teamLede: "Tagoknak szóló csevegés a Mahoraga készítőivel.",
    openChat: "A tagok csevegésének megnyitása",
    discord: "Gyere a Discordunkra",
    writeAnother: "Újabb üzenet",
    write: "Írj nekünk",
    writeLede: "Minden üzenetet elolvasunk és e-mailben válaszolunk.",
    subject: "Tárgy",
    subjectHint: "Pár szóban, miről van szó.",
    message: "Üzenet",
    messageHint: "Mit próbáltál csinálni és mi történt. Jelszót vagy kulcsot ne írj bele.",
    send: "Küldés",
    ownApp: (email: string) => `Inkább a saját leveleződből írnál? Ide küldd: ${email}.`,
    emailUs: "E-mail küldése",
  },

  ai: {
    who: { claude_login: "Claude Pro vagy Max előfizetéssel", codex_login: "ChatGPT-előfizetéssel" },
    keys: {
      claude_api: ["Claude API-kulcs", "A console.anthropic.com oldalról, feltöltött egyenleggel."],
      openai_api: ["OpenAI API-kulcs", "A platform.openai.com oldalról."],
    },
    windows: { five_hour: "5 órás keret", seven_day: "Heti keret" },
    used: (tokens: string, account: string) => `${tokens} tokent használtál ebből: ${account}.`,
    limitsLater: "Az előfizetésed keretei a következő önéletrajz vagy motivációs levél után jelennek meg itt.",
    percentUsed: (percent: number) => `${percent}%-a felhasználva`,
    startsAgain: (when: string) => `, újraindul: ${when}`,
    opening: "A bejelentkezés megnyitása…",
    openingPage: "A bejelentkezési oldal megnyitása…",
    lead: (make: ReactNode) => <>Az önéletrajzaidat és motivációs leveleidet a saját AI-fiókod írja. Kapcsold össze
      egyszer, utána bármelyik állásnál ott lesz ez a gomb: {make}.</>,
    linkedList: "Összekapcsolt AI-fiókok",
    apiKey: "API-kulcs",
    signedIn: "Bejelentkezve",
    linkedOn: (date: string) => ` · összekapcsolva: ${date}`,
    writesWith: (model: ReactNode) => <>Ezzel ír: {model}</>,
    writesBoth: (cv: ReactNode, cover: ReactNode) => <>Önéletrajzot ezzel ír: {cv} · motivációs levelet ezzel:
      {" "}{cover}</>,
    use: (account: string) => `${account} használata`,
    turningOn: "Bekapcsolás…",
    turningOff: "Kikapcsolás…",
    inUse: "Használatban",
    off: "Ki",
    oneAtATime: "Egyszerre egyet használunk. Ha az egyiket bekapcsolod, a másik kikapcsol.",
    linkAnother: "Másik összekapcsolása",
    linkYours: "Kapcsold össze a sajátodat",
    signInWith: (name: string) => `Bejelentkezés ezzel: ${name}`,
    signIn: "Bejelentkezés",
    privacy: "A szolgáltató saját oldalán jelentkezel be, így a jelszavadat sosem látjuk. Amit tőle kapunk, "
      + "titkosítva tároljuk és többé senkinek sem mutatjuk meg. Itt bármikor eltávolíthatod.",
    useKey: "Inkább API-kulcsot használok",
    forDevelopers: "Fejlesztőknek, akik használat szerint fizetnek az Anthropicnak vagy az OpenAI-nak.",
    removeTitle: (account: string) => `Eltávolítás: ${account}`,
    removeBody: "Az önéletrajzaidat és motivációs leveleidet többé nem ez írja. Később újra összekapcsolhatod.",
    removeIt: "Eltávolítás",
    which: "Melyik kulcs",
    checkingIt: "Ellenőrzés…",
    addKey: "Kulcs hozzáadása",
    anyway: "Mégis hozzáadom, biztosan jó",
    couldNotStart: "a bejelentkezést nem sikerült elindítani",
    stopped: "a bejelentkezés megszakadt",
    openingName: (name: string) => `Megnyitás: ${name}…`,
    isLinked: (name: string) => `Összekapcsolva: ${name}`,
    didNotWork: "Ez nem sikerült",
    signInTo: (name: string) => `Bejelentkezés: ${name}`,
    gettingReady: "Előkészítjük a bejelentkezési oldalt. Pár másodperc.",
    nowInUse: "Kész, már használjuk. Minden állásnál ott vannak a készítés gombjai.",
    approveOn: (page: string) => `Hagyd jóvá a megnyílt oldalon (${page}).`,
    signInOn: (page: string) => `Jelentkezz be a megnyílt oldalon (${page}).`,
    notThere: " Nem nyílt meg? ",
    openHere: "Megnyitás innen",
    showsCode: (page: string) => `Utána mutat egy kódot (${page}). Másold ki az egészet.`,
    pasteCode: "Illeszd be ide a kódot",
    typeCode: "Amikor kéri, írd be ezt a kódot:",
    theCode: "A beírandó kód",
    copied: "Kimásolva",
    copy: "Másolás",
    waitingFor: (page: string) => `Ha megvagy, magától befejeződik. Várunk erre: ${page}…`,
    newLink: "Új link kérése",
    checking: "Ellenőrzés…",
    linkIt: "Összekapcsolás",
  },

  settings: {
    loading: "Beállításaid betöltése…",
    title: "Beállítások",
    lede: "Az AI, ami az önéletrajzaidat és motivációs leveleidet írja, a csomagod, a napi e-mail, az oldal nyelve "
      + "és a fiókod.",
    ai: "AI-fiókjaid",
    account: "Fiókod",
    signOut: "Kijelentkezés",
    changed: "Kész. Jelentkezz be újra az új jelszavaddal.",
    changePassword: "Jelszó megváltoztatása",
    current: "Jelenlegi jelszó",
    everywhere: "Ezzel mindenhol kijelentkezel, itt is.",
    changing: "Módosítás…",
    change: "Jelszó megváltoztatása",
    deleteMine: "Fiókom törlése",
    deleteTitle: "Fiókod törlése",
    deleteBody: "Töröljük a dokumentumaidat, a szavaidat és a kulcsaidat. A titkosítási kulcsodat megsemmisítjük. A "
      + "tagságod azonnal megszűnik és több díjat nem vonunk le. Ezt nem lehet visszacsinálni.",
    typePassword: "A megerősítéshez írd be a jelszavadat",
    forGood: "Végleges törlés",
    keep: "Megtartom",
    dailyEmail: "Napi e-mail",
    dailyEmailOn: "Új állások e-mailben minden reggel",
    dailyEmailWhy: "Naponta egy rövid e-mail az Állások oldalad új állásaival. Ha nincs új, nem küldünk semmit.",
  },

  unsubscribe: {
    title: "Leiratkozás a napi e-mailről",
    lede: "Nem küldünk többé e-mailt az új állásokról. A fiókodat érintő e-maileket továbbra is megkapod, például "
      + "az új jelszó linkjét.",
    stop: "Leiratkozás",
    stopping: "Leiratkozás…",
    doneTitle: "Leiratkoztál",
    done: "Nem küldünk több napi e-mailt. Az Állások oldalad továbbra is megtelik.",
    again: "Meggondoltad magad? A Beállításokban újra bekapcsolhatod.",
    settings: "Beállítások",
  },

  alerts: {
    channels: {
      bell: ["Itt az oldalon", "A csengő alatt az oldal tetején", "az oldalra"],
      push: ["A telefonodra vagy a böngésződbe", "Értesítés, amint egy állás megfelel", "a telefonodra"],
      telegram: ["Telegram", "A saját Telegram-botodon", "Telegramra"],
    },
    failed: "Az állásfigyelőid nem töltődtek be. Frissítsd az oldalt.",
    loading: "Állásfigyelőid betöltése…",
    title: "Állásfigyelők",
    lede: "Az állásfigyelő azonnal szól, ha megjelenik egy neked való állás.",
    tips: [
      "Az Állások oldalad így is megtelik. Az állásfigyelő csak hamarabb szól.",
      "Az új állásfigyelő a Keresésem kulcsszavaival és országaival indul. Ha benne átírod őket, a Keresésem nem "
        + "változik.",
      "A kapcsolójával kikapcsolhatod az állásfigyelőt anélkül, hogy törölnéd.",
    ],
    newAlert: "Új állásfigyelő",
    full: (n: number) => `Már ${n} állásfigyelőd van, ennél több nem lehet. Új létrehozásához törölj egyet.`,
    checked: (age: string) => `Utoljára nézte meg az új állásokat: ${age}`,
    isOn: (name: string) => `${name} bekapcsolva`,
    on: "Be",
    off: "Ki",
    found: (n: number, days: number) => `${n} találat az elmúlt ${days} napban`,
    nothingYet: "Még nincs találat",
    sendsTo: (list: string) => `Küldés: ${list}`,
    sendsNowhere: "Sehová sem küld",
    telegramBroken: "A Telegram már nem fogadja az üzeneteket.",
    telegramNotConnected: "A Telegram még nincs összekapcsolva.",
    fixTelegram: "Telegram javítása",
    connectTelegram: "Telegram összekapcsolása",
    noPhone: (off: boolean) => `Még egy telefon sem kapja ezeket.${off ? ""
      : " Nyisd meg ezt az állásfigyelőt a telefonodon és mentsd el."}`,
    turnOn: "Bekapcsolás ezen a telefonon",
    seeFound: "Találatok megtekintése",
    change: "Módosítás",
    followsMine: "A Keresésem kulcsszavai",
    wouldHave: (name: string, n: number, days: number) => (n
      ? `„${name}” ${n} állást talált volna az elmúlt ${days} napban.`
      : `„${name}” semmit sem talált volna az elmúlt ${days} napban. Kevesebb szűrővel többet talál.`),
    changeTitle: (name: string) => `„${name}” módosítása`,
    deleteAlert: "Állásfigyelő törlése",
    make: "Állásfigyelő létrehozása",
    name: "Név",
    nameHint: "Így tudod, melyik állásfigyelő küldte az állást.",
    namePlaceholder: "Könyvelő, Budapest",
    words: "Kulcsszavak",
    wordsMine: "A Keresésem kulcsszavai. Ha itt átírod őket, csak ez az állásfigyelő változik.",
    own: "Csak ehhez az állásfigyelőhöz. A Keresésem nem változik.",
    useMine: "Vissza a Keresésem kulcsszavaihoz",
    placesMine: "A Keresésem országai. Ha itt átírod őket, csak ez az állásfigyelő változik.",
    usePlaces: "Vissza a Keresésem országaihoz",
    copyJobs: "Szűrők átvétele az Állások oldalról",
    sendTo: "Új állások küldése ide",
    allAlerts: "← Minden állásfigyelő",
    loadingFound: "A találatok betöltése…",
    foundNewest: (n: number, days: number) => `${n} találat az elmúlt ${days} napban, elöl a legújabbak.`,
    nothingYetHere: "Még semmi. Amint egy állás megfelel, itt lesz.",
    foundFailed: "A találatok nem töltődtek be. Frissítsd az oldalt és próbáld újra.",
    phone: {
      on: "Ezen a telefonon bekapcsolva.",
      off: "Mentéskor ez a telefon engedélyt kér az értesítésekhez.",
      blocked: "Itt le vannak tiltva az értesítések. Engedélyezd őket ehhez az oldalhoz a böngésző beállításaiban.",
      "home-screen": "iPhone-on előbb tedd ki ezt az oldalt a Kezdőképernyőre és onnan nyisd meg.",
      unsupported: "Ez a böngésző nem tud értesítést mutatni. Nyisd meg az oldalt a telefonodon.",
    },
    sendTest: "Teszt küldése",
    sentSoon: "Elküldtük. Pár másodpercen belül meg kell jelennie.",
    tgBroken: (bot: string) => `A Telegram már nem fogadja az üzeneteket innen: @${bot}. Nyisd meg, nyomd meg a `
      + "Start gombot és küldj egy tesztet.",
    tgConnected: (bot: string) => `Összekapcsolva: @${bot}. Minden Telegramra küldő állásfigyelő ezt használja.`,
    openBot: (bot: string) => `@${bot} megnyitása`,
    disconnect: "Leválasztás",
    checkTelegram: "Elküldtük. Nézd meg a Telegramot.",
    step1: (code: ReactNode) => <><strong>Hozd létre a botodat.</strong> A Telegramban nyisd meg a @BotFathert és
      küldd el neki ezt: {code}. Adj a botnak bármilyen nevet. Válaszul küld egy tokent.</>,
    openBotFather: "@BotFather megnyitása",
    step2: "Illeszd be ide a tokent.",
    savedBot: (bot: string) => `Elmentve: @${bot}.`,
    useAnother: "Másik bot használata",
    botToken: "Bot token",
    checking: "Ellenőrzés…",
    saveToken: "Token mentése",
    step3: "Nyomd meg a Start gombot a botodban.",
    waitingStart: "Várjuk, hogy megnyomd a Start gombot…",
    afterStep2: "A 2. lépés után itt egy gomb nyitja meg. Ebből találjuk meg a csevegésedet.",
    forMembers: "Az állásfigyelők a tagsággal járnak.",
    offerLabel: "Állásfigyelők",
    offerTitle: "Tudd meg elsőként az új állásokat",
    offerBody: "A keresésed már most a csengőhöz küldi az új állásokat. Kapd meg őket a telefonodon vagy a "
      + "Telegramon is.",
    setUp: "Állásfigyelők beállítása",
    notNow: "Most nem",
    install: "Az alkalmazás telepítése",
  },

  search: {
    title: "Keresésem",
    lede: "Itt döntöd el, milyen állásokat látsz. Minden változás magától mentődik.",
    moreWords: (n: number) => `adj meg még ${n} keresett kulcsszót`,
    pickCountry: "válassz országot",
    pickLanguage: "válassz nyelvet",
    typeName: "írd be a neved",
    wait: "várj egy pillanatot",
    reading: "Beolvassuk, amit találtunk…",
    wanted: "Keresett kulcsszavak",
    wantedHint: (n: number) => "Minden állás címében és leírásában ezeket keressük. Egy állás akkor jelenik meg, ha "
      + `legalább egy benne van. Adj meg legalább ${n} kulcsszót.`,
    wantedTips: [
      "A szó melletti szám megmutatja, hány állásodban szerepel.",
      "Egy-két szó működik a legjobban, például „ápoló” vagy „adatelemző”. A hosszabb kifejezések kevesebb állást "
        + "találnak.",
      "Munkaköröket és készségeket írj, például „könyvelő” vagy „Excel”.",
      "Kevés az állás? Adj hozzá több kulcsszót. Sok a nem illő? Vedd le a túl általánosakat.",
    ],
    wantedPlaceholder: "Munkakör vagy készség",
    suggestedForYou: "Javaslatok: kattints egyre a hozzáadáshoz",
    countries: "Országok",
    countriesHint: (n: number) => `Ezekben az országokban keresünk állást. Legfeljebb ${n} országot választhatsz.`,
    countriesTips: [
      "Azok az állások is megjelennek, amelyek nem írnak országot. Ezek gyakran távmunkák.",
      "Az új állásfigyelő ezekkel az országokkal indul. Az állásfigyelőben átírhatod őket.",
    ],
    typeCountry: "Írj be egy országot",
    languages: "Nyelvek",
    languagesHint: "Az ezeken a nyelveken írt állásokat látod. A más nyelvű állásokat elrejtjük.",
    languagesTips: [
      "Minden nyelvet válassz ki, amin dolgozni tudnál, ne csak az anyanyelvedet.",
      "Egy álláshoz készült önéletrajz az állás nyelvén készül.",
    ],
    typeLanguage: "Írj be egy nyelvet",
    how: "Hogyan dolgoznál",
    howHint: "Kapcsold ki, ami nem kell, és az ilyen állásokat elrejtjük. Legalább egy bekapcsolva marad.",
    allOn: "Bizonytalan vagy? Hagyd mindet bekapcsolva, így a legtöbb állást látod.",
    missing: (finishing: boolean, list: string) => `${finishing ? "A továbblépéshez" : "Még nincs mentve"}: ${list}.`,
    leaveTitle: "Kilépés mentés nélkül",
    leaveBody: (list: string) => `A keresésed még nincs mentve: ${list}. Ha most kilépsz, az oldalon minden `
      + "módosítás visszaáll az utoljára mentett állapotra, a nem kívánt kulcsszavak is.",
    stay: "Nem, maradok",
    leave: "Igen, kilépek",
    opening: "Állásaid megnyitása…",
    showMe: "Mutasd az állásaimat",
    unwanted: "Nem kívánt kulcsszavak",
    unwantedHint: "Ha egy állás címében vagy a cég nevében ezek közül bármelyik szerepel, elrejtjük.",
    unwantedTips: [
      "Olyan állásokhoz használd, amik sosem kellenek, például „senior” vagy „gyakornok”.",
      "Egy-két szó működik a legjobban. Mindegyik elrejti az összes állást, aminek a címében szerepel, ezért válassz "
        + "körültekintően.",
    ],
    hidePlaceholder: "Elrejtendő szó",
    hiding: (said: string) => `Elrejtjük az állásokat, amelyek címében vagy cégnevében szerepel: ${said}.`,
    notHiding: "Egy állást sem rejt el.",
    andMore: (list: string, n: number) => `${list} és még ${n}`,
    workplaces: {
      remote: ["Távmunka", "Otthonról minden nap"],
      hybrid: ["Hibrid", "Pár nap otthonról, pár nap bent"],
      onsite: ["Helyszíni", "Minden nap a munkahelyen"],
    },
    kind: "Állás típusa",
    kindHint: "Kapcsold ki, ami nem kell, és az ilyen állásokat elrejtjük. Legalább egy bekapcsolva marad.",
    kinds: {
      full_time: ["Teljes munkaidő", "Teljes óraszám, határozatlan időre"],
      part_time: ["Részmunkaidő", "Kevesebb óra, határozatlan időre"],
      contract: ["Határozott idejű", "Ideiglenes vagy vállalkozói munka is, bármennyi órában"],
    },
  },

  finder: {
    filters: "Szűrők",
    filtersOn: (n: number) => `Szűrők: ${n} bekapcsolva`,
    on: "Bekapcsolt szűrők",
    takeOff: (label: string) => `Eltávolítás: ${label}`,
    clearAll: "Összes törlése",
    remoteOnly: "Csak távmunka",
    where: "Hol",
    whereHint: "Többet is választhatsz. Kattints egy országra és megjelennek a városai.",
    levels: {
      continent: { label: "Kontinens", find: "Kontinens keresése", none: "Nincs ilyen nevű kontinens.",
                   fewer: "Kevesebb kontinens", all: (n: number) => `Összes kontinens (${n})` },
      country: { label: "Ország", find: "Ország keresése", none: "Nincs ilyen nevű ország.",
                 fewer: "Kevesebb ország", all: (n: number) => `Összes ország (${n})` },
      city: { label: "Város", find: "Város keresése", none: "Nincs ilyen nevű város.", fewer: "Kevesebb város",
              all: (n: number) => `Összes város (${n})` },
    },
    remoteJobsOnly: "Csak távmunkás állások",
    sites: "Állásoldalak",
    sitesHint: "Csak a kiválasztott oldalak állásait látod.",
    more: "További szűrők",
    moreOn: (n: number) => `${n} bekapcsolva`,
    score: "Illeszkedési pontszám",
    scoreHint: "Mennyire illik egy állás az önéletrajzodhoz.",
    anyScore: "Bármilyen pontszám",
    scoreAtLeast: (n: number) => `Legalább ${n} pont`,
    any: "Bármely",
    chipScore: (fit: number) => `Illeszkedés ${fit}+`,
    yourWords: "A szavaid",
    wordsHint: "Csak a kiválasztott szavakat tartalmazó állásokat látod.",
    companies: "Cégek",
    companiesHint: "Csak ezeknek a cégeknek az állásait látod.",
    typeCompany: "Írj be egy céget",
    showing: (total: number, cut: boolean) => `${total}${cut ? "+" : ""} állás megjelenítése`,
    continents: { EU: "Európa", AS: "Ázsia", AF: "Afrika", NA: "Észak-Amerika", SA: "Dél-Amerika", OC: "Óceánia",
                  AN: "Antarktisz" },
  },

  plans: NAMES,

  landing: {
    sections: "Részek",
    dock: {
      top: ["Mahoraga", "Fel"], map: ["Térkép", "Térkép"], what: ["Miről szól", "Mi ez"],
      how: ["Így működik", "Hogyan"], live: ["Működés közben", "Demó"], price: ["Árak", "Árak"],
      start: ["Kezdés", "Kezdés"],
    },
    signIn: "Belépés",
    startFree: "Kezdd el ingyen",
    signUp: "Regisztráció",
    hero: ["Vegyenek észre", "elsőként"],
    tagline: "Az álláskeresés, ami magától megy.",
    heroSub: <>Minden állásra egyre többen jelentkeznek és a válogatás már az első héten elkezdődik. A Mahoragával{" "}
      <strong>korábban</strong> ott leszel, <strong>egy állásra szabott önéletrajzzal.</strong></>,
    howItWorks: "Így működik",
    sources: ["Egyenesen a forrásból", "Amint megjelenik egy állás"],
    sourcesLede: (names: string[]) => <>A cégek először {names.length
      ? `olyan karrieroldalakon hirdetnek, mint ${new Intl.ListFormat("hu").format(names)}`
      : "a saját karrieroldalukon hirdetnek"}. Mi egyenesen onnan hozzuk az állásokat,{" "}
      <strong>még mielőtt a LinkedIn kitenné őket,</strong> így elsőként jelentkezhetsz.</>,
    what: ["Minden állásoldal", "Egy listában"],
    whatLede: "Mindet átnézzük helyetted és csak a hozzád illő állásokat tartjuk meg. Nem kell többé egyenként "
      + "végigjárnod az oldalakat.",
    how: ["Jelentkezz", "A többit mi intézzük"],
    howLede: "Órákig tartó keresés, átírás és nyilvántartás, amit megcsinálunk helyetted.",
    perks: [
      ["Új állások nem napok, hanem percek alatt", <>Az állások abban a percben itt vannak, ahogy felkerülnek az
        oldalakra. Jelentkezz a többiek előtt.</>],
      ["Azonnali értesítés a telefonodon", <>Nem kell többé frissítgetned az állásoldalakat. Azonnal fogsz tudni
        minden új hirdetésről, kövess akár céget, várost vagy munkakört, vagy ezek kombinációit.</>],
      ["Illeszkedési pontszám minden álláson", <>Minden állás kap egy pontszámot 10-ből aszerint, mennyire illik
        hozzád. Szűrj pontszámra, városra, távmunkára vagy állásoldalra egy kattintással.</>],
      ["Mentsd el későbbre", <>Még nem jelentkeznél? Kattints a könyvjelzőre és az állás minden részletével
        megvár, amíg jelentkezel vagy amíg le nem jár.</>],
      ["Minden álláshoz külön önéletrajz másodpercek alatt", <>Az alkalmazás egy kattintással elkészíti az
        önéletrajzot és a motivációs levelet az adott álláshoz a saját önéletrajzodból, és a Rólad részben mentett
        adataidból. Semmi kitalált adat, semmit sem kell átírnod.</>],
      ["Minden jelentkezésed egy helyen", <>Jelentkezés, interjú, ajánlat, felvétel: mindegyik egy kattintás.
        Nem kell többé Excel-táblázatot vagy Google Táblázatokat vezetned.</>],
    ] as [string, ReactNode][],
    passed: (rate: number) => <strong>Az önéletrajzok {rate}%-a minden hivatalos ATS-ellenőrzésen átment.</strong>,
    madeToPass: <><strong>A hivatalos ATS-ellenőrzésekre készül</strong> és mindegyiket ellenőrizzük, mielőtt
      megkapod.</>,
    ownAi: "Az önéletrajzokat és a motivációs leveleket a saját ChatGPT- vagy Claude-fiókod írja.",
    live: ["Nézd meg", "működés közben"],
    liveLede: <>Ez az Állások oldalad. Kattints az <strong>Önéletrajz készítése</strong> gombra és nézd meg,
      hogyan készül el egy önéletrajz erre az állásra.</>,
    onPhone: "Új állások a telefonodon",
    onPhoneLede: "Szólunk, amint megjelenik egy neked való állás, és a link egyenesen az önéletrajzodhoz visz.",
    versus: ["Kérdezd a ChatGPT-t", "Bújd az állásoldalakat", "Vagy légy az első"],
    versusLede: <>Jelentkezz elsőként, egy állásra szabott önéletrajzzal.{" "}
      <strong>Így jutsz el az interjúig.</strong></>,
    rivals: ["ChatGPT vagy Claude", "Állásoldalak"],
    tasks: [
      ["Új állások", "Amint megjelennek", "Amikor rákérdezel", "Amikor megnézed az oldalt"],
      ["Hol keres", "LinkedIn, állásportálok és cégek karrieroldalai", "Amit egy webes keresés kidob",
       "Egyszerre csak egy oldalon"],
      ["Értesítés", "A telefonodon, amint megjelenik egy állás", "Minden nap újra rákérdezel",
       "Minden oldalon külön kell beállítani"],
      ["Mi illik hozzád", "Illeszkedési pontszám minden álláson", "Bemásolod az önéletrajzod és minden állást",
       "Minden hirdetést végigolvasol"],
      ["Önéletrajz minden álláshoz", "Egy kattintás és a hivatalos ATS-ellenőrzésekre készül",
       "Másolgatsz, kérdezgetsz, formázol", "Ugyanaz az önéletrajz megy mindenhova"],
    ],
    price: ["Keress okosabban", "Előzd meg a tömeget", "Csatlakozz most"],
    priceLede: <>Állást keresni itt is ingyen lehet. <strong>A lépéselőnyért fizetsz.</strong></>,
    start: ["Kezdd el", "pár perc alatt"],
    startLede: "Két lépés. Az elsőt egyszer kell megcsinálnod.",
    paths: [
      ["Pár perc, egyszer", "Beállítod", ["Töltsd fel az önéletrajzodat", "Nézd át a javasolt kulcsszavakat",
                                         "Válaszd ki az országokat és a nyelveket"]],
      ["Utána minden nap", "Magától megy", ["Hozzád illő új állások minden nap",
                                            "Bármelyikhez önéletrajz egy kattintással",
                                            "Értesítések a telefonodon"]],
    ],
    cta: "Nincs bonyolult beállítás és semmit sem kell telepítened. Az állásaid ott vannak a telefonodon vagy a "
      + "laptopodon, bárhol is vagy.",
    noCard: "Nem kell bankkártya.",
    footTag: "Az álláskeresés, ami magától megy",
    contact: "Kapcsolat",
    art: {
      you: "1. nap",
      week: (n: number) => `${n}. hét`,
      filters: ["Illeszkedés 7+", "Magyarország"],
      scored: [["Csoportvezető", 9], ["Műszakvezető", 8], ["Éjszakai komissiózó", 5]],
      job: "Raktári csoportvezető",
      company: "Acme Logistics Kft.",
      steps: ["Jelentkezve", "Interjú", "Ajánlat"],
      now: "most",
      alertFrom: "Csoportvezetői állások · Acme Logistics Kft. · Győr",
      kept: ["Ápolási asszisztens", "Napfény Gondozóház · Debrecen"],
      keptIn: "Elmentve későbbre",
      headings: ["Profil", "Szakmai tapasztalat", "Készségek"],
      passes: "Megfelel a hivatalos ATS-ellenőrzéseknek",
    },
    ask: ["Kérdezz", "bátran"],
    askLede: "Minden üzenetet elolvasunk és e-mailben válaszolunk.",
    received: "Megkaptuk az üzenetedet",
    replyTo: (email: string) => `Erre a címre válaszolunk: ${email}`,
    reference: "Hivatkozási szám",
    askMore: "Újabb kérdés",
    yourEmail: "E-mail-címed",
    yourQuestion: "Kérdésed",
    sending: "Küldés…",
    send: "Küldés",
    emailOnly: "Az e-mail-címedet csak a válaszhoz használjuk.",
    discord: "Gyere a Discordunkra",
    discordLede: "Mondd el a véleményedet, kérd, amit legközelebb szeretnél, és beszélgess a Mahoraga készítőivel.",
    flow: {
      sources: ["LinkedIn", "Állásportálok", "Cégek karrieroldalai"],
      every: "Minden állásoldal",
      everyLede: "LinkedIn, állásportálok és cégek karrieroldalai: minden új állás abban a percben, ahogy megjelenik.",
      leftOut: ["Ugyanaz az állás kétszer", "Ország, ahol nem dolgozhatsz", "A piros szavaid"],
      fits: "Csak ami hozzád illik",
      fitsLede: "A szavaid, az országaid és a nyelveid. Ugyanazt az állást sosem látod kétszer.",
      list: [["Ápoló", "ápoló"], ["Idősotthoni ápoló", "ápoló · gondozás"], ["Gondozási koordinátor", "gondozás"]],
      yourWords: (why: string) => `A szavaid: ${why}`,
      yours: "Egy lista csak neked",
      yoursLede: "Elöl a legjobb találatok és mindegyiknél látod, melyik kulcsszavad találta meg.",
    },
    map: {
      title: "Minden új állás, amint megjelenik",
      titles: ["Ápoló", "Villanyszerelő", "Szoftvermérnök", "Könyvelő", "Értékesítési vezető", "Raktári munkatárs",
               "Tanár", "Szakács", "Kamionsofőr", "Gondozó", "Adatelemző", "Autószerelő"],
    },
  },

  demo: {
    title: "Raktári csoportvezető",
    company: "Acme Logistics Kft.",
    country: "Magyarország",
    where: "Budapest · 2 órája jelent meg",
    match: "Illeszkedés 9/10",
    pay: "Bruttó 650–750 ezer Ft/hó",
    words: ["raktár", "csoportvezető"],
    cv: [
      ["h", "Kovács Péter"],
      ["m", "Csoportvezető · Budapest"],
      ["s", "Szakmai tapasztalat"],
      ["b", "Csoportvezető, Northwind Kft. · 2021 – jelenleg"],
      ["l", "14 fős komissiózó és rakodó műszak vezetése"],
      ["l", "Egy év alatt harmadával kevesebb komissiózási hiba"],
      ["b", "Targoncavezető, Contoso Kft. · 2018 – 2021"],
      ["l", "Napi 20 kamion rakodása"],
      ["s", "Nyelvek"],
      ["l", "Magyar (anyanyelv), angol (B2)"],
    ],
    cover: [
      ["h", "Kovács Péter"],
      ["m", "Az Acme Logistics Kft. csapatának"],
      ["p", "Pontosan olyan műszakot vezetek, amilyenre az Önök raktárának szüksége van. A Northwindnál 14 komissiózót és rakodót irányítok, és egy év alatt harmadával csökkentettük a komissiózási hibákat."],
      ["p", "Hogy minden kamion időben elinduljon az Önök budapesti raktárából, az ugyanez a munka nagyobb léptékben, és pontosan ezt szeretném a következő lépésként végezni."],
      ["p", "Tisztelettel: Kovács Péter"],
    ],
    onReal: "Egy valódi állásnál a Jelentkezés gomb megnyitja a LinkedInen és ott jelentkezel az itt készült "
      + "önéletrajzzal.",
    phone: "Az Állások oldal, telefonon",
    tabs: ["Állásaid", "Mentett", "Állás hozzáadása"],
    matching: "12 állás illik a szavaidhoz",
    search: "Keresés az állásaid között",
    last24: "Elmúlt 24 óra",
    applications: [["Raktári csoportvezető", "Acme Logistics Kft."], ["Logisztikai koordinátor", "Northwind Kft."],
                   ["Műszakvezető", "Contoso Kft."]],
    appliedTo: "3 állásra jelentkeztél",
    thisWeek: "Jelentkezés: ezen a héten",
    wordRows: [
      ["A zöld szavak állásokat találnak", ["raktár", "csoportvezető", "logisztika"]],
      ["A piros szavak elrejtik őket", ["munkaerő-kölcsönző", "éjszakai műszak"]],
      ["Országok", ["Magyarország", "Ausztria"]],
      ["Munkavégzés módja", ["Helyszíni", "Hibrid"]],
    ],
    wantedTitle: "A keresett állások",
    alerts: [
      ["Raktári csoportvezető", "Northwind Kft. · LinkedIn", "📍 Győr · 🏢 Helyszíni", "raktár, csoportvezető"],
      ["Logisztikai koordinátor", "Contoso Kft. · Profession.hu", "📍 Budapest · 🏠 Hibrid", "logisztika"],
      ["Műszakvezető, disztribúció", "Fabrikam Kft. · Personio", "📍 Székesfehérvár · 🏢 Helyszíni", "raktár"],
      ["Szállítmányozási tervező", "Tailspin Kft. · Workable", "📍 Debrecen · 🌍 Távmunka", "logisztika"],
      ["Készletkezelési csoportvezető", "Litware Kft. · Lever", "📍 Bécs · 🏢 Helyszíni", "csoportvezető"],
    ],
    alertsLabel: "Új állások értesítésként egy telefonon",
    minutesAgo: (n: number) => `${n} perce`,
    matches: (words: string) => `Egyezik: ${words}`,
    makeMyCv: "Önéletrajz készítése",
  },

  reviews: {
    title: ["Akiknek", "bevált"],
    stars: (of: number) => `${of} csillag az 5-ből`,
    score: (mean: ReactNode, count: number) => <><strong>{mean}</strong> az 5-ből, {count} értékelés alapján</>,
  },

  offer: {
    cards: {
      free: { name: NAMES.free, highlight: "", button: "Kezdd el ingyen",
              note: "Nem kell bankkártya. Bármikor válthatsz nagyobb csomagra." },
      starter: { name: NAMES.starter, highlight: "Élethosszig rögzített ár", button: "Kezdd az Alappal",
                 note: "Bankkártya kell. Bármikor lemondhatod." },
      member: { name: NAMES.member, highlight: "Élethosszig rögzített ár", button: "Próbáld ki ingyen",
                note: "Bankkártya kell. A kipróbálás alatt ingyen lemondhatod." },
    },
    wait: (wait: string) => ({ text: `Új állások ${wait} késéssel`,
                               more: `Az új állás ${wait} késéssel kerül a listádra, miután megtaláltuk.` }),
    everything: (plan: "free" | "starter") => (plan === "free"
      ? { text: "Minden az Ingyenesből",
          more: "Az Ingyenes csomag minden kipipált eleme ebben a csomagban is benne van." }
      : { text: "Minden az Alapból",
          more: "Az Alap csomag minden kipipált eleme ebben a csomagban is benne van." }),
    lines: {
      now: { text: "Új állások azonnal",
             more: "Az új állás azonnal a listádra kerül, amint megtaláltuk és feldolgoztuk. Így az elsők között "
               + "jelentkezhetsz." },
      every_site: { text: "Minden állásoldal",
                    more: "Az összes általunk figyelt állásoldal állásai egy listában, a keresett szavaidhoz "
                      + "illesztve." },
      company_sites: { text: "Cégek saját állásai",
                       more: "Egyenesen a cégek saját karrieroldalairól is, nem csak az állásportálokról." },
      never_twice: { text: "Egy állás csak egyszer",
                     more: "A több oldalon meghirdetett állást egyszer mutatjuk. Amit kihagysz vagy amire "
                       + "jelentkezel, lekerül a listádról." },
      filters: { text: "Szűrés kedved szerint",
                 more: "Szűrj a megjelenés ideje, az oldal, az ország, a város és a távmunka szerint. Szavakkal el "
                   + "is rejtheted az állásokat, amikben szerepelnek." },
      save: { text: "Mentés későbbre",
              more: "Ments el egy állást és a Mentett oldalon vár, amíg jelentkezel vagy amíg el nem távolítod." },
      track: { text: "Jelentkezések követése",
               more: "Minden állás, amire jelentkeztél, egy helyen. Jelölheted, meddig jutottál: interjú, ajánlat, "
                 + "felvétel." },
      alerts: { text: "Állásfigyelők",
                more: "Szólunk minden új állásról a listádon, így nem kell folyton nézegetned." },
      match_score: { text: "Illeszkedési pontszám",
                     more: "Minden állás kap egy pontszámot 10-ből aszerint, mennyire illik az önéletrajzodhoz, a "
                       + "motivációs leveledhez és a Rólad részhez." },
      match_filter: { text: "Szűrés pontszám szerint",
                      more: "Csak a hozzád legjobban illő állásokat látod, például a legalább 7 pontosakat." },
      cvs: { text: "Önéletrajz állásonként",
             more: "Egy kattintással önéletrajz készül az adott álláshoz a saját AI-fiókoddal." },
      covers: { text: "Egyedi motivációs levél",
                more: "Egy kattintással motivációs levél készül az adott álláshoz a saját AI-fiókoddal." },
      ats_checks: { text: "Hivatalos ATS-ellenőrzés",
                    more: "Mielőtt megkapod, minden önéletrajzot és motivációs levelet úgy olvasunk vissza, ahogy "
                      + "egy pályázatkezelő rendszer (ATS) olvasná. Ezzel a szoftverrel rendezik a cégek a "
                      + "jelentkezéseket." },
      add_job: { text: "Állás hozzáadása linkkel",
                 more: "Illeszd be egy máshol talált állás linkjét. Felkerül a listádra és ugyanúgy készülhet "
                   + "hozzá önéletrajz és motivációs levél, mint bármelyik másikhoz." },
      team_access: { text: "Csevegés a csapattal",
                     more: "Tagoknak szóló csevegés a Mahoraga készítőivel. Kérj segítséget és mondd el, mit "
                       + "csináljunk legközelebb." },
    },
    was: "Korábban: ",
    off: (percent: number) => `${percent}% kedvezmény`,
    per: (interval: string, count: number) => {
      const unit = { day: "nap", week: "hét", month: "hó", year: "év" }[interval] ?? interval;
      return count === 1 ? unit : `${count} ${unit === "hó" ? "hónap" : unit}`;
    },
    forGood: "örökre",
    afterTrial: (days: number) => `${days} napos ingyenes kipróbálás után`,
    firstDays: (days: number) => `Az első ${days} nap ingyenes`,
    daysFree: (days: number) => `${days} nap ingyen`,
    bonus: "Bónusz",
    notIncluded: "Nem tartalmazza: ",
  },
};
