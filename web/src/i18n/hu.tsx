/** Every word the site says, in Hungarian (owner, 2026-12-05): checked against English when the site is built,
 * so a phrase missing here fails the build.
 *
 * How it is written, so the next phrase reads like the last:
 * - Informal throughout (owner, 2026-12-06: "lets make it informal instead"): the reader is "te", verbs in its
 *   form ("Jelentkezz", "Töltsd fel"). A short button is a
 *   noun where Hungarian sites use one ("Mentés", "Jelentkezés"). The made-up cover letter stays formal: it is
 *   written to an employer.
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
      "A feltételeink megváltoztak, mióta megnyitottad az oldalt. Töltsd újra, és olvasd el őket ismét.",
    "Password": "A jelszó",
    "must be at least {} characters": "legalább {} karakter hosszú legyen",
    "must be at most {} characters": "legfeljebb {} karakter hosszú lehet",
    "must not start or end with a space": "ne kezdődjön és ne végződjön szóközzel",
    "is too common": "túl gyakori",
    "must not contain your email address": "ne tartalmazza az e-mail-címedet",
    "email or password is incorrect": "Hibás e-mail-cím vagy jelszó.",
    "confirm your email address first": "Előbb erősítsd meg az e-mail-címedet.",
    "this account is not active": "Ez a fiók nem aktív.",
    "account no longer exists": "Ez a fiók már nem létezik.",
    "this link is invalid or has expired — request another": "Ez a link érvénytelen vagy lejárt. Kérj újat.",
    "too many attempts — wait and try again": "Túl sok próbálkozás. Várj egy kicsit, és próbáld újra.",
    "not signed in": "Nem vagy bejelentkezve.",
    "your session has ended": "A munkameneted véget ért.",
    "your session has expired": "A munkameneted lejárt.",
    "that password is not correct": "Ez a jelszó nem helyes.",
    "the new password must be different from the current one": "Az új jelszó nem egyezhet meg a jelenlegivel.",
    // The membership.
    "Payments aren't set up yet. Try again later.": "A fizetés még nincs beállítva. Próbáld újra később.",
    "That plan is not on offer.": "Ez a csomag nem választható.",
    "Stripe didn't answer. Try again in a minute.": "A Stripe nem válaszolt. Próbáld újra egy perc múlva.",
    "You already have a membership. Manage it in Settings.": "Már van tagságod. A Beállításokban kezelheted.",
    "There's no membership to manage yet.": "Még nincs kezelhető tagságod.",
    // Jobs, alerts and documents.
    "Telegram stopped taking our messages.": "A Telegram már nem fogadja az üzeneteinket.",
    "no description for that job": "Ehhez az álláshoz nincs leírás.",
    "no such job": "Nincs ilyen állás.",
    "that job is no longer here": "Ez az állás már nincs itt.",
    "Job alerts come with Starter and the membership.": "Az állásfigyelők az Alap csomaggal és a tagsággal járnak.",
    "You have {} alerts, the most you can have. Delete one to make another.":
      "Már {} állásfigyelőd van, ennél több nem lehet. Törölj egyet, hogy újat hozhass létre.",
    "Unknown places: {}.": "Ismeretlen helyek: {}.",
    "Unknown job sites: {}.": "Ismeretlen állásoldalak: {}.",
    "Add a word or a company, pick a match score, or follow My search, so the alert knows what to look for.":
      "Adj meg egy szót vagy egy céget, válassz illeszkedési pontszámot, vagy kövesd a Keresésem beállításait, "
      + "hogy az állásfigyelő tudja, mit keressen.",
    "Match scores come with a paid plan.": "Az illeszkedési pontszám fizetős csomaggal jár.",
    "no such alert": "Nincs ilyen állásfigyelő.",
    "Making CVs and cover letters comes with a membership.":
      "Az önéletrajz és a motivációs levél készítése a tagsággal jár.",
    "you have {} documents, the limit is {} — remove one first":
      "Már {} dokumentumod van, a felső határ {}. Előbb törölj egyet.",
    "no such document": "Nincs ilyen dokumentum.",
    "this document is not ready, or was deleted — build it again":
      "Ez a dokumentum még nem készült el, vagy törölték. Készítsd el újra.",
    "this document was deleted — make it again": "Ezt a dokumentumot törölték. Készítsd el újra.",
    "you have had your {} documents for today — the count starts again at midnight":
      "Elfogyott a mai keret ({} dokumentum). Éjfélkor újraindul.",
    "building documents is paused for a moment — try again soon":
      "A dokumentumkészítés egy pillanatra szünetel. Próbáld újra hamarosan.",
    "That is more than the {} MB this takes.": "Ez több, mint az itt megengedett {} MB.",
    // Reading an uploaded file.
    "this file is {} MB; the limit is {} MB": "Ez a fájl {} MB, a felső határ {} MB.",
    "{} is not a format this can read — use {}": "Ezt a formátumot nem tudjuk beolvasni: {}. Használd ezek egyikét: {}.",
    "{} could not be read — it may be corrupt, password-protected, or a scan with no text layer":
      "Nem sikerült beolvasni: {}. Lehet, hogy sérült, jelszóval védett, vagy szöveg nélküli szkennelt kép.",
    "{} contains no readable text — if it is a scan, upload a text version":
      "Nincs benne olvasható szöveg: {}. Ha szkennelt kép, tölts fel szöveges változatot.",
    "this PDF is password-protected — save an unprotected copy and upload that":
      "Ez a PDF jelszóval védett. Ments egy védelem nélküli példányt, és azt töltsd fel.",
    "this file unpacks to more than a document holds — save it again from Word, or as a PDF":
      "Ez a fájl kibontva nagyobb, mint amekkora egy dokumentum lehet. Mentsd el újra Wordből, vagy PDF-ként.",
    ["This file is longer than we read. We kept the first {} characters and everything after that was not stored. "
      + "You can carry on, or shorten the file to the parts that matter most and upload it again."]:
      "Ez a fájl hosszabb, mint amennyit beolvasunk. Az első {} karaktert megtartottuk, az utána következő részt nem "
      + "tároltuk. Folytathatod így, vagy rövidítsd a fájlt a legfontosabb részekre, és töltsd fel újra.",
    "About you takes up to {} words, and this has {}. Make it a little shorter to save it.":
      "A Rólad rész legfeljebb {} szó lehet, ez pedig {}. Rövidítsd egy kicsit, hogy menteni tudd.",
    "you have {} search terms and the limit is {} — remove a few, or ask us to raise it":
      "{} keresőszavad van, a felső határ {}. Törölj néhányat, vagy kérd, hogy emeljük meg.",
    "some pages are not finished yet": "Néhány lépés még nincs kész.",
    // Adding a job.
    "Paste the whole description from the job's page. A CV is made from it, so it needs at least {} characters.":
      "Illeszd be az állás oldaláról a teljes leírást. Ebből készül az önéletrajz, ezért legalább {} karakter "
      + "szükséges.",
    "Adding a job by its link comes with a membership.": "Állás hozzáadása link alapján a tagsággal jár.",
    "That is not a link. Copy the address from the job's page and paste it.":
      "Ez nem link. Másold ki a címet az állás oldaláról, és illeszd be.",
    "That link is not to a public web page.": "Ez a link nem nyilvános weboldalra mutat.",
    // AI accounts, notifications, Discord and Telegram.
    "Signing in is unavailable right now. Please try again in a minute.":
      "A bejelentkezés most nem érhető el. Próbáld újra egy perc múlva.",
    "that account is not linked here": "Ez a fiók nincs itt összekapcsolva.",
    "This phone is not signed up yet. Turn notifications off and on again.":
      "Ez a telefon még nincs feliratkozva. Kapcsold ki, majd be az értesítéseket.",
    "This phone stopped taking notifications. Turn them off and on again.":
      "Ez a telefon már nem fogad értesítéseket. Kapcsold ki, majd be őket.",
    "This phone's notification service said no ({}). Try again in a minute.":
      "A telefon értesítési szolgáltatása elutasította ({}). Próbáld újra egy perc múlva.",
    "Linking Discord isn't set up yet. Try again later.":
      "A Discord összekapcsolása még nincs beállítva. Próbáld újra később.",
    ["That does not look like a bot token. Copy the whole line BotFather sent after “Use this token to access the "
      + "HTTP API”."]: "Ez nem tűnik bot tokennek. Másold ki a teljes sort, amelyet a BotFather a „Use this token "
      + "to access the HTTP API” után küldött.",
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
    "A job title from your CV": "Egy munkakör az önéletrajzodból",
    "One of your skills, and in {} job title here, like “{}”": "Az egyik készséged, és {} itteni munkakörben is "
      + "szerepel, például: „{}”",
    "One of your skills, and in {} job titles here, like “{}”": "Az egyik készséged, és {} itteni munkakörben is "
      + "szerepel, például: „{}”",
    "In your documents, and in {} job titles here": "Szerepel a dokumentumaidban, és {} itteni munkakörben",
    "You have {} year of experience, and these jobs are usually for people with more":
      "{} év tapasztalatod van, ezek az állások pedig általában tapasztaltabbaknak szólnak",
    "You have {} years of experience, and these jobs are usually for people with more":
      "{} év tapasztalatod van, ezek az állások pedig általában tapasztaltabbaknak szólnak",
    "You have {} year of experience, and these jobs are usually for people just starting out":
      "{} év tapasztalatod van, ezek az állások pedig általában pályakezdőknek szólnak",
    "You have {} years of experience, and these jobs are usually for people just starting out":
      "{} év tapasztalatod van, ezek az állások pedig általában pályakezdőknek szólnak",
    "In {} of the {} jobs your words find, like “{}”, and nowhere in your documents":
      "{} állásban szerepel a szavaid által talált {} közül, például: „{}”, a dokumentumaidban viszont sehol",
    // The help chat.
    "Wait for the answer you are getting to finish first.": "Várd meg, amíg az éppen érkező válasz befejeződik.",
    "Wait for the answer to finish first.": "Várd meg, amíg a válasz befejeződik.",
    "That button is not there any more.": "Ez a gomb már nincs itt.",
    "pick a word for the jobs you want first — a red word only hides jobs your green words find":
      "Előbb adj meg egy szót a keresett állásokhoz: a piros szó csak elrejti a zöld szavaid által talált állásokat.",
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
    alerts: ["Állásfigyelők", "Figyelők"], admin: ["Admin", "Admin"], settings: ["Beállítások", "Beállítások"],
    help: ["Súgó és támogatás", "Súgó"],
  },

  menu: {
    places: "Oldalak",
    more: "Több",
    getApp: "Alkalmazás telepítése",
    darkMode: "Sötét mód",
    dark: "Sötét",
    aboutNeedsMore: "A Rólad rész kiegészítésre vár",
    addJob: "Állás hozzáadása",
    what: {
      words: "A szavak, amelyek megtalálják az állásaidat",
      admin: "Az oldal, a források és a fiókok",
      settings: "Nyelv, AI-fiók, csomag és jelszó",
      help: "Gyors válaszok, vagy írj egy munkatársunknak",
      discord: "Beszélgess a tagokkal és a csapattal",
      app: "Új állások a zárolási képernyőn",
    },
  },

  card: {
    movedToApplied: "Áthelyezve a Jelentkezések közé",
    skipped: "Kihagyva",
    label: { cv: "Önéletrajz", cover: "Motivációs levél" },
    download: { cv: "Önéletrajz letöltése", cover: "Motivációs levél letöltése" },
    make: { cv: "Önéletrajz készítése", cover: "Motivációs levél készítése" },
    makeAgain: { cv: "Önéletrajz újrakészítése", cover: "Motivációs levél újrakészítése" },
    making: { cv: "Önéletrajz készül…", cover: "Motivációs levél készül…" },
    notKept: "Nincs elmentve: a tárhelyed megtelt.",
    makeRoom: "Hely felszabadítása",
    unsave: "Eltávolítás a mentettek közül",
    save: "Mentés későbbre",
    savedTitle: "Mentve",
    new: "Új",
    yourWords: "A szavaid:",
    didYouApply: "Jelentkeztél?",
    iApplied: "Jelentkeztem",
    notYet: "Még nem",
    applyOn: (board: string) => `Jelentkezés: ${board}`,
    skip: "Kihagyás",
    matchTitle: "Mennyire illik ez az állás az önéletrajzodhoz, a motivációs leveledhez és a Rólad részhez, "
      + "1-től 10-ig",
    matchLabel: (fit: number) => `Illeszkedési pontszám: ${fit} a 10-ből`,
    match: (fit: number) => `Illeszkedés ${fit}/10`,
    remote: "Távmunka",
    posted: (age: string) => `Megjelent ${age}`,
    found: (age: string) => `Megtaláltuk ${age}`,
    gone: "Ez az állás már nincs a listádon. Lehet, hogy kihagytad, jelentkeztél rá, vagy túl régi.",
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
      best: ["A legtöbb szavaddal", "Elöl azok az állások, amelyekben a legtöbb szavad szerepel."],
      newest: ["Legújabb az állásoldalon", "Aszerint, hogy az állásoldal szerint mikor jelent meg."],
      arrived: ["Legújabb a listádon", "Aszerint, hogy mikor került fel a listádra, akkor is, ha az oldal napokkal "
        + "korábban tette közzé."],
    },
    fixIt: "Javítás az Állásfigyelőkben",
    fresh: (n: number) => `${n} új állás · Megjelenítés`,
    finding: "Állásaid keresése…",
    heading: (total: string, _one: boolean, filtered: boolean) =>
      (filtered ? `${total} állás felel meg a keresésnek` : `${total} állás illik a szavaidhoz`),
    addJob: "+ Állás hozzáadása",
    search: "Keresés az állásaid között",
    postedLabel: "Megjelenés",
    failed: "Az állásaid nem töltődtek be. Frissítsd az oldalt, és próbáld újra.",
    noneFiltered: "Ezeknek a szűrőknek semmi sem felel meg.",
    clearFilters: "Szűrők törlése",
    noneIn: (hours: number) => `Az elmúlt ${span(hours)} alatt még nem jelent meg a szavaidhoz illő állás. Válassz `
      + "hosszabb időt a „Megjelenés” alatt, vagy adj hozzá több szót.",
    addWords: "Szavak hozzáadása",
    none: "Még egy állás sem illik a szavaidhoz. Egész nap érkeznek új állások, de adhatsz hozzá több szót is.",
    loadingMore: "További állások betöltése…",
    showMore: "További állások",
    matchScore: "Illeszkedési pontszám",
    matchHint: "Mennyire illik egy állás az önéletrajzodhoz, 10-es skálán. Válaszd ki a legalacsonyabbat, amelyet "
      + "még látni szeretnél.",
    anyScore: "Bármilyen pontszám",
    scoreAtLeast: (n: number) => `Legalább ${n} pont`,
    any: "Bármely",
    yourWords: "A szavaid",
    wordsHint: "Csak azokat az állásokat mutatja, amelyekben a kiválasztott szavak szerepelnek.",
    onlyWith: "Csak ezeket tartalmazó állások",
    howMany: "Hány szavadat tartalmazza legalább egy állás",
    anyOne: "Bármelyiket",
    atLeast: (n: number) => `Legalább ${n}-t`,
    yourCv: "Önéletrajzod",
    noCvYet: "Csak azok az állások, amelyekhez még nincs önéletrajzod",
    sortBy: "Rendezés",
    chipMatch: (fit: number) => `Illeszkedés ${fit}+`,
    chipWords: (n: number) => `Legalább ${n} szavad`,
    chipNoCv: "Még nincs önéletrajz",
  },

  map: {
    live: "Élő",
    jobs: "állás",
    searching: "keresés…",
    justFound: "Épp most találtuk",
    find: "Állások keresése a térképen",
    searchTitles: "Keresés a munkakörök között",
    whereOnMap: "Hol a térképen",
    world: "Világ",
    theWorld: "A világ",
    hint: "Koppints egy helyre a térképen az ottani állásokért.",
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
    yourPlan: "A csomagod",
    late: (wait: string) => `Az új állásokat ${wait} késéssel látod.`,
    membersSee: (starter: boolean) => (starter
      ? "A tagok azonnal látják őket, és minden álláshoz önéletrajzot és motivációs levelet kapnak."
      : "A tagok azonnal látják őket, állásfigyelőkkel és minden álláshoz önéletrajzzal."),
    comeWith: (starter: boolean) => (starter
      ? "Az önéletrajz és a motivációs levél minden álláshoz a tagsággal jár."
      : "Az állásfigyelők és az önéletrajz minden álláshoz a tagsággal járnak."),
    waiting: (n: string) => <><b>{n}</b><span className="upgrade-bar-jobs"> új állás</span> vár</>,
    givenByTeam: "A csapattól kapott tagság.",
    givenOnHold: "A csapattól kapott tagság. A saját előfizetésed addig szünetel, és nem számolunk fel érte díjat.",
    trial: (starter: boolean) => (starter ? "Alap, ingyenes kipróbálás" : "Ingyenes kipróbálás"),
    active: (starter: boolean) => (starter ? "Alap, aktív" : "Aktív"),
    // A date is written with its closing dot ("december 18."), so none follows it.
    wontRenew: (name: string, date: string) => `${name}, vége: ${date} Nem újul meg.`,
    trialUntil: (name: string, date: string | null, then: string | null) =>
      `${name}${date ? `, vége: ${date}` : "."}${then ? ` Utána ${then}.` : ""}`,
    activeNext: (name: string, next: string | null) => `${name}.${next ? ` Következő fizetés: ${next}` : ""}`,
    pastDue: "Az utolsó fizetésed nem sikerült, ezért a fiókod addig az ingyenes csomagon marad, amíg nem rendezed.",
    paused: "Szüneteltetve, ezért a fiókod az ingyenes csomagon van.",
    ended: (date: string | null) => `${date ? `Megszűnt: ${date}` : "Megszűnt."} A fiókod az ingyenes csomagon van.`,
    admin: "Adminisztrátorként hozzáférsz.",
    free: "Az ingyenes csomag.",
    // "4,99 € havonta", "25 € 3 havonta".
    price: (amount: string, interval: string, count: number) => {
      const every = { day: "naponta", week: "hetente", month: "havonta", year: "évente" }[interval] ?? interval;
      return `${amount} ${count === 1 ? every : `${count} ${every}`}`;
    },
    stripeFailed: "A Stripe fizetési oldala nem töltődött be. Ellenőrizd az internetkapcsolatodat, és töltsd újra az "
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
    cardKept: "A bankkártyádat a Stripe kezeli, és az ingyenes napok végéig semmit sem vonunk le.",
    paidSecurely: "Biztonságos fizetés a Stripe-on keresztül. Bármikor lemondható.",
    notSetUpPickFree: "A fizetés még nincs beállítva. Egyelőre válaszd az Ingyenes csomagot.",
    notSetUp: "A fizetés még nincs beállítva. Próbáld újra később.",
    choose: "Válassz csomagot",
    chooseLede: "Kezdd ingyen, vagy lásd elsőként az összes állást. Bármikor válthatsz.",
    plansFailed: "A csomagok nem töltődtek be. Töltsd újra az oldalt.",
    onStarter: "Az Alap csomagot használod. Válts csomagot a Stripe-on, és mindez azonnal elérhetővé válik.",
    changePlan: "Csomag módosítása",
    youreMember: "Tag vagy",
    continue: "Tovább",
    paymentFailed: "Az utolsó fizetésed nem sikerült",
    pausedTitle: "Tagságod szünetel",
    settleAt: (owed: boolean) => (owed ? "Fizesd ki a Stripe-on, és minden újra elérhető lesz."
      : "Folytasd a Stripe-on, és minden újra elérhető lesz."),
    payNow: "Fizetés most",
    resume: "Folytatás",
    plan: "Csomag",
  },

  auth: {
    checkEmail: "Nézd meg a postafiókodat",
    signupSent: (email: ReactNode) => <>Ha ez a cím regisztrálható, megerősítő linket küldtünk ide: <strong>{email}</strong>.
      Nyisd meg, és regisztrálva térsz vissza ide, hogy kiválaszd a csomagodat.</>,
    nothingArriving: "Nem érkezett meg? Nézd meg a levélszemét mappát, vagy kérj új linket.",
    signIn: "Bejelentkezés",
    createYourAccount: "Fiók létrehozása",
    email: "E-mail-cím",
    password: "Jelszó",
    // The documents are in English (`legal.englishOnly`), and the box says so.
    agree: (page: (name: "terms" | "privacy" | "cookies" | "data", label: string) => ReactNode) => <>
      Elfogadom a {page("terms", "Felhasználási feltételeket")}, beleértve a felelősségünk korlátozását is, és
      elolvastam az {page("privacy", "Adatvédelmi szabályzatot")}, a {page("cookies", "Sütikről szóló tájékoztatót")}{" "}
      és az {page("data", "Adathasználati szabályzatot")} (angol nyelvűek).</>,
    working: "Folyamatban…",
    createAccount: "Fiók létrehozása",
    newHere: "Új itt? ",
    haveAccount: "Már van fiókod? ",
    createAnAccount: "Hozz létre egy fiókot",
    signInInstead: "Inkább bejelentkezem",
    forgot: "Elfelejtetted a jelszavadat?",
    tickBox: "A feltételek elfogadásához jelöld be a négyzetet.",
    termsFailed: "A feltételeink nem töltődtek be. Töltsd újra az oldalt, és próbáld újra.",
    resent: "Elküldtük. Mindig a legújabb link működik.",
    sending: "Küldés…",
    sendNewLink: "Új link küldése",
    missingToken: "A linkből hiányzik a kód. Próbáld újra az e-mailben kapott linkkel.",
    linkFailed: "Ez a link nem működött.",
    linkFailedTitle: "Ez a link nem működött",
    confirming: "Megerősítés…",
    checkingLink: "A link ellenőrzése.",
    alreadyConfirmed: "Már megerősítetted az e-mail-címedet? ",
    resetSent: (email: ReactNode) => <>Ha ehhez a címhez tartozik fiók, már úton van a jelszó-visszaállító link:{" "}
      <strong>{email}</strong>. Egyszer használható, és egy óra múlva lejár; mindig a legújabb számít.</>,
    resetTitle: "Jelszó visszaállítása",
    resetLede: "Add meg a regisztrációkor használt e-mail-címedet, és küldünk egy visszaállító linket.",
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
    uploadLede: "Elolvassuk, és kitöltjük vele a keresésedet. Utána látod az állásaidat.",
    next: "Tovább",
    backToCv: "← Önéletrajz",
    right: "Így rendben van?",
    rightLede: "Az önéletrajzodból olvastuk ki. Javítsd, ami nem stimmel, aztán nézd meg az állásaidat.",
  },

  legal: {
    names: { terms: "Felhasználási feltételek", privacy: "Adatvédelem", cookies: "Sütik", data: "Adathasználat" },
    back: "← Vissza",
    failed: "Az oldal most nem tölthető be. Ellenőrizd az internetkapcsolatodat, és próbáld újra.",
    englishOnly: "Jogi dokumentumaink egyelőre csak angol nyelven érhetők el.",
  },

  app: {
    serverAnswered: (status: number) => `A szerver hibakóddal válaszolt: ${status}.`,
    noConnection: "Nincs kapcsolat a szerverrel.",
    cantReach: "A Mahoraga most nem érhető el.",
    checkBrowser: "Az oldalnak előbb ellenőriznie kell ezt a böngészőt. Töltsd újra az oldalt, aztán próbáld újra.",
    wentWrong: (status: number) => `Hiba történt (hibakód: ${status}). Töltsd újra az oldalt, és próbáld újra.`,
    notSaved: "Nincs mentve. Ellenőrizd az internetkapcsolatodat, és módosítsd újra.",
    switchTo: (dark: boolean) => (dark ? "Váltás sötét módra" : "Váltás világos módra"),
    noThanks: (term: string) => `Köszönöm, nem: ${term}`,
    typeWord: "Írj be egy szót",
    removeWord: (word: string) => `Eltávolítás: ${word}`,
    longWords: (words: string) => `A hosszú kifejezések kevesebb állást találnak: ${words}. Egy-két szó működik a `
      + "legjobban.",
    suggestedHide: "Javaslatok: koppints egyre, hogy elrejtsd azokat az állásokat",
    suggestedAdd: "Javaslatok: koppints egyre a hozzáadáshoz",
    addTo: (label: string) => `Hozzáadás ide: ${label}`,
    add: "+ Hozzáadás",
    typeToFind: "Kezdj el gépelni",
    mostPicked: (most: number) => `Ennél többet nem választhatsz: ${most}.`,
    readingFile: "A fájl beolvasása…",
    dropHint: "vagy húzd ide · PDF, Word vagy szövegfájl",
    joinDiscord: "Csatlakozz a Discordunkhoz",
    loadingJob: "A teljes álláshirdetés betöltése…",
    noText: "Az állásoldal nem adta meg a hirdetés szövegét. Nyisd meg, és olvasd el ott.",
  },

  saved: {
    title: "Mentett",
    count: (n: number) => `${n} mentett állás`,
    match: (n: number) => `${n} mentett állás felel meg a keresésnek`,
    none: "Még nincs mentett állásod",
    lede: "Koppints a „Mentés” gombra egy állásnál, és itt megőrizzük neked.",
    search: "Keresés a mentett állások között",
    noneMatch: "Egyik mentett állásod sem felel meg.",
    failed: "A mentett állásaid nem töltődtek be. Frissítsd az oldalt, és próbáld újra.",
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
    failed: "A jelentkezéseid nem töltődtek be. Frissítsd az oldalt, és próbáld újra.",
    emptyLede: "Ha jelentkeztél egy állásra, koppints rajta a „Jelentkeztem” gombra, és itt megőrizzük.",
    seeJobs: "Állásaid megtekintése",
    search: "Keresés a jelentkezések között",
    show: (n: number) => `${n} jelentkezés megjelenítése`,
    whereItStands: "Hol tart",
    stepsHint: "Csak a kiválasztott lépéseknél tartó jelentkezéseket mutatja.",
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
    takeOffTitle: "Eltávolítod a Jelentkezések közül?",
    leaves: (title: ReactNode) => <><strong>{title}</strong>: lekerül a Jelentkezések közül, és újra megjelenhet az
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
    title: "Önéletrajzod és a többi",
    madeForYou: "Neked készült",
    yourDetails: "Az adataid",
    looks: "Önéletrajzaid és motivációs leveleid megjelenése",
    foundWords: (n: number) => `${n} új szót találtunk neked.`,
    seeInSearch: "Megtekintés a Keresésemben",
    ages: [["Bármikor készült", null], ["Több mint egy hete készült", 7], ["Több mint egy hónapja készült", 30],
           ["Több mint 3 hónapja készült", 90]],
    keptHere: "Minden elkészült dokumentumot itt őrzünk meg, hogy újra letölthesd: minden álláshoz a legújabbat.",
    storageUsed: "Felhasznált tárhely",
    used: (used: string, of: string, full: boolean) =>
      `${used} / ${of} felhasználva${full ? ": megtelt, az újakat addig nem őrizzük meg, amíg nem törölsz néhányat" : ""}`,
    needMembership: "Az önéletrajz és a motivációs levél minden álláshoz a tagsággal jár.",
    noneYet: (makes: boolean) => `Még nincs ilyen.${makes
      ? " Koppints az „Önéletrajz készítése” gombra egy állásnál, és itt megőrizzük." : ""}`,
    showAll: (n: number) => `${n} dokumentum megjelenítése`,
    searchMade: "Keresés állás vagy cég szerint",
    searchLabel: "Keresés a dokumentumaid között",
    made: "Készült",
    noneMatch: "Egyik sem felel meg.",
    madeFor: (label: string, title: string | null, company: string | null) => <><strong>{label}</strong>{" "}
      ehhez: {title ?? "már nem szereplő állás"}{company ? ` (${company})` : ""}</>,
    madeOn: (date: string, kb: number) => ` · Készült: ${date} · ${kb} KB`,
    download: "Letöltés",
    delete: "Törlés",
    deleting: "Törlés…",
    keep: "Megtartás",
    deleteShown: (n: number, all: boolean) => (n === 1 ? "Ennek törlése" : all ? `Az összes (${n}) törlése`
      : `Ezek (${n}) törlése`),
    deleteShownTitle: (n: number, all: boolean) => (n === 1 ? "Törlöd ezt?" : all ? `Törlöd az összeset (${n})?`
      : `Törlöd ezeket (${n})?`),
    goneForGood: "Véglegesen törlődnek. Bármelyiket újra elkészítheted az állásánál.",
    kinds: { cv: "Önéletrajz", cover_letter: "Motivációs levél" },
    otherFile: "Egyéb fájl",
    uploadedAgo: (age: string) => `Feltöltve ${age}`,
    charsRead: (n: string) => `${n} karakter beolvasva`,
    everyFile: "Minden bekapcsolt fájlt felhasználunk. Kapcsolj ki egyet, ha meg akarod tartani, de nem használni.",
    uploaded: "Feltöltött fájlok",
    useFile: (name: string) => `Használat: ${name}`,
    inUse: "Használatban",
    notUsed: "Nincs használatban",
    downloadFile: (name: string) => `Letöltés: ${name}`,
    removeFile: (name: string) => `Eltávolítás: ${name}`,
    whatFile: "Milyen fájl ez?",
    isIt: (name: string) => <><strong>{name}</strong>: ez az önéletrajzod vagy egy motivációs levél?</>,
    myCv: "Az önéletrajzom",
    aCover: "Motivációs levél",
    uploadCover: "Motivációs levél feltöltése",
    uploadCv: "Önéletrajz feltöltése",
    uploadFile: "Fájl feltöltése",
    removeTitle: (name: string) => `Eltávolítod ezt: ${name}?`,
    removeBody: "Törlődik a dokumentumaid közül. Ha újra használni szeretnéd, töltsd fel ismét.",
    removeIt: "Eltávolítás",
    aboutYou: "Rólad",
    aboutHint: "Amit az önéletrajzod kihagy: a személyes hátered, például projektjeid, sokéves tapasztalatod, "
      + "versenyek, mindennapi tevékenységeid, eredményeid, kutatásaid és így tovább.",
    words: (n: number) => `${n.toLocaleString("hu")} szó`,
    over: (count: string, most: string) =>
      `${count}. Legfeljebb ${most} szó lehet, ezért rövidítsd egy kicsit, hogy menteni tudd.`,
    enough: (count: string, most: string) => `${count}. Ez elég a munkához. Legfeljebb ${most} szót írhatsz.`,
    short: (count: string, enough: number) => `${count}. Írj ${enough} szónál többet.`,
    empty: (enough: number) => `Írj ${enough} szónál többet.`,
    yourName: "A neved",
    nameHint: "Minden általunk készített önéletrajz tetején.",
    yourLinks: "Linkjeid",
    linksHint: "LinkedIn, portfólió vagy saját weboldal. Nem kötelező.",
    linksPlaceholder: "linkedin.com/in/nev",
    notSavedName: "Még nincs mentve: írd be a neved.",
  },

  addJob: {
    back: "← Állásaid",
    title: "Máshol találtál egy állást?",
    lede: "Illeszd be ide a linkjét. Ha megvan nálunk, megmutatjuk, ha nincs, beolvassuk az oldaláról, és "
      + "hozzáadjuk.",
    link: "Az állás linkje",
    reading: "Az állás beolvasása…",
    find: "Állás keresése",
    forMembers: "Állás hozzáadása link alapján a tagsággal jár.",
    added: "Az általad hozzáadott állások",
    failed: "Az általad hozzáadott állások nem töltődtek be. Frissítsd az oldalt, és próbáld újra.",
    openPage: "Az oldal megnyitása",
    known: "Ez az állás már megvan nálunk. Itt van.",
    typed: "Elmentettük neked. Csak te látod, és készen áll az önéletrajzodhoz.",
    read: "Hozzáadtuk. Itt van, készen áll az önéletrajzodhoz.",
    closed: "Erre az állásra már nem lehet jelentkezni.",
    nothing: "Nem tudtuk beolvasni azt az oldalt. Másold át róla az állást az alábbi mezőkbe.",
    part: "Csak egy részét tudtuk beolvasni. Ellenőrizd, töltsd ki, ami hiányzik, és mentsd el.",
    jobTitle: "Munkakör",
    company: "Cég",
    where: "Hol",
    whereHint: "Egy város vagy egy ország, vagy Távmunka.",
    what: "Miről szól az állás",
    whatHint: "Illeszd be a teljes leírást az állás oldaláról.",
    save: "Állás mentése",
  },

  bell: {
    events: {
      "telegram.broken": ["A Telegram-kézbesítés leállt", "A Telegram már nem fogadja az üzeneteinket, így az "
        + "állások nem jutnak el oda. Ha letiltottad a botot, kapcsold össze újra a Telegramot az Állásfigyelők "
        + "oldalon."],
      "account.password_changed": ["A jelszavadat megváltoztatták", "Minden munkamenetből kijelentkeztettünk. Ha nem te "
        + "voltál, azonnal állíts be új jelszót a bejelentkezési oldalon."],
      "document.not_ready": ["Egy dokumentumot nem sikerült elkészíteni"],
      "documents.storage_full": ["Megtelt a dokumentumtárhelyed", "Az új önéletrajzokat és motivációs leveleket nem "
        + "mentjük el. Törölj néhányat a Dokumentumaim oldalon, hogy helyet szabadíts fel; addig mindegyik az "
        + "elkészülte után rövid ideig letölthető."],
      "document.needs_ai_account": ["Kapcsold össze az AI-fiókodat a dokumentumok készítéséhez", "A Beállításokban "
        + "kapcsold össze az AI-fiókodat, majd koppints újra a készítés gombra."],
      "document.needs_upload": ["Töltsd fel, amiből a dokumentumaid készülnek", "Töltsd fel az önéletrajzodat vagy "
        + "motivációs leveledet a Dokumentumaim oldalon, vagy kapcsold be ott, majd koppints újra a készítés "
        + "gombra."],
      "document.needs_membership": ["Az önéletrajzok és motivációs levelek készítése a tagsággal jár"],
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
    uses: { scores: "minden állást pontozzunk neked", find: "több hozzád illő állást találjunk",
            write: "megírjuk önéletrajzaidat és motivációs leveleidet" },
    why: (uses: string, enough: number) => `Arra használjuk, hogy ${uses}. Írj ${enough} szónál többet.`,
    addMore: "Írj többet magadról",
    written: (n: number, why: string) => `Eddig ${n} szót írtál. ${why}`,
    tellUs: "Mesélj magadról",
  },

  looks: {
    what: { cv: "Önéletrajzaid", cover: "Motivációs leveleid" },
    change: { cv: "Önéletrajzaid kinézetének módosítása", cover: "Motivációs leveleid kinézetének módosítása" },
    pick: { cv: "Válaszd ki önéletrajzaid kinézetét", cover: "Válaszd ki motivációs leveleid kinézetét" },
    now: (kind: Kind, look: string) => `${kind === "cv" ? "Önéletrajzaid" : "Motivációs leveleid"} mostantól így `
      + `néznek ki: ${look}.`,
    intro: "Minden önéletrajzot és motivációs levelet az általad választott kinézetben és színben készítünk.",
    own: "A kinézet saját színe",
    colour: (name: ReactNode) => <>Szín: <strong>{name}</strong></>,
    colours: { navy: "Sötétkék", blue: "Kék", teal: "Kékeszöld", green: "Zöld", purple: "Lila", wine: "Bordó",
               rust: "Rozsdabarna", graphite: "Grafitszürke" },
    tapOne: "Koppints egyre a használatához. Mindegyik könnyen olvasható, emberek és az állásoldalak szoftverei "
      + "számára is.",
  },

  build: {
    ready: (kind: Kind, title?: string | null) => `Elkészült ${kind === "cv" ? "az önéletrajzod" : "a motivációs "
      + "leveled"} ehhez az álláshoz${title ? `: ${title}` : ""}.`,
    failed: (kind: Kind, title?: string | null) => `Nem sikerült elkészíteni ${kind === "cv" ? "az önéletrajzodat"
      : "a motivációs leveledet"} ehhez az álláshoz${title ? `: ${title}` : ""}.`,
    notStarted: (kind: Kind) => `Nem sikerült elindítani ${kind === "cv" ? "az önéletrajzod" : "a motivációs leveled"} `
      + "készítését. Koppints újra a készítés gombra.",
    today: "Mára ennyi dokumentumot készíthettél. Holnap újra készíthetsz.",
    paused: "A dokumentumok készítése egy pillanatra szünetel. Próbáld újra hamarosan.",
    didNotWork: "Ez nem sikerült. Próbáld újra.",
    notThisTime: "Ezúttal nem sikerült elkészíteni. Próbáld újra.",
    deleted: "Ezt törölték. Készítsd el újra.",
    linkFirst: "Előbb kapcsold össze az AI-fiókodat",
    linkFirstBody: (kind: Kind) => `${kind === "cv" ? "Önéletrajzodat" : "Motivációs leveledet"} egy már meglévő AI-fiók `
      + "írja. Kapcsold össze egyszer, és a készítés elindul.",
    uploadFirst: (cv: boolean) => (cv ? "Előbb töltsd fel az önéletrajzodat" : "Előbb tölts fel egy motivációs levelet"),
    writtenFrom: (cv: boolean) => (cv ? "Minden önéletrajzot a tiédből írunk."
      : "Motivációs leveleidet egy korábban megírt leveledből írjuk."),
    making: (kind: Kind, title: ReactNode) => <>{kind === "cv" ? "Önéletrajzod" : "Motivációs leveled"} készül
      {title ? <> ehhez: <strong>{title}</strong></> : null}…</>,
  },

  install: {
    added: "A Mahoraga a kezdőképernyődön van. Nyisd meg onnan.",
    title: "Töltsd le a Mahoraga alkalmazást",
    lede: "Úgy ül a kezdőképernyődön, mint bármelyik másik alkalmazás. Nem kell semmit letölteni áruházból.",
    lockScreen: "Értesítések a zárolási képernyőn",
    lockScreenMore: (apple: boolean) => `Abban a percben értesülsz, amikor megjelenik egy állás, amelyet keresel.${apple
      ? " iPhone-on csak az alkalmazáson keresztül érkeznek." : ""}`,
    oneTap: "Egy koppintás az állásaidig",
    oneTapMore: "Közvetlenül a kezdőképernyőről, címet sem kell beírnod.",
    full: "Teljes képernyő",
    fullMore: "Böngészősávok nélkül, csak az állásaid.",
    how: "Így adhatod hozzá",
    gotIt: "Értem",
    apple: [
      ["Koppints a Megosztás gombra", " A négyzet egy nyíllal, a böngésző sávjában vagy a ⋯ alatt."],
      ["Koppints a Főképernyőhöz adás pontra", " Görgess lejjebb a listában, ha nem látod."],
      ["Nyisd meg a Mahoragát a kezdőképernyőről", " Ott egyszer jelentkezz be, és kész."],
    ],
    other: [
      ["Koppints a böngésző menüjére", " A ⋮ a képernyő tetején vagy alján."],
      ["Koppints az Alkalmazás telepítése vagy a Hozzáadás a kezdőképernyőhöz pontra", ""],
      ["Nyisd meg a Mahoragát a kezdőképernyőről", ""],
    ],
  },

  discord: {
    back: {
      linked: "A Discord-fiókodat összekapcsoltuk. Csatlakozz a szerverhez, ott vár a csomagodhoz tartozó szerep.",
      cancelled: "A Discord-fiókodat nem kapcsoltuk össze.",
      failed: "A Discord-fiókodat nem sikerült összekapcsolni. Próbáld újra egy perc múlva.",
    },
    why: "Kérj segítséget a jelentkezéseidhez, beszélgess más álláskeresőkkel, és mondd el a Mahoraga "
      + "fejlesztőinek, mit szeretnél legközelebb.",
    linkedAs: (name: string) => `Összekapcsolva: ${name}`,
    link: "Kapcsold össze a Discord-fiókodat",
    roleWaiting: "A csomagodhoz tartozó szerep vár a szerveren.",
    unlink: "Leválasztás",
    soItKnows: "Így a szerver tudja, melyik csomagod van, és megadja a hozzá tartozó szerepet.",
    linkMine: "Discord-fiókom összekapcsolása",
    join: "Csatlakozás a szerverhez",
    hello: "Aztán gyere, és köszönj be.",
  },

  help: {
    title: "Súgó és támogatás",
    lede: "Elöl a gyors válaszok. Ha a tiédet nem találod, írj nekünk, és egy munkatársunk válaszol.",
    answers: [
      ["Hogyan választjuk ki az állásaidat?",
       "Egy állás akkor jelenik meg, ha szerepel benne valamelyik zöld szavad, és a címében vagy a cég nevében "
       + "egyik piros szavad sem szerepel. Olyan helyen, nyelven és munkavégzési módban is kell lennie, amelyet "
       + "kiválasztottál. Mindezt a Keresésem oldalon módosíthatod."],
      ["Hogyan készíthetek önéletrajzot vagy motivációs levelet?",
       "Az önéletrajzok és a motivációs levelek a tagsággal járnak. A Beállításokban kapcsold össze a saját "
       + "AI-fiókodat: jelentkezz be a Claude-ba vagy a ChatGPT-be, vagy adj meg egy API-kulcsot. Töltsd fel "
       + "az önéletrajzodat a Dokumentumaim oldalon, a motivációs levelekhez pedig egy motivációs levelet is. Ezután "
       + "bármelyik állás alatt koppints az „Önéletrajz készítése” vagy a „Motivációs levél készítése” gombra. "
       + "A dokumentumot ezzel a fiókkal írjuk, és PDF-ként töltheted le. Ha valami hiányzik, a gomb megmondja, mi."],
      ["Jelentkezhetek itt az állásokra?",
       "Nem, az állás saját oldalán jelentkezel, mi pedig ezt gyorssá tesszük. Koppints az állás alatti "
       + "„Jelentkezés: …” gombra: az állás azon az oldalon nyílik meg, ahol meghirdették, és ott jelentkezel. Utána "
       + "koppints a „Jelentkeztem” gombra."],
      ["Hogyan kaphatom meg az új állásokat a telefonomon?",
       "Az állásfigyelők fizetős csomaggal járnak. Az Állásfigyelők oldalon hozz létre egy állásfigyelőt a "
       + "kívánt szavakra, cégekre vagy helyekre, majd kapcsold be az értesítéseket ezen a telefonon, vagy "
       + "kapcsold össze a Telegramot. Egy állásfigyelő minden reggel egy e-mailt is küldhet. Mindez nem kötelező, "
       + "az Állások oldala enélkül is megtelik. Telefonon előbb koppints az „Alkalmazás telepítése” gombra: "
       + "iPhone-on az értesítések csak az alkalmazáson keresztül érkeznek."],
      ["Hogyan tüntethetek el egy állást?",
       "Koppints a „Kihagyás” gombra. Az állás lekerül az Állások oldaláról, és frissítés után sem tér vissza. "
       + "Véletlenül koppintottál rá? Koppints a „Visszavonás” gombra a helyén maradó sorban."],
      ["Hol találom az állásokat, amelyekre jelentkeztem?",
       "Koppints egy állásnál a „Jelentkeztem” gombra. Az állás lekerül az Állások oldaláról, és a Jelentkezések "
       + "között marad, akkor is, ha már nem felel meg a keresésednek."],
      ["Elfelejtettem a jelszavamat.",
       "Jelentkezz ki, majd a bejelentkezési oldalon koppints az „Elfelejtetted a jelszavadat?” linkre. E-mailben "
       + "küldünk egy linket, amellyel új jelszót állíthatsz be."],
    ],
    quick: "Gyors válaszok",
    smallPrint: "Jogi tudnivalók",
    team: "Beszélj a csapattal",
    teamLede: "Tagoknak szóló csevegés a Mahoraga fejlesztőivel.",
    openChat: "A tagok csevegésének megnyitása",
    discord: "Csatlakozz hozzánk a Discordon",
    writeAnother: "Újabb üzenet írása",
    write: "Írj nekünk",
    writeLede: "Minden üzenetet egy munkatársunk olvas el, és e-mailben, angol nyelven válaszol.",
    subject: "Tárgy",
    subjectHint: "Néhány szó arról, miről van szó.",
    message: "Üzenet",
    messageHint: "Mit próbáltál tenni, és mi történt. Kérjük, ne írj bele jelszót vagy kulcsot.",
    send: "Üzenet küldése",
    ownApp: (email: string) => `Inkább a saját leveleződet használnád? Írj ide: ${email}.`,
    emailUs: "E-mail küldése",
  },

  ai: {
    who: { claude_login: "Claude Pro vagy Max előfizetéssel", codex_login: "ChatGPT-előfizetéseddel" },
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
    lead: (make: ReactNode) => <>Önéletrajzaidat és motivációs leveleidet egy már meglévő AI írja. Kapcsold össze
      egyszer, majd bármelyik állásnál nyomd meg ezt: {make}.</>,
    linkedList: "Összekapcsolt AI-fiókok",
    apiKey: "API-kulcs",
    signedIn: "Bejelentkezve",
    linkedOn: (date: string) => ` · összekapcsolva: ${date}`,
    writesWith: (model: ReactNode) => <>Ezzel ír: {model}</>,
    writesBoth: (cv: ReactNode, cover: ReactNode) => <>Önéletrajzot ezzel ír: {cv}, motivációs levelet ezzel:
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
    privacy: "A szolgáltató saját oldalán jelentkezel be, így a jelszavadat soha nem látjuk. Amit tőle kapunk, "
      + "titkosítva tároljuk, és soha többé nem mutatjuk meg, még neked sem. Bármikor eltávolíthatod itt.",
    useKey: "Inkább API-kulcsot használok",
    forDevelopers: "Fejlesztőknek, akik használat szerint fizetnek az Anthropicnak vagy az OpenAI-nak.",
    removeTitle: (account: string) => `Eltávolítod ezt: ${account}?`,
    removeBody: "Önéletrajzaidat és motivációs leveleidet többé nem ezzel írjuk. Később újra összekapcsolhatod.",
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
    gettingReady: "Előkészítjük a bejelentkezési oldalt. Ez néhány másodpercig tart.",
    nowInUse: "Most már használatban van, és minden állás alatt ott vannak a készítés gombjai.",
    approveOn: (page: string) => `Hagyd jóvá a megnyílt oldalon (${page}).`,
    signInOn: (page: string) => `Jelentkezz be a megnyílt oldalon (${page}).`,
    notThere: " Nem jelent meg? ",
    openHere: "Megnyitás innen",
    showsCode: (page: string) => `Ezután egy kódot mutat (${page}). Másold ki az egészet.`,
    pasteCode: "Illeszd be ide a kódot",
    typeCode: "Amikor kéri, írd be ezt a kódot:",
    theCode: "A beírandó kód",
    copied: "Kimásolva",
    copy: "Másolás",
    waitingFor: (page: string) => `Ha megtetted, magától befejeződik. Várakozás erre: ${page}…`,
    newLink: "Új link kérése",
    checking: "Ellenőrzés…",
    linkIt: "Összekapcsolás",
  },

  settings: {
    loading: "Beállításaid betöltése…",
    title: "Beállítások",
    ai: "AI-fiókjaid",
    account: "Fiókod",
    signOut: "Kijelentkezés",
    changed: "Megváltoztattuk. Jelentkezz be újra az új jelszavaddal.",
    changePassword: "Jelszó megváltoztatása",
    current: "Jelenlegi jelszó",
    everywhere: "Ezzel mindenhol kijelentkezel, itt is.",
    changing: "Módosítás…",
    change: "Jelszó megváltoztatása",
    deleteMine: "Fiókom törlése",
    deleteTitle: "Törlöd a fiókodat?",
    deleteBody: "Dokumentumaidat, szavaidat és kulcsaidat töröljük, titkosítási kulcsodat megsemmisítjük. Tagságod azonnal "
      + "megszűnik, és több díjat nem terhelünk. Ez nem vonható vissza.",
    typePassword: "A megerősítéshez írd be a jelszavadat",
    forGood: "Végleges törlés",
    keep: "Megtartom",
  },

  alerts: {
    channels: {
      bell: ["Itt az oldalon", "A csengő alatt, az oldal tetején", "az oldalra"],
      push: ["A telefonodra vagy böngésződbe", "Értesítés, amint egy állás megfelel", "a telefonodra"],
      telegram: ["Telegram", "A saját Telegram-botodon keresztül", "Telegramra"],
      email: ["Reggeli e-mail", "Naponta egy e-mail azzal, amit talált", "reggeli e-mailben"],
    },
    failed: "Az állásfigyelőid nem töltődtek be. Frissítsd az oldalt.",
    loading: "Állásfigyelőid betöltése…",
    title: "Állásfigyelők",
    lede: "Értesülj az állásokról, amint megjelennek: egy követett cégtől, egy kívánt városból, vagy bármiről, ami "
      + "megfelel a szavaidnak.",
    newAlert: "Új állásfigyelő",
    full: (n: number) => `Már ${n} állásfigyelőd van, ennél több nem lehet. Törölj egyet, hogy újat hozhass létre.`,
    checked: (age: string) => `Új állásokat utoljára ellenőrizte: ${age}`,
    isOn: (name: string) => `${name} bekapcsolva`,
    on: "Be",
    off: "Ki",
    found: (n: number, days: number) => `${n} találat az elmúlt ${days} napban`,
    nothingYet: "Még nincs találat",
    sendsTo: (list: string) => ` · Küldés: ${list}`,
    sendsNowhere: " · Sehová sem küld",
    telegramBroken: "A Telegram már nem fogadja az üzeneteket.",
    telegramNotConnected: "A Telegram még nincs összekapcsolva.",
    fixTelegram: "Telegram javítása",
    connectTelegram: "Telegram összekapcsolása",
    noPhone: (off: boolean) => `Még egyetlen telefon sem kapja ezeket.${off ? ""
      : " Nyisd meg ezt az állásfigyelőt a telefonodon, és mentsd el."}`,
    turnOn: "Bekapcsolás ezen a telefonon",
    seeFound: "Találatok megtekintése",
    change: "Módosítás",
    followsSearch: "Az Állások listája",
    followsScore: (n: number) => `illeszkedés ${n}+`,
    wouldHave: (name: string, n: number, days: number) => (n
      ? `„${name}” ${n} állást talált volna az elmúlt ${days} napban.`
      : `„${name}” semmit sem talált volna az elmúlt ${days} napban. Kevesebb szóval, céggel vagy hellyel többet talál.`),
    changeTitle: (name: string) => `„${name}” módosítása`,
    deleteAlert: "Állásfigyelő törlése",
    make: "Állásfigyelő létrehozása",
    name: "Név",
    nameHint: "Hogy tudd, melyik állásfigyelő küldte az állást.",
    namePlaceholder: "Könyvelő, Budapest",
    onlyList: "Csak az Állások listámon szereplő állások",
    onlyListHint: "A Keresésem szavainak is egyezniük kell.",
    words: "Szavak",
    wordsHint: "Ezek bármelyike az állás címében vagy szövegében.",
    companies: "Cégek",
    companiesHint: "Ezen munkáltatók bármelyikének állásai.",
    typeCompany: "Írj be egy céget",
    places: "Helyek",
    placesHint: "Országok vagy városok. Ha üres: bárhol.",
    typePlace: "Írj be egy helyet",
    someSites: "Csak egyes állásoldalak",
    someSitesHint: "Kikapcsolva: minden oldal.",
    score: "Illeszkedési pontszám",
    scoreHint: "Mennyire illik egy állás az önéletrajzodhoz, 1-től 10-ig.",
    scoreNeedsCv: "Ehhez töltsd fel az önéletrajzodat a Dokumentumaim oldalon.",
    anyScore: "Bármilyen pontszám",
    orMore: (n: number) => `Legalább ${n}`,
    sendTo: "Új állások küldése ide",
    allAlerts: "← Minden állásfigyelő",
    loadingFound: "A találatok betöltése…",
    foundNewest: (n: number, days: number) => `${n} találat az elmúlt ${days} napban, elöl a legújabbak.`,
    nothingYetHere: "Még semmi. Amint egy állás megfelel, itt lesz.",
    foundFailed: "A találatok nem töltődtek be. Frissítsd az oldalt, és próbáld újra.",
    phone: {
      on: "Ezen a telefonon bekapcsolva.",
      off: "Mentéskor ez a telefon engedélyt kér az értesítésekhez.",
      blocked: "Az értesítések itt le vannak tiltva. Engedélyezd őket ehhez az oldalhoz a böngésző beállításaiban.",
      "home-screen": "iPhone-on előbb tedd ki ezt az oldalt a Kezdőképernyőre, majd onnan nyisd meg.",
      unsupported: "Ez a böngésző nem tud értesítéseket megjeleníteni. Nyisd meg az oldalt a telefonodon.",
    },
    sendTest: "Teszt küldése",
    sentSoon: "Elküldtük. Néhány másodpercen belül meg kell jelennie.",
    tgBroken: (bot: string) => `A Telegram már nem fogadja az üzeneteket innen: @${bot}. Nyisd meg, nyomd meg a `
      + "Start gombot, majd küldj egy tesztet.",
    tgConnected: (bot: string) => `Összekapcsolva: @${bot}. Minden Telegramra küldő állásfigyelő ezt használja.`,
    openBot: (bot: string) => `@${bot} megnyitása`,
    disconnect: "Leválasztás",
    checkTelegram: "Elküldtük. Nézd meg a Telegramot.",
    step1: (code: ReactNode) => <><strong>Hozd létre a botodat.</strong> A Telegramban nyisd meg a @BotFathert,
      küldd el neki ezt: {code}, és adj a botnak bármilyen nevet. Válaszul egy tokent küld.</>,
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
    offerTitle: "Értesülj elsőként az új állásokról",
    offerBody: "A keresésed már most a csengőhöz küldi az új állásokat. Kapd meg őket a telefonodon vagy a Telegramon "
      + "is.",
    setUp: "Állásfigyelők beállítása",
    notNow: "Most nem",
    install: "Az alkalmazás telepítése",
  },

  search: {
    title: "Az állások, amelyeket keresel",
    lede: "A zöld szavakra keresünk: egy állás csak akkor jelenik meg, ha szerepel benne valamelyik. A piros szavak "
      + "elrejtik az állásokat. Válaszd meg őket gondosan.",
    moreWords: (n: number) => `adj meg még ${n} zöld szót`,
    pickCountry: "válassz országot",
    pickWay: "válaszd ki, hogyan szeretnél dolgozni",
    pickLanguage: "válassz nyelvet",
    typeName: "írd be a neved",
    wait: "várj egy pillanatot",
    reading: "Annak beolvasása, amit találtunk…",
    wanted: "A keresett állások",
    wantedHint: (n: number) => `Munkakörök vagy készségek, legalább ${n}. A szám azt mutatja, a listádon hány állásban `
      + "szerepel.",
    wantedPlaceholder: "Munkakör vagy készség",
    suggestedForYou: "Javaslatok neked: koppints egyre a hozzáadáshoz",
    countries: "Országok",
    countriesHint: (n: number) => `Hol szeretnél dolgozni, legfeljebb ${n}.`,
    typeCountry: "Írj be egy országot",
    languages: "Nyelvek",
    languagesHint: "A nyelvek, amelyeken dolgozni tudsz.",
    typeLanguage: "Írj be egy nyelvet",
    how: "Hogyan szeretnél dolgozni?",
    missing: (finishing: boolean, list: string) => `${finishing ? "A továbblépéshez" : "Még nincs mentve"}: ${list}.`,
    opening: "Állásaid megnyitása…",
    showMe: "Mutasd az állásaimat",
    unwanted: "A nem kívánt állások",
    unwantedHint: "Az ezen szavak bármelyikét tartalmazó állások rejtve maradnak.",
    hidePlaceholder: "Elrejtendő szó hozzáadása",
    hiding: (said: string) => `Elrejtjük az ezeket tartalmazó állásokat: ${said}.`,
    notHiding: "Egy állást sem rejt el.",
    andMore: (list: string, n: number) => `${list} és még ${n}`,
    workplaces: {
      remote: ["Távmunka", "Otthonról, minden nap"],
      hybrid: ["Hibrid", "Néhány nap otthonról, néhány bent"],
      onsite: ["Helyszíni", "Minden nap a munkahelyen"],
    },
  },

  finder: {
    filters: "Szűrők",
    filtersOn: (n: number) => `Szűrők, ${n} bekapcsolva`,
    on: "Bekapcsolt szűrők",
    takeOff: (label: string) => `Eltávolítás: ${label}`,
    clearAll: "Összes törlése",
    remoteOnly: "Csak távmunka",
    where: "Hol",
    whereHint: "Választhatsz többet is. Koppints egy országra a városai megjelenítéséhez.",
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
    sitesHint: "Csak a kiválasztott oldalak állásait mutatja. Ha egyiket sem választod, mindegyikét.",
    showing: (total: number, cut: boolean) => `${total}${cut ? "+" : ""} állás megjelenítése`,
    continents: { EU: "Európa", AS: "Ázsia", AF: "Afrika", NA: "Észak-Amerika", SA: "Dél-Amerika", OC: "Óceánia",
                  AN: "Antarktisz" },
  },

  plans: NAMES,

  landing: {
    sections: "Részek",
    dock: {
      top: ["Mahoraga", "Fel"], map: ["Térkép", "Térkép"], what: ["Mi ez?", "Mi ez"],
      how: ["Hogyan működik?", "Hogyan"], live: ["Működés közben", "Demó"], price: ["Árak", "Árak"],
      start: ["Kezdés", "Kezdés"],
    },
    signIn: "Belépés",
    startFree: "Kezdd el ingyen",
    signUp: "Regisztráció",
    hero: ["Vegyenek észre", "elsőként."],
    tagline: "Az álláskeresés, amely magától működik.",
    heroSub: <>Minden állásra egyre többen jelentkeznek, és a kiválasztás már az első héten elkezdődik. A Mahoraga
      segítségével te <strong>korán</strong> ott leszel, <strong>az álláshoz készült önéletrajzzal.</strong></>,
    howItWorks: "Hogyan működik?",
    sources: ["Egyenesen a forrásból.", "Amint egy állás megjelenik."],
    what: ["Minden állásoldal.", "Egyetlen lista neked."],
    whatLede: "Mindegyiket átnézi helyetted, és csak a hozzád illő állásokat tartja meg. Nem kell többé egyenként "
      + "végigjárnod az oldalakat.",
    how: ["Te jelentkezel.", "A többit mi intézzük."],
    howLede: "Órákig tartó keresés, átírás és nyilvántartás, amelyet elvégzünk helyetted.",
    perks: [
      ["Új állások percek, nem napok alatt", <>Az állások abban a percben megjelennek, amikor felkerülnek az
        oldalakra. Jelentkezz, mielőtt a többiek tennék.</>],
      ["Azonnali értesítés a telefonodon", <>Nem kell többé frissítgetned az állásoldalakat. Kövess egy céget, egy
        várost vagy egy munkakört, és azonnal tudni fogsz minden új hirdetésről.</>],
      ["Illeszkedési pontszám minden álláson", <>Minden állás 10-es skálán kap pontszámot aszerint, mennyire illik
        hozzád. Szűrj pontszám, ország, távmunka vagy állásoldal szerint, egyetlen koppintással.</>],
      ["Mentsd el későbbre", <>Még nem állsz készen? Koppints a könyvjelzőre, és az állás minden részletével
        megvár, amíg jelentkezel, vagy amíg le nem jár.</>],
      ["Minden álláshoz külön önéletrajz, másodpercek alatt", <>Egy koppintás: önéletrajz és motivációs levél az
        adott álláshoz, a saját önéletrajzodból. Semmi kitalált adat, semmit sem kell átírnod.</>],
      ["Minden jelentkezés nyomon követve", <>Jelentkezés, interjú, ajánlat, felvétel: mindegyik egyetlen
        koppintás. Nem kell többé Excel-táblázatot vagy Google Táblázatokat vezetned.</>],
    ] as [string, ReactNode][],
    passed: (rate: number) => <strong>Az önéletrajzok {rate}%-a minden hivatalos ATS-ellenőrzésen átment.</strong>,
    madeToPass: <><strong>A hivatalos ATS-ellenőrzésekre készül,</strong> és mindegyiket ellenőrizzük, mielőtt
      megkapod.</>,
    ownAi: "Az önéletrajzok és a motivációs levelek a saját ChatGPT- vagy Claude-fiókoddal készülnek.",
    live: ["Nézd meg", "működés közben."],
    liveLede: <>Ez a te Állások oldalad. Koppints az <strong>Önéletrajz készítése</strong> gombra, és nézd meg,
      hogyan készül el egy önéletrajz erre az állásra.</>,
    onPhone: "Új állások a telefonodon",
    onPhoneLede: "Értesítést kapsz, amint megjelenik egy neked való állás, közvetlen linkkel az önéletrajzodhoz.",
    price: ["Keress okosabban.", "Előzd meg a tömeget.", "Csatlakozz most."],
    start: ["Kezdd el", "néhány perc alatt."],
    startLede: "Két lépés. Az elsőt te végzed el, egyszer.",
    paths: [
      ["Néhány perc, egyszer", "Te beállítod", ["Töltsd fel az önéletrajzodat", "Nézd át a javasolt kulcsszavakat",
                                              "Válaszd ki az országokat és a nyelveket"]],
      ["Utána minden nap", "Magától működik", ["Hozzád illő új állások, minden nap",
                                               "Bármelyikhez önéletrajz egy koppintással",
                                               "Értesítések a telefonodon"]],
    ],
    cta: "Nincs bonyolult beállítás, semmit sem kell telepítened. Állásaid a telefonodon vagy a laptopodon, bárhol is "
      + "vagy.",
    noCard: "Nem kell bankkártya.",
    footTag: "Az álláskeresés, amely magától működik",
    contact: "Kapcsolat",
    art: {
      you: "Te, 1. nap",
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
    ask: ["Kérdésed van?", "Kérdezz minket."],
    // What we write to people is English (owner, 2026-12-05), so the reply is said to be in it.
    askLede: "Minden üzenetet egy munkatársunk olvas el, és e-mailben, angol nyelven válaszol.",
    received: "Üzenetedet megkaptuk",
    replyTo: (email: string) => `Erre a címre válaszolunk: ${email}`,
    reference: "Hivatkozási szám",
    askMore: "Újabb kérdés",
    yourEmail: "E-mail-címed",
    yourQuestion: "Kérdésed",
    sending: "Küldés…",
    send: "Kérdés elküldése",
    emailOnly: "E-mail-címedet kizárólag a válaszhoz használjuk.",
    discord: "Csatlakozz hozzánk a Discordon",
    discordLede: "Mondd el a véleményedet, kérd, amit legközelebb szeretnél, és beszélgess a Mahoraga fejlesztőivel.",
    flow: {
      sources: ["LinkedIn", "Állásportálok", "Cégek karrieroldalai"],
      every: "Minden állásoldal",
      everyLede: "LinkedIn, állásportálok és cégek karrieroldalai: minden új állás abban a percben, amikor megjelenik.",
      leftOut: ["Ugyanaz az állás kétszer", "Ország, ahol nem dolgozhatsz", "A piros szavaid"],
      fits: "Csak ami hozzád illik",
      fitsLede: "A szavaid, országaid és nyelveid. Soha nem látod kétszer ugyanazt az állást.",
      list: [["Ápoló", "ápoló"], ["Idősotthoni ápoló", "ápoló · gondozás"], ["Gondozási koordinátor", "gondozás"]],
      yourWords: (why: string) => `A szavaid: ${why}`,
      yours: "Egyetlen lista neked",
      yoursLede: "Elöl a legjobb találatok, és mindegyiknél látod, melyik szavad találta meg.",
    },
    map: {
      title: "Minden új állás, abban a percben, amikor megjelenik.",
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
    onReal: "Egy valódi állásnál a Jelentkezés megnyitja a LinkedInen, és ott jelentkezel az itt készült "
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
    title: ["Akiknek", "bevált."],
    stars: (of: number) => `${of} csillag az 5-ből`,
    score: (mean: ReactNode, count: number) => <><strong>{mean}</strong> az 5-ből, {count} értékelés alapján</>,
  },

  offer: {
    cards: {
      free: { name: NAMES.free, highlight: "", button: "Kezdd el ingyen",
              note: "Nem kell bankkártya. Bármikor válthatsz magasabb csomagra." },
      starter: { name: NAMES.starter, highlight: "Élethosszig rögzített ár", button: "Kezdd az Alappal",
                 note: "Bankkártya szükséges. Bármikor lemondható." },
      member: { name: NAMES.member, highlight: "Élethosszig rögzített ár", button: "Próbáld ki ingyen",
                note: "Bankkártya szükséges. A kipróbálás alatt díjmentesen lemondható." },
    },
    wait: (wait: string) => ({ text: `Új állások ${wait} késéssel`,
                               more: `Az új állás ${wait} késéssel kerül fel a listádra, miután megtaláltuk.` }),
    everything: (plan: "free" | "starter") => (plan === "free"
      ? { text: "Minden az Ingyenesből",
          more: "Az Ingyenes csomag minden kipipált eleme ebben a csomagban is benne van." }
      : { text: "Minden az Alapból",
          more: "Az Alap csomag minden kipipált eleme ebben a csomagban is benne van." }),
    lines: {
      now: { text: "Új állások azonnal",
             more: "Az új állás azonnal felkerül a listádra, amint megtaláltuk és feldolgoztuk, így az elsők "
               + "között jelentkezhetsz." },
      every_site: { text: "Minden állásoldal",
                    more: "Az összes általunk figyelt állásoldal állásai, a keresett szavaidhoz illesztve, egyetlen "
                      + "listában." },
      company_sites: { text: "Cégek saját állásai",
                       more: "Közvetlenül a cégek saját karrieroldalairól, az állásportálok mellett." },
      never_twice: { text: "Egy állás csak egyszer",
                     more: "A több oldalon is meghirdetett állást egyszer mutatjuk, és amelyiket kihagyod, vagy "
                       + "amelyikre jelentkezel, lekerül a listádról." },
      filters: { text: "Szűrés kedved szerint",
                 more: "Szűrj a megjelenés ideje, az oldal, az ország, a város és a távmunka szerint, és adj "
                   + "meg szavakat, amelyek elrejtik az őket tartalmazó állásokat." },
      save: { text: "Mentés későbbre",
              more: "Ments el egy állást, és a Mentett oldalon vár rád, amíg jelentkezel, vagy amíg el nem "
                + "távolítod." },
      track: { text: "Jelentkezések követése",
               more: "Minden állás, amelyre jelentkeztél, egy helyen, és jelölheted, meddig jutott: interjú, ajánlat, "
                 + "felvétel." },
      alerts: { text: "Állásértesítők",
                more: "Értesítés minden új állásról a listádon, így nem kell folyton ellenőrizned." },
      match_score: { text: "Illeszkedési pontszám",
                     more: "Minden állás 10-es skálán kap pontszámot aszerint, mennyire illik az önéletrajzodhoz, a "
                       + "motivációs leveledhez és a Rólad részhez." },
      match_filter: { text: "Szűrés pontszám szerint",
                      more: "Csak a hozzád legjobban illő állásokat mutatja: például a 10-ből legalább 7 "
                        + "pontosakat." },
      cvs: { text: "Önéletrajz állásonként",
             more: "Egy koppintással önéletrajz készül az adott álláshoz, a saját AI-fiókoddal." },
      covers: { text: "Egyedi motivációs levél",
                more: "Egy koppintással motivációs levél készül az adott álláshoz, a saját AI-fiókoddal." },
      ats_checks: { text: "Hivatalos ATS-ellenőrzés",
                    more: "Mielőtt megkapod, minden önéletrajzot és motivációs levelet úgy olvasunk vissza, ahogy "
                      + "egy pályázatkezelő rendszer (ATS) olvasná: az a szoftver, amellyel a cégek a "
                      + "jelentkezéseket rendezik." },
      add_job: { text: "Állás hozzáadása linkkel",
                 more: "Illeszd be egy máshol talált állás linkjét: felkerül a listádra, és ugyanúgy készülhet "
                   + "hozzá önéletrajz és motivációs levél, mint bármelyik másikhoz." },
      team_access: { text: "Csevegés a csapattal",
                     more: "Tagoknak szóló csevegés a Mahoraga fejlesztőivel: kérj segítséget, és mondd el, mit "
                       + "készítsünk legközelebb." },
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
