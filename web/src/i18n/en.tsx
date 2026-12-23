/** Every word the site says, in English: the language the others are checked against (`index.ts`). A section a
 * page, in the order a visitor meets them. An entry is a phrase, or a function where a number, a name or a link
 * goes inside it, so each language can put it where its own grammar wants it: no sentence is put together from
 * English pieces. Titles in parts are the parts the page lights differently. */
import type { ReactNode } from "react";

import type { Schema } from "../api";

type LineKey = Schema<"PlanLines">["gives"][number];
type Line = { text: string; more: string };
type PlanName = "free" | "starter" | "member";
/** A document the site makes, as a sentence names it. */
type Kind = "cv" | "cover";
const DOC: Record<Kind, string> = { cv: "CV", cover: "cover letter" };

/** "36 hours", "7 days": a wait as the pages say it. */
const span = (hours: number) => (hours < 48 || hours % 24 ? `${hours} hours` : `${hours / 24} days`);

/** "Posted": hours back, as the server's `since_hours` takes them. */
const POSTED: [string, number | null][] = [["Any time", null], ["Last 24 hours", 24], ["Last 3 days", 72],
                                           ["Last week", 168], ["Last 2 weeks", 336]];

export const en = {
  // What the server said, in this language: English is the server's own, so nothing here.
  said: {} as Record<string, string>,

  language: {
    label: "Language",
  },

  common: {
    loading: "Loading…",
    tryAgain: "Try again",
    wrong: "Something went wrong. Try again.",
    close: "Close",
    undo: "Undo",
    cancel: "Cancel",
    save: "Save",
    saving: "Saving…",
    sending: "Sending…",
    deleting: "Deleting…",
    saved: "Saved",
    remove: "Remove",
    and: " and ",
    span,
  },

  // A time ago, as short as a card has room for: "just now", "5m ago", then the date.
  time: {
    justNow: "just now",
    minutes: (n: number) => `${n}m ago`,
    hours: (n: number) => `${n}h ago`,
    days: (n: number) => `${n}d ago`,
    weeks: (n: number) => `${n}w ago`,
  },

  // The places, each its name and the short name a phone's bar has room for.
  places: {
    jobs: ["Jobs", "Jobs"], bookmarks: ["Saved", "Saved"], applied: ["Applied", "Applied"], map: ["Map", "Map"],
    words: ["My search", "Search"], documents: ["My documents", "Docs"], alerts: ["Notifications", "Notifications"],
    affiliate: ["Affiliate", "Affiliate"], admin: ["Admin", "Admin"], settings: ["Settings", "Settings"], help: ["Help and support", "Help"],
  } satisfies Record<string, [name: string, short: string]>,

  menu: {
    places: "Places",
    getApp: "Get the app",
    theme: "Theme",
    light: "Light",
    dark: "Dark",
    aboutNeedsMore: "About you needs more",
    addJob: "Add a job",
    account: "Account",
    signOutAsk: "Sign out?",
    stay: "Stay signed in",
    what: {
      documents: "Your CVs, letters and About you",
      words: "The words that find your jobs",
      notifications: "New jobs sent to your phone or Telegram",
      admin: "The site, its sources and its accounts",
      settings: "Your language, AI account, plan and password",
      affiliate: "Your link, who joined and what you've earned",
      help: "Quick answers, or write to a person",
      discord: "Talk with members and the team",
      app: "New jobs on your lock screen",
    } as Record<string, string>,
  },

  // A job's card, on Jobs, Saved, Applied and the landing page's phone.
  card: {
    movedToApplied: "Moved to Applied",
    skipped: "Skipped",
    label: { cv: "CV", cover: "Cover letter" },
    open: { cv: "Open your CV", cover: "Open your cover letter" },
    make: { cv: "Make my CV", cover: "Make my cover letter" },
    makeAgain: { cv: "Make my CV again", cover: "Make my cover letter again" },
    making: { cv: "Making your CV…", cover: "Making your cover letter…" },
    notKept: "Not kept: your storage is full.",
    makeRoom: "Make room",
    unsave: "Remove from Saved",
    save: "Save for later",
    savedTitle: "Saved",
    new: "New",
    yourWords: "Your words:",
    didYouApply: "Did you apply?",
    iApplied: "I applied",
    notYet: "Not yet",
    applyOn: (board: string) => `Apply on ${board}`,
    skip: "Skip",
    matchTitle: "How well this job fits your CV, cover letter and About you, from 1 to 10",
    matchLabel: (fit: number) => `Match score: ${fit} out of 10`,
    match: (fit: number) => `Match ${fit}/10`,
    // On a plan without match scores (owner, 2026-12-22: "we just don't post the number its just /10 instead").
    matchLocked: "Match ?/10",
    matchLockedLabel: "Match score, with a membership",
    remote: "Remote",
    posted: (age: string) => `Posted ${age}`,
    found: (age: string) => `Found ${age}`,
    gone: "This job is not in your list any more. You may have skipped it or applied, or it is too old.",
    // "€60–80k a year".
    salary: (min: number, max: number, currency: string, period: string) => {
      const symbol = { EUR: "€", USD: "$", GBP: "£" }[currency] ?? `${currency} `;
      const short = (value: number) => (value >= 10_000 ? `${Math.round(value / 1000)}k` : `${value}`);
      const range = max !== min ? `${short(min)}–${short(max)}` : short(min);
      return `${symbol}${range}${{ year: " a year", month: " a month", day: " a day", hour: " an hour" }[period] ?? ""}`;
    },
  },

  jobs: {
    posted: POSTED,
    orders: {
      best: ["Most of your words", "The jobs with the most of your words come first."],
      newest: ["Newest on the job site", "By the day the job site says it was posted."],
      arrived: ["Newest to your list", "By when the job reached your list here, even if the site posted it days ago."],
    } satisfies Record<string, [name: string, hint: string]>,
    fixIt: "Fix it in Notifications",
    fresh: (n: number) => `${n} new ${n === 1 ? "job" : "jobs"} · Show ${n === 1 ? "it" : "them"}`,
    finding: "Finding your jobs…",
    heading: (total: string, one: boolean, filtered: boolean) =>
      `${total} ${one ? "job matches" : "jobs match"} your ${filtered ? "search" : "keywords"}`,
    addJob: "+ Add a job",
    lede: "Jobs with your keywords from My search. Apply, save for later or skip.",
    search: "Search your jobs",
    postedLabel: "Posted",
    failed: "Your jobs did not load. Refresh the page to try again.",
    noneFiltered: "No jobs match these filters yet. A small town may have none for now, and new jobs come in all "
      + "day. Take a filter off, or try other keywords in My search.",
    clearFilters: "Clear filters",
    noneIn: (hours: number) => {
      const posted = (POSTED.find(([, each]) => each === hours)?.[0] ?? `Last ${span(hours)}`).toLowerCase();
      return `Nothing from the ${posted} matches your search yet. Choose a longer time under “Posted”, or try other `
        + "keywords in My search.";
    },
    addWords: "Open My search",
    none: "No jobs here yet. A small town may have few, and new jobs come in all day, so check back soon. Meanwhile, "
      + "check your keywords in My search: try other words and see which find more.",
    loadingMore: "Loading more…",
    showMore: "Show more jobs",
    onlyWith: "Only jobs with",
    howMany: "How many of your words a job needs",
    anyOne: "Any one of them",
    atLeast: (n: number) => `At least ${n}`,
    yourCv: "Your CV",
    noCvYet: "Only jobs you have no CV for yet",
    sortBy: "Sort by",
    chipWords: (n: number) => `${n}+ of your words`,
    chipNoCv: "No CV yet",
  },

  // The map of the jobs, on its page and the landing page.
  map: {
    live: "Live",
    jobs: "jobs",
    searching: "searching…",
    justFound: "Just found",
    find: "Find jobs on the map",
    // The phone's drawer of jobs over the map, its handle: up to the jobs, down to the whole map.
    showJobs: "Show the jobs",
    showMap: "Show the map",
    search: "Job title or town",
    // The towns what is typed can be, under the search: each with its country and how many jobs it has now.
    towns: "Towns",
    townJobs: (n: number, shown: string) => (n === 1 ? "1 job" : `${shown} jobs`),
    whereOnMap: "Where on the map",
    world: "World",
    theWorld: "The world",
    // What a tap on the map does from here, under the place's name.
    hints: { world: "Tap a continent to see its jobs.", continent: "Tap a country to see its jobs.",
             country: "Tap the sea to go back out." },
    pickContinent: "Pick a continent",
    pickCountry: "Pick a country",
    // A country's first division: a county of Hungary, a state of Germany, a region of France.
    pickRegion: "Pick a region",
    pickTown: "Pick a town",
    // The map's filters: none on is every job coming in.
    whereHint: "Tap the map to pick a continent, then a country.",
    scoreHint: "How well a job fits your CV. Only jobs on your Jobs list have one.",
    mine: "Any of my words",
    mineHint: "The words from My search.",
    mineChip: "My words",
    waiting: (n: string) => `${n} newer jobs here are for members now.`,
    noneFor: (q: string) => `No "${q}" jobs here yet.`,
    none: "No jobs here yet.",
    // On the board, in capitals: "1,204 JOBS".
    jobsHere: (n: string) => `${n} JOBS`,
    // The made-up stages a new job runs along before it is plotted (`Pipeline.tsx`).
    stages: ["Intercept", "Decrypt", "Verify", "Geolocate", "Plot"] as [string, string, string, string, string],
    places: "Places",
    outlines: "Outlines",
  },

  // The membership: the way up, where it stands, Stripe's checkout, and the pages a plan is chosen and paid on.
  membership: {
    moveUp: "Move up to Member",
    become: "Become a member",
    waiting: (n: string, hours: number) => <><b>{n}</b> new {n === "1" ? "job" : "jobs"} in the last {span(hours)}</>,
    unlock: "Unlock",
    notNow: "Not now",
    tryFree: (days: number) => `Try ${days} ${days === 1 ? "day" : "days"} free`,
    // What a locked thing is, when it is tapped: its name over the pop-up, and what it does in a line.
    locked: {
      alerts: ["Notifications", "New jobs sent to your phone or Telegram the moment they're found."],
      match_scores: ["Match scores", "How well each job fits you, out of 10, on every job and as a filter."],
      cvs: ["A CV for each job", "A CV made for each job, from your own CV."],
      covers: ["Cover letters", "A cover letter made for each job, from your own CV and About you."],
      add_job: ["Add a job", "Bring in a job you found anywhere else, and make its CV and letter here."],
    } satisfies Record<string, [title: string, line: string]>,
    givenByTeam: "A membership, given by the team.",
    givenOnHold: "A membership, given by the team. Your own is on hold meanwhile, and nothing is charged for it.",
    trial: (starter: boolean): string => (starter ? "Starter, free trial" : "Free trial"),
    active: (starter: boolean): string => (starter ? "Starter, active" : "Active"),
    wontRenew: (name: string, date: string) => `${name} until ${date}. It won't renew.`,
    // A plan, until a day, and what comes after it: the price, or the plan a switch booked leads to.
    until: (name: string, date: string | null, then: string | null) =>
      `${name}${date ? ` until ${date}` : ""}.${then ? ` Then ${then}.` : ""}`,
    activeNext: (name: string, next: string | null) => `${name}.${next ? ` Next payment on ${next}.` : ""}`,
    pastDue: "Your last payment didn't go through, so your account is on the free plan until it does.",
    paused: "Paused, so your account is on the free plan.",
    ended: (date: string | null) => `${date ? `Ended on ${date}` : "Ended"}. Your account is on the free plan.`,
    admin: "Open to you as an admin.",
    free: "The free plan.",
    // "€9.99 a month", "€25 every 3 months".
    price: (amount: string, interval: string, count: number) =>
      `${amount} ${count === 1 ? `a ${interval}` : `every ${count} ${interval}s`}`,
    stripeFailed: "Stripe's checkout didn't load. Check your connection and reload the page.",
    openingCheckout: "Opening Stripe's secure checkout…",
    cardTitle: "Your membership",
    lastPayment: (amount: string, date: string) => `Last payment: ${amount} on ${date}.`,
    openingStripe: "Opening Stripe…",
    invoices: "Your invoices",
    manage: "Manage membership",
    backToPlans: "← Back to the plans",
    back: "← Back",
    startStarter: "Start with Starter",
    startMembership: "Start your membership",
    afterDaysFree: (days: number) => `, after ${days} days free`,
    cardKept: "Stripe keeps your card, and nothing is taken until the free days end.",
    paidSecurely: "Paid securely through Stripe. Cancel any time.",
    notSetUpPickFree: "Payments aren't set up yet. Pick Free for now.",
    notSetUp: "Payments aren't set up yet. Try again later.",
    choose: "Choose your plan",
    chooseLede: "Start free, or get every job first. You can change it any time.",
    plansFailed: "The plans didn't load. Reload the page.",
    changePlan: "Change my plan",
    // At Stripe's confirm screen for that one change (`openPortal`).
    switchTo: { member: "Switch to Member", starter: "Switch to Starter" },
    // Under the plan picked, before the tap: a dearer one is paid in full that day (Terms 8.8).
    switchNow: (amount: string) => `You pay ${amount} today, and a new month starts today. The days left on your plan `
      + "now aren't taken off.",
    // A switch to Starter booked for the end of the month, called off.
    stay: "Stay on Member",
    cancel: "Cancel membership",
    youreMember: "You're a member",
    youreOnStarter: "You're on Starter",
    // Where the plan just bought has brought the jobs a free account was still waiting for.
    joined: (n: string) => `${n} new ${n === "1" ? "job" : "jobs"} just joined your list`,
    seeJobs: "See my jobs",
    paymentFailed: "Your last payment didn't go through",
    pausedTitle: "Your membership is paused",
    settleAt: (owed: boolean) => `${owed ? "Pay it at Stripe" : "Resume it at Stripe"}, and everything opens again.`,
    payNow: "Pay now",
    resume: "Resume",
    plan: "Plan",
  },

  // The Affiliate page: for the accounts an admin made affiliates.
  affiliate: {
    title: "Your affiliate link",
    lede: "Share it. When somebody joins with it and pays, you earn a share of each payment.",
    terms: "The Affiliate Terms",
    none: "Your link isn't made yet. We'll make it once we've agreed your share with you.",
    failed: "Your links didn't load. Reload the page.",
    copy: "Copy link",
    copied: "Copied",
    code: (code: string) => `Or they type ${code} when they pay.`,
    takesOff: (percent: number, duration: string, months: number | null) => `They get ${percent}% off ${
      duration === "repeating" ? `for ${months} ${months === 1 ? "month" : "months"}`
        : duration === "once" ? "their first payment" : "every payment"}.`,
    earns: (percent: number, months: number) => `You earn ${percent}% of what they pay${
      months ? `, for ${months} ${months === 1 ? "month" : "months"}` : ", for as long as they pay"}.`,
    ended: "This one has ended. You still earn on the people it brought.",
    joined: "Signed up",
    started: "Started a plan",
    earnings: "What you've earned",
    month: "Month",
    reading: "Adding up the month…",
    statementFailed: "The month didn't load. Reload the page.",
    nothing: "No payments in this month.",
    payments: "Payments that count",
    paid: "What they came to, after tax",
    earned: "You earned",
    waiting: "Still waiting",
    many: (n: number) => `${n} ${n === 1 ? "payment" : "payments"}`,
    undone: "Refunded",
    waits: (days: number, date: string) => `A payment counts once ${days} days have passed without a refund, so this `
      + `month is final on ${date}.`,
    final: (date: string) => `This month is final. We pay you by ${date}.`,
    sent: (amount: string, date: string) => `We paid you ${amount} on ${date}.`,
  },

  // Signing in and up, the emailed links, and the new password.
  auth: {
    checkEmail: "Check your email",
    signupSent: (email: ReactNode) => <>If <strong>{email}</strong> can be registered, a confirmation link is on its way.
      Open it and you land back here, signed up, to choose your plan.</>,
    nothingArriving: "Nothing arriving? Check spam, or have a fresh link sent.",
    signIn: "Sign in",
    createYourAccount: "Create your account",
    email: "Email",
    password: "Password",
    // Each legal page a link, opened beside the form (`page`).
    agree: (page: (name: "terms" | "privacy" | "cookies" | "data", label: string) => ReactNode) => <>
      I agree to the {page("terms", "Terms")}, including the limits on our liability, and I have read the{" "}
      {page("privacy", "Privacy")}, {page("cookies", "Cookie")} and {page("data", "Data Use")} policies.</>,
    working: "Working…",
    createAccount: "Create account",
    // Come by an affiliate's link (`/?code=ANNA20`).
    withCode: (code: string) => <>Your code is <strong>{code}</strong>. We save it with your account and use it at your
      first payment, if it still works.</>,
    newHere: "New here? ",
    haveAccount: "Already have an account? ",
    createAnAccount: "Create an account",
    signInInstead: "Sign in instead",
    forgot: "Forgot your password?",
    tickBox: "Tick the box to agree to the Terms.",
    termsFailed: "Our terms didn't load. Reload the page and try again.",
    resent: "Sent. The newest link is the one that works.",
    sending: "Sending…",
    sendNewLink: "Send me a new link",
    missingToken: "That link is missing its token. Try the one in your email again.",
    linkFailed: "That link did not work.",
    linkFailedTitle: "That link did not work",
    confirming: "Confirming…",
    checkingLink: "Checking your link.",
    alreadyConfirmed: "Already confirmed your email? ",
    resetSent: (email: ReactNode) => <>If <strong>{email}</strong> has an account, a reset link is on its way. It works
      once and expires in an hour, the newest one is the one that counts.</>,
    resetTitle: "Reset your password",
    resetLede: "Tell us the address you signed up with and we send a reset link.",
    sendResetLink: "Send reset link",
    remembered: (link: ReactNode) => <>Remembered it? {link}.</>,
    newPassword: "New password",
    passwordReset: "Password reset",
    signedOutEverywhere: "Every device is signed out. Sign in with the new password.",
    chooseNew: "Choose a new password",
    setting: "Setting…",
    setPassword: "Set password",
    linkExpired: (link: ReactNode) => <>Link expired? {link}.</>,
    requestAnother: "Request another",
    atLeast: "At least 9 characters.",
    confirm: (label: string) => `Confirm ${label.toLowerCase()}`,
    notSame: "The two passwords aren't the same.",
  },

  // Setting up: the CV, then the search read from it.
  setup: {
    steps: { documents: "Your CV", review: "Your search" },
    title: "Set up your profile",
    upload: "Upload your CV",
    uploadLede: "We gather new jobs from many job sites into one list for you. Your CV tells us which ones: we "
      + "read it and set up your search from it.",
    next: "Next",
    backToCv: "← Your CV",
    right: "Is this right?",
    rightLede: "We filled this in from your CV. It decides which jobs you see. Fix anything wrong, then see your "
      + "jobs. You can change it any time in My search.",
  },

  // The four legal pages, which are in English alone until a legal translator has done them (owner's call).
  legal: {
    names: { terms: "Terms", privacy: "Privacy", cookies: "Cookies", data: "Data use" },
    back: "← Back",
    failed: "This page can't be loaded right now. Check your connection and try again.",
    // Said above the English text in another language; nothing in English.
    englishOnly: "",
  },

  // The site as a whole: when the server cannot be reached, and the shared parts of every page.
  app: {
    serverAnswered: (status: number) => `The server answered ${status}.`,
    noConnection: "No connection to the server.",
    cantReach: "Mahoraga can't be reached right now.",
    checkBrowser: "The site needs to check this browser first. Reload the page, then try again.",
    wentWrong: (status: number) => `Something went wrong (error ${status}). Reload the page and try again.`,
    notSaved: "Not saved. Check your connection and change it again.",
    switchTo: (dark: boolean) => `Switch to ${dark ? "dark" : "light"} mode`,
    noThanks: (term: string) => `No thanks: ${term}`,
    typeWord: "Type a word",
    removeWord: (word: string) => `Remove ${word}`,
    longWords: (words: string) => `Long phrases find fewer jobs: ${words}. One or two words work best.`,
    suggestedHide: "Suggested: tap one to hide those jobs",
    suggestedAdd: "Suggested: tap one to add it",
    addTo: (label: string) => `Add to: ${label}`,
    tooShort: (n: number) => `A keyword needs at least ${n} letters.`,
    tooLong: (n: number) => `A keyword can have ${n} letters at most. Try a shorter one.`,
    tooMany: (n: number) => `You have ${n} keywords here, the most you can have. Take one off to add another.`,
    add: "+ Add",
    typeToFind: "Type to find one",
    tips: "Tips",
    matching: "Matches: tap one to add it",
    mostPicked: (most: number) => `That is the most you can pick: ${most}.`,
    readingFile: "Reading your file…",
    dropHint: "or drop it here · PDF, Word or a text file",
    joinDiscord: "Join our Discord",
    loadingJob: "Loading the whole job…",
    noText: "The board did not give this job's text. Open it to read it there.",
  },

  saved: {
    title: "Saved",
    count: (n: number) => `${n} saved ${n === 1 ? "job" : "jobs"}`,
    match: (n: number) => `${n} saved ${n === 1 ? "job matches" : "jobs match"} your search`,
    none: "No saved jobs yet",
    lede: "Tap “Save for later” on a job to keep it here.",
    search: "Search saved jobs",
    noneMatch: "None of your saved jobs match.",
    failed: "Your saved jobs did not load. Refresh the page to try again.",
  },

  // Applied: the applications, where each stands, and the calendar of the days applied.
  applied: {
    steps: { applied: "Applied", interview: "Interview", offer: "Offer", hired: "Got the job" },
    next: { applied: "I got an interview", interview: "I got an offer", offer: "I got the job" },
    standings: { applied: "No answer yet", interview: "Interview", offer: "Offer", hired: "Got the job",
                 rejected: "Not this time" },
    appliedOn: (date: string) => `Applied on ${date}`,
    applications: (n: number) => `${n} ${n === 1 ? "application" : "applications"}`,
    loading: "Your applications…",
    someOf: (shown: number, total: number) => `${shown} of your ${total} ${total === 1 ? "application" : "applications"}`,
    appliedTo: (n: number) => `You applied to ${n} ${n === 1 ? "job" : "jobs"}`,
    failed: "Your applications did not load. Refresh the page to try again.",
    lede: "Jobs you marked “I applied”. Tap the next step when you hear back.",
    emptyLede: "When you have applied to a job, tap “I applied” on it, and it is kept here.",
    seeJobs: "See your jobs",
    search: "Search applications",
    show: (n: number) => `Show ${n} ${n === 1 ? "application" : "applications"}`,
    whereItStands: "Where it stands",
    stepsHint: "Show only the applications at the steps you tap.",
    noneMatch: "None of your applications match.",
    weekdays: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    calendar: "Calendar",
    inMonth: (month: string) => `Your applications in ${month}`,
    monthBefore: "The month before",
    monthAfter: "The month after",
    onDay: (date: string, n: number) => `${date}: ${n ? `${n} ${n === 1 ? "application" : "applications"}` : "none"}`,
    sums: ["Applications", "Days applied", "Days in a row"],
    appliedAgo: (age: string) => `Applied ${age}`,
    openJob: "Open the job",
    didNotApply: "I did not apply",
    takeOffTitle: "Take this off Applied?",
    leaves: (title: ReactNode) => <><strong>{title}</strong> leaves Applied, and can show in your jobs again.</>,
    takeOff: "Take it off",
    keep: "Keep it",
    track: "Where this application stands",
    notThisTime: "Not this time",
    notThisTimeHint: "Not this time: a no, or no answer",
    ended: "Ended",
    undoStep: "Undo the last step",
  },

  // My documents: what was made, the files it is made from, About you, the name and links.
  documents: {
    title: "My documents",
    lede: "Your CV, the details we write from, and every CV and cover letter we have made for your jobs.",
    madeForYou: "CVs and cover letters",
    yourDetails: "What we write them from",
    detailsLede: "Your own CV, your name and links, and more about you. Every CV and cover letter we make is "
      + "written from these, so keep them up to date.",
    looks: "How your CVs and cover letters look",
    foundWords: (n: number) => `We found ${n} new word${n === 1 ? "" : "s"} for you.`,
    seeInSearch: "See them in My search",
    // How old a kept document may be and still be shown, in days.
    ages: [["Made any time", null], ["Made over a week ago", 7], ["Made over a month ago", 30],
           ["Made over 3 months ago", 90]] as [string, number | null][],
    keptHere: "Tap “Make my CV” or “Make my cover letter” on a job, and the new one is kept here. Open it to read "
      + "or change it, or download it as a PDF. We keep the newest of each for every job.",
    storageUsed: "Storage used",
    used: (used: string, of: string, full: boolean) =>
      `${used} of ${of} used${full ? " — full: new ones are not kept until you delete some" : ""}`,
    needMembership: "Cover letters for each job come with Starter, and CVs with the membership.",
    noneYet: (makes: boolean) => `None yet.${makes ? " Make one under a job, and it is kept here." : ""}`,
    showAll: (n: number) => `Show all ${n}`,
    searchMade: "Search by job or company",
    searchLabel: "Search your documents",
    made: "Made",
    noneMatch: "None of yours match.",
    goneJob: "A job no longer listed",
    // One made document's buttons, each named after it for a screen reader: "Edit CV: Nurse".
    editDoc: (name: string) => `Edit ${name}`,
    deleteDoc: (name: string) => `Delete ${name}`,
    download: "Download",
    delete: "Delete",
    deleting: "Deleting…",
    keep: "Keep",
    // Deleting the ones shown: one, all of them, or some.
    deleteShown: (n: number, all: boolean) => `Delete ${n === 1 ? "this one" : all ? `all ${n}` : `these ${n}`}`,
    deleteShownTitle: (n: number, all: boolean) => `Delete ${n === 1 ? "this one" : all ? `all ${n}` : `these ${n}`}?`,
    goneForGood: "Gone for good. You can make any of them again from its job.",
    kinds: { cv: "CV", cover_letter: "Cover letter" } as Record<string, string>,
    otherFile: "Other file",
    uploadedAgo: (age: string) => `Uploaded ${age}`,
    charsRead: (n: string) => `${n} characters read`,
    everyFile: "We write from every file that is switched on. Switch one off to keep it without using it.",
    uploaded: "Uploaded",
    useFile: (name: string) => `Use ${name}`,
    inUse: "In use",
    notUsed: "Not used",
    downloadFile: (name: string) => `Download ${name}`,
    removeFile: (name: string) => `Remove ${name}`,
    whatFile: "What is this file?",
    isIt: (name: string) => <><strong>{name}</strong>: is it your CV or a cover letter?</>,
    myCv: "My CV",
    aCover: "A cover letter",
    uploadCover: "Upload a cover letter",
    uploadCv: "Upload your CV",
    uploadFile: "Upload a file",
    removeTitle: (name: string) => `Remove ${name}?`,
    removeBody: "It is deleted from your documents. Upload it again to use it again.",
    removeIt: "Remove it",
    aboutYou: "About you",
    words: (n: number) => `${n.toLocaleString()} ${n === 1 ? "word" : "words"}`,
    over: (count: string, most: string) => `${count}. The most is ${most}, so make it a little shorter to save it.`,
    enough: (count: string, most: string) => `${count}. That is enough to work with. You can write up to ${most}.`,
    short: (count: string, enough: number) => `${count}. Write more than ${enough}.`,
    empty: (enough: number) => `Write more than ${enough} words.`,
    yourName: "Your name",
    nameHint: "On top of every CV we make.",
    yourLinks: "Your links",
    linksHint: "LinkedIn, a portfolio or your own site. Optional.",
    linksPlaceholder: "linkedin.com/in/you",
    notSavedName: "Not saved yet: type your name.",
  },

  // Alerts: the page, an alert's form and card, and where an alert sends.
  // Your AI accounts: what writes the CVs and cover letters.
  // Help and support: the quick answers, and the ways to a person.
  // Discord: link the account, then join the server.
  // The app on a phone's home screen: why, and how, as the phone names its own buttons.
  // A CV or cover letter being made for a job, and what it needs first.
  // How the CVs and cover letters look: the look of each, and the one colour of both.
  // The bell, and the note it pins while About you says too little.
  // Add a job: one found anywhere, by its link.
  addJob: {
    back: "← Your jobs",
    title: "Found a job somewhere else?",
    lede: "Paste its link here. We show it if we have it, or read it from its page and add it.",
    link: "The job's link",
    reading: "Reading the job…",
    find: "Find this job",
    forMembers: "Adding a job by its link comes with a membership.",
    added: "Jobs you added",
    failed: "The jobs you added did not load. Refresh the page to try again.",
    openPage: "Open its page",
    known: "We already have this job. Here it is.",
    typed: "Saved for you. Only you can see it, and it is ready for your CV.",
    read: "Added. Here it is, ready for your CV.",
    closed: "This job is not taking applications any more.",
    nothing: "We could not read that page. Copy the job from it into the boxes below.",
    part: "We could only read part of it. Check it, fill in what is missing, and save it.",
    jobTitle: "Job title",
    company: "Company",
    where: "Where",
    whereHint: "A city or a country, or Remote.",
    what: "What the job is",
    whatHint: "Paste the whole description from the job's page.",
    save: "Save this job",
  },

  bell: {
    // What the server tells a person, by its event (`libs.notify`), where this language words it: English is the
    // server's own. A body left out is the server's, through `said`.
    events: {} as Record<string, [title: string, body?: string]>,
    // "Updates" (owner, 2026-12-23: "rename the bell inbox to Updates"), so it is not taken for the Notifications
    // page beside it.
    label: "Updates",
    unread: (n: number) => `${n} unread updates`,
    markAll: "Mark all as read",
    deleteAll: "Delete all updates",
    deleteAllShort: "Delete all",
    writeNow: "Write it now",
    empty: "Nothing yet. Anything worth knowing about your account lands here.",
    dismissOne: (title: string) => `Dismiss: ${title}`,
    dismiss: "Dismiss",
  },

  about: {
    uses: { scores: "score every job for you", find: "find more jobs that fit you",
            write: "write your CVs and cover letters", letters: "write your cover letters" },
    why: (uses: string, enough: number) => `We use it to ${uses}. Give us more than ${enough} words of detail.`,
    context: (uses: string) =>
      `What you write here is the context we use to ${uses}. The more you write, the better.`,
    // What made CVs and letters better when a person said more (the bench, 2026-12-20), and the quick way to say
    // it: a question for an AI they already use, which asks them what it does not know (owner, 2026-12-21).
    helps: "What helps most",
    kinds: [
      "What you did outside a job: projects, volunteering, side work, competitions.",
      "How you did your work, and what changed because of it. Numbers help.",
      "What you have not done yet or only tried, so we never say you have.",
    ],
    quick: "The quick way",
    quickHow: "Ask an AI you already use, like ChatGPT or Claude, to write it with you. Copy our question, paste it "
      + "there, then paste its answer here.",
    copy: "Copy the question",
    copied: "Copied",
    ask: "I'm filling in the \"About you\" part of a job site. It writes my CVs and cover letters from it. Help me "
      + "write it. Use what you already know about me, and ask me questions one at a time until you have:\n"
      + "- every job I've had: what I did, how I did it and what changed because of it, with numbers where I know "
      + "them\n"
      + "- what I've done outside my jobs: projects, volunteering, side work, competitions\n"
      + "- my education, certificates, the tools I use and the languages I speak\n"
      + "- the job I want next, and why\n"
      + "- anything I haven't done yet or have only tried\n"
      + "Then write it all in the first person, in plain sentences. Only write what I've told you or what you know "
      + "is true. Leave out my address and phone number.",
    check: "Read its answer before you paste it. We write your CVs from it, so take out anything that is not true.",
    addMore: "Add more about yourself",
    written: (n: number, why: string) => `You have written ${n} ${n === 1 ? "word" : "words"}. ${why}`,
    tellUs: "Tell us about yourself",
  },

  looks: {
    what: { cv: "Your CVs", cover: "Your cover letters" },
    change: { cv: "Change how your CVs look", cover: "Change how your cover letters look" },
    pick: { cv: "Pick how your CVs look", cover: "Pick how your cover letters look" },
    now: (kind: Kind, look: string) => `Your ${kind === "cv" ? "CVs" : "cover letters"} will now look like ${look}.`,
    intro: "Every CV and cover letter we make for you is made in the looks and the colour you pick.",
    own: "Each look's own",
    colour: (name: ReactNode) => <>Colour: <strong>{name}</strong></>,
    // The colours by the server's id (`libs.templates.COLOURS`), where this language words them.
    colours: {} as Record<string, string>,
    tapOne: "Tap one to use it. Every one is easy to read, for people and for the software job sites use.",
  },

  // A photo on CVs, which stays on the person's device (`photo.tsx`; owner, 2026-12-10: "notify the user that we do
  // not store the image which means they need to have the image on the device they are using the app from").
  photo: {
    onCvs: "Put my photo on my CVs",
    // Onboarding's, under the CV, where there is no switch: a photo added is on their CVs.
    offer: "A photo on your CVs, if you want one",
    why: "Employers in some countries, like Hungary and Germany, expect a photo on a CV.",
    choose: "Choose a photo",
    change: "Change photo",
    remove: "Remove photo",
    yours: "Your photo",
    onlyHere: "We never keep your photo. It stays on this phone or computer only, so add it on each one you use. "
      + "Signing out removes it.",
    fromNow: "CVs you make from now on have room for your photo.",
    notHere: "Your photo is not on this phone or computer, so this CV downloads without it.",
    notAPicture: "We could not open that picture. Try a JPG or PNG photo.",
    notKept: "This browser could not keep your photo. If this is a private window, try a normal one.",
  },

  build: {
    ready: (kind: Kind, title?: string | null) => `Your ${DOC[kind]} for ${title ?? "this job"} is ready.`,
    failed: (kind: Kind, title?: string | null) => `We could not make your ${DOC[kind]} for ${title ?? "this job"}.`,
    notStarted: (kind: Kind) => `We could not start your ${DOC[kind]}. Tap Make again.`,
    today: "That is all the documents you can make today. You can make more tomorrow.",
    paused: "Making documents is paused for a moment. Try again soon.",
    didNotWork: "That did not work. Try again.",
    notThisTime: "We could not make it this time. Try again.",
    deleted: "It was deleted. Make it again.",
    linkFirst: "Link your AI account first",
    linkFirstBody: (kind: Kind) => `Your ${DOC[kind]} is written by an AI account you already have. Link it once, `
      + "and it starts.",
    uploadFirst: (cv: boolean): string => (cv ? "Upload your CV first" : "Upload a cover letter first"),
    writtenFrom: (cv: boolean): string => (cv ? "Each CV we make is written from yours."
      : "Your cover letters are written from one you wrote before."),
    making: (kind: Kind, title: ReactNode) => <>Making your {DOC[kind]} for <strong>{title ?? "a job"}</strong>…</>,
    view: "View",
  },

  // A made CV or cover letter, opened over the page: seen, changed, saved and downloaded (`docview.tsx`).
  docview: {
    edit: "Edit",
    pages: (n: number) => `${n} ${n === 1 ? "page" : "pages"}`,
    // On a phone, over the page: the whole page is too small to read there.
    tapToRead: "Tap the page to read it bigger.",
    tapForPage: "Tap it again to see the whole page.",
    bigger: "Shown bigger to type in. Saved, it looks as it did.",
    // Beside the buttons while it is changed, where there is a keyboard and the whole page.
    typeHere: "Click on the page and type.",
    // In the page's margin, where the one before it ends.
    page: (n: number) => `Page ${n}`,
    madeBefore: "This one was made before documents could be opened here. Download it, or make it again from its job.",
    notOpened: "We could not open it. Try again, or make it again from its job.",
    saveTitle: "Save your changes?",
    saveBody: (kind: Kind) => `Your ${DOC[kind]} is kept the way you changed it, and that is the one you download.`,
    dontSave: "Don't save",
    keepEditing: "Keep editing",
    saved: (pages: number | null, changed: boolean) =>
      `Saved.${changed && pages ? ` It is now ${pages} ${pages === 1 ? "page" : "pages"}.` : ""}`,
    notSaved: "We could not save it. Try again.",
  },

  install: {
    added: "Mahoraga is on your home screen. Open it from there.",
    title: "Get the Mahoraga app",
    lede: "It sits on your home screen like any other app. Nothing to download from a store.",
    lockScreen: "Notifications on your lock screen",
    lockScreenMore: (apple: boolean) => `Know the moment a job you want is posted.${apple
      ? " On an iPhone, they only arrive through the app." : ""}`,
    oneTap: "One tap to your jobs",
    oneTapMore: "Straight from your home screen, no address to type.",
    full: "Full screen",
    fullMore: "It opens on the whole screen, with no browser bars.",
    how: "How to add it",
    gotIt: "Got it",
    apple: [
      ["Tap Share", " The square with an arrow, in your browser's bar or under ⋯."],
      ["Tap Add to Home Screen", " Scroll down the list if it is not there."],
      ["Open Mahoraga from your home screen", " Sign in once there, and that is it."],
    ] as [step: string, hint: string][],
    other: [
      ["Tap your browser's menu", " The ⋮ at the top or the foot of the screen."],
      ["Tap Install app, or Add to Home screen", ""],
      ["Open Mahoraga from your home screen", ""],
    ] as [step: string, hint: string][],
  },

  discord: {
    back: {
      linked: "Your Discord is linked. Join the server, and your plan's role is there.",
      cancelled: "Your Discord wasn't linked.",
      failed: "Your Discord didn't link. Try again in a minute.",
    } as Record<string, string>,
    why: "Get help with your applications, talk with other people looking for work, and tell the people who build "
      + "Mahoraga what you want next.",
    linkedAs: (name: string) => `Linked as ${name}`,
    link: "Link your Discord",
    roleWaiting: "Your plan's role is ready in the server.",
    unlink: "Unlink",
    soItKnows: "So the server knows your plan and gives you its role.",
    linkMine: "Link my Discord",
    join: "Join the server",
    hello: "Then come and say hello.",
  },

  help: {
    title: "Help and support",
    lede: "The quick answers first. If yours is not here, write to us and a person replies.",
    // The questions people ask first, first: the rest behind "Show all" (`help.tsx`'s `FIRST`). Each answer says
    // only what the site does: a plan's gifts are `libs.membership.PLANS`, and nobody applies through the site
    // (owner, 2026-11-06).
    answers: [
      ["Why is my Jobs page empty?",
       "Your Jobs page shows the jobs that have one of your green words, in the countries and languages you picked "
       + "in My search. If there are few or none, add more words or more countries. On Free and Starter, only some new jobs "
       + "reach you at once and the rest later, so your page fills up more slowly."],
      ["How are my jobs chosen?",
       "A job shows up when one of your green words is in it, and none of your red words is in its title or "
       + "company. It also has to be in a place, language and way of working you picked. You can change all of them "
       + "in My search."],
      ["Can I apply to jobs here?",
       "No, you apply on the job's own site, and we make that quick. Tap “Apply on …” under the job: it opens on "
       + "the site it was posted on, and you apply there. Then tap “I applied”."],
      ["How do I make a CV or a cover letter?",
       "Cover letters come with Starter, and CVs with the membership. Link your own AI account in Settings: sign "
       + "in to Claude or "
       + "ChatGPT, or add an API key. Upload your CV in My documents, and a cover letter for cover letters. Then tap "
       + "“Make my CV” or “Make my cover letter” under any job. It is written with that account and downloads as a "
       + "PDF. If something is missing, the button tells you what."],
      ["How do I get new jobs on my phone?",
       "Notifications come with a paid plan. On the Notifications page, set one up for the words, companies or "
       + "places you want, then allow them on this phone or connect Telegram. Both are optional, and your Jobs page "
       + "fills up either way. On a phone, tap “Get the app” first: on an iPhone, notifications only arrive through "
       + "the app."],
      ["Will you email me new jobs?",
       "Yes, on every plan. Each morning we send one short email with the new jobs on your Jobs page, and none on "
       + "days with nothing new. To stop it, tap “Stop these emails” at the bottom of the email, or switch it off in "
       + "Settings. You can switch it back on there any time."],
      ["What do I get on each plan?",
       "Free shows you some of the new jobs for your words as they're posted, and every one a few days later. "
       + "Starter shows you more of them at once and the rest sooner, with notifications and a cover letter for "
       + "each job. Member shows you every new job the moment it's posted, with a match score on each and a CV "
       + "made for each job. The plans page says how many and how soon."],
      ["How do I cancel my membership?",
       "Go to Settings and tap “Manage membership”. Stripe, who takes the payments, opens, and you cancel there. "
       + "You keep your membership until the end of the time you paid for, and you are not charged again."],
      ["Do I need my own AI account?",
       "Only for CVs and cover letters. They are written by your own Claude or ChatGPT account: link it in Settings, "
       + "by signing in or with an API key. Each one uses a little of that account, as if you had asked it "
       + "yourself. Everything else works without one."],
      ["How do I save a job for later?",
       "Tap the bookmark at the top of the job. It is kept in Saved, in the menu. Tap the bookmark again to take it "
       + "out."],
      ["How do I stop seeing a job?",
       "Tap “Skip”. It leaves your Jobs page and does not come back, even after a refresh. Tapped it by mistake? Tap "
       + "“Undo” on the line it leaves behind."],
      ["Where are the jobs I applied to?",
       "Tap “I applied” on a job. It leaves your Jobs page and is kept in Applied, even after it stops matching "
       + "your search."],
      ["Why did a job disappear?",
       "A job leaves your Jobs page when the site that posted it takes it down, when it gets old, or when it no "
       + "longer matches your search. A job you skipped is gone for good, and a job you applied to moves to "
       + "Applied."],
      ["Where do the jobs come from?",
       "From LinkedIn, job boards and companies' own career pages, which we read again and again all day. Each job "
       + "links to the site it came from, and you apply there."],
      ["How do I use the map?",
       "The map shows every job coming in, where it is. Tap a continent to see its jobs, then a country. Tap the "
       + "sea to go back out. Filters keeps only the jobs with your words, or remote jobs."],
      ["What is the match score?",
       "A number out of 10 on each job: how well it fits the CV you uploaded. It comes with the membership, once "
       + "your CV is in My documents. Filters on your Jobs page can hide the jobs under a score."],
      ["How do I change the language?",
       "Go to Settings and pick one from the list. The front page has the same list at the top."],
      ["I forgot my password.",
       "Sign out, then tap “Forgot your password?” on the sign-in page. We email you a link to set a new one."],
      ["How do I delete my account?",
       "Go to Settings, tap “Delete my account” and type your password. Your documents, words and keys are erased. "
       + "Your membership ends at once and is not charged again. This cannot be undone."],
    ] as [question: string, answer: string][],
    quick: "Quick answers",
    all: (n: number) => `Show all ${n} questions`,
    fewer: "Show fewer questions",
    smallPrint: "The small print",
    team: "Talk to the team",
    teamLede: "Your members' chat with the people who build Mahoraga.",
    openChat: "Open the members' chat",
    discord: "Join us on Discord",
    writeAnother: "Write another",
    write: "Write to us",
    writeLede: "A person reads every message and replies by email.",
    subject: "Subject",
    subjectHint: "A few words about what it is.",
    message: "Message",
    messageHint: "What you were trying to do, and what happened. Please leave out passwords and keys.",
    send: "Send message",
    ownApp: (email: string) => `Prefer your own email app? Write to ${email}.`,
    emailUs: "Email us",
  },

  ai: {
    who: { claude_login: "With a Claude Pro or Max plan", codex_login: "With your ChatGPT plan" },
    keys: {
      claude_api: ["Claude API key", "From console.anthropic.com, with credit on it."],
      openai_api: ["OpenAI API key", "From platform.openai.com."],
    } satisfies Record<string, [name: string, hint: string]>,
    // A plan's windows, by the server's id; one not here is said as the server names it.
    windows: { five_hour: "5-hour limit", seven_day: "Weekly limit" } as Record<string, string>,
    used: (tokens: string, account: string) => `It used ${tokens} tokens of your ${account}.`,
    limitsLater: "Your plan's limits show here after your next CV or cover letter.",
    percentUsed: (percent: number) => `${percent}% used`,
    startsAgain: (when: string) => `, starts again ${when}`,
    opening: "Opening the sign-in…",
    openingPage: "Opening the sign-in page…",
    lead: (make: ReactNode) => <>Your CVs and cover letters are written by an AI you already have. Link it once, then
      press {make} under any job.</>,
    linkedList: "Linked AI accounts",
    apiKey: "API key",
    signedIn: "Signed in",
    linkedOn: (date: string) => ` · linked ${date}`,
    writesWith: (model: ReactNode) => <>Writes with {model}</>,
    writesBoth: (cv: ReactNode, cover: ReactNode) => <>Writes CVs with {cv} and cover letters with {cover}</>,
    use: (account: string) => `Use ${account}`,
    turningOn: "Turning on…",
    turningOff: "Turning off…",
    inUse: "In use",
    off: "Off",
    oneAtATime: "One is used at a time. Switching one on switches the other off.",
    linkAnother: "Link another",
    linkYours: "Link yours",
    signInWith: (name: string) => `Sign in with ${name}`,
    signIn: "Sign in",
    privacy: "You sign in on their own page, so we never see your password. What it gives us is stored encrypted "
      + "and never shown again, not even to you. Remove it here any time.",
    useKey: "Use an API key instead",
    forDevelopers: "For developers who pay Anthropic or OpenAI per use.",
    removeTitle: (account: string) => `Remove ${account}?`,
    removeBody: "Your CVs and cover letters are no longer written with it. You can link it again.",
    removeIt: "Remove it",
    which: "Which key",
    checkingIt: "Checking it…",
    addKey: "Add this key",
    anyway: "Add it anyway, I know it is right",
    couldNotStart: "could not start the sign-in",
    stopped: "the sign-in stopped",
    openingName: (name: string) => `Opening ${name}…`,
    isLinked: (name: string) => `${name} is linked`,
    didNotWork: "That did not work",
    signInTo: (name: string) => `Sign in to ${name}`,
    gettingReady: "Getting your sign-in page ready. This takes a few seconds.",
    nowInUse: "It is in use now, and the Make buttons are under every job.",
    approveOn: (page: string) => `Approve on the ${page} page that opened.`,
    signInOn: (page: string) => `Sign in on the ${page} page that opened.`,
    notThere: " Not there? ",
    openHere: "Open it here",
    showsCode: (page: string) => `${page} then shows you a code. Copy all of it.`,
    pasteCode: "Paste the code here",
    typeCode: "Type in this code when it asks:",
    theCode: "The code to enter",
    copied: "Copied",
    copy: "Copy",
    waitingFor: (page: string) => `This finishes by itself once you have. Waiting for ${page}…`,
    newLink: "Get a new link",
    checking: "Checking…",
    linkIt: "Link it",
  },

  settings: {
    loading: "Loading your settings…",
    title: "Settings",
    lede: "The AI that writes your CVs and cover letters, your plan, your daily email, the site's language and your "
      + "account.",
    ai: "Your AI accounts",
    account: "Your account",
    signOut: "Sign out",
    changed: "Changed. Sign back in with your new password.",
    changePassword: "Change your password",
    current: "Current password",
    everywhere: "This signs you out everywhere, here too.",
    changing: "Changing…",
    change: "Change password",
    deleteMine: "Delete my account",
    deleteTitle: "Delete your account?",
    deleteBody: "Your documents, words and keys are erased and your encryption key destroyed. Your membership ends "
      + "at once and is not charged again. This cannot be undone.",
    typePassword: "Type your password to confirm",
    forGood: "Delete it for good",
    keep: "Keep it",
    dailyEmail: "Daily email",
    dailyEmailOn: "Email me new jobs each morning",
    dailyEmailWhy: "One short email a day with the new jobs on your Jobs page. None on days with nothing new.",
  },

  // The page "Stop these emails" in an email opens, signed in or not.
  unsubscribe: {
    title: "Stop the daily email?",
    lede: "You'll stop getting our email of new jobs. Emails about your account, like a link to set a new password, "
      + "still come.",
    stop: "Stop the emails",
    stopping: "Stopping…",
    doneTitle: "You're off the list",
    done: "No more daily emails from us. Your Jobs page still fills up as before.",
    again: "Changed your mind? Switch it back on in Settings.",
    settings: "Open Settings",
  },

  alerts: {
    // Each place an alert sends to: its name, what it is, and how a card says it.
    channels: {
      bell: ["Here on the site", "Under the bell at the top", "the site"],
      push: ["Your phone or browser", "A notification, the moment a job matches", "your phone"],
      telegram: ["Telegram", "Through a Telegram bot of your own", "Telegram"],
    } satisfies Record<string, [name: string, hint: string, short: string]>,
    failed: "Your notifications did not load. Refresh the page.",
    loading: "Loading your notifications…",
    title: "Notifications",
    lede: "We tell you the moment a new job you want is posted.",
    tips: [
      "Your Jobs page fills up either way. A notification only tells you sooner.",
      "A new notification starts with your keywords and countries from My search. Change them in it, and My search "
        + "stays as it is.",
      "Its switch turns a notification off without deleting it.",
    ],
    newAlert: "New notification",
    full: (n: number) => `You have ${n} notifications, the most you can have. Delete one to make another.`,
    checked: (age: string) => `Checked for new jobs ${age}`,
    isOn: (name: string) => `${name} on`,
    on: "On",
    off: "Off",
    found: (n: number, days: number) => `${n} found in the last ${days} days`,
    nothingYet: "Nothing found yet",
    sendsTo: (list: string) => `Sends to ${list}`,
    sendsNowhere: "Sends nowhere",
    telegramBroken: "Telegram stopped taking messages.",
    telegramNotConnected: "Telegram is not connected yet.",
    fixTelegram: "Fix Telegram",
    connectTelegram: "Connect Telegram",
    noPhone: (off: boolean) => `No phone gets these yet.${off ? "" : " Open it on your phone and save it."}`,
    turnOn: "Turn on for this phone",
    seeFound: "See what it found",
    change: "Change",
    followsMine: "My search words",
    wouldHave: (name: string, n: number, days: number) => (n
      ? `“${name}” would have found ${n} job${n === 1 ? "" : "s"} in the last ${days} days.`
      : `“${name}” would have found nothing in the last ${days} days. Fewer filters find more.`),
    changeTitle: (name: string) => `Change “${name}”`,
    deleteAlert: "Delete this notification",
    make: "Make this notification",
    name: "Name",
    nameHint: "So you know which notification sent a job.",
    namePlaceholder: "LEGO in Denmark",
    words: "Words",
    wordsMine: "Your words from My search. Change them here for this notification only.",
    own: "For this notification only. My search stays as it is.",
    useMine: "Use my My search words",
    placesMine: "Your countries from My search. Change them here for this notification only.",
    usePlaces: "Use my My search countries",
    copyJobs: "Copy my Jobs page filters",
    sendTo: "Send new jobs to",
    allAlerts: "← All notifications",
    loadingFound: "Loading what it found…",
    foundNewest: (n: number, days: number) => `${n} found in the last ${days} days, the newest first.`,
    nothingYetHere: "Nothing yet. The moment a job matches, it is here.",
    foundFailed: "What it found did not load. Refresh the page to try again.",
    phone: {
      on: "On for this phone.",
      off: "When you save, this phone asks to allow notifications.",
      blocked: "Notifications are blocked here. Allow them for this site in your browser's settings.",
      "home-screen": "On an iPhone, add this site to your Home Screen first, then open it from there.",
      unsupported: "This browser cannot show notifications. Open the site on your phone.",
    },
    sendTest: "Send a test",
    sentSoon: "Sent. It should appear in a few seconds.",
    tgBroken: (bot: string) => `Telegram stopped taking messages from @${bot}. Open it, press Start, then send a test.`,
    tgConnected: (bot: string) => `Connected to @${bot}. Every notification that sends to Telegram uses it.`,
    openBot: (bot: string) => `Open @${bot}`,
    disconnect: "Disconnect",
    checkTelegram: "Sent. Check Telegram.",
    step1: (code: ReactNode) => <><strong>Make your bot.</strong> In Telegram, open @BotFather, send {code}, and give it
      any name. It replies with a token.</>,
    openBotFather: "Open @BotFather",
    step2: "Paste the token here.",
    savedBot: (bot: string) => `Saved: @${bot}.`,
    useAnother: "Use another bot",
    botToken: "Bot token",
    checking: "Checking…",
    saveToken: "Save token",
    step3: "Press Start in your bot.",
    waitingStart: "Waiting for you to press Start…",
    afterStep2: "After step 2, a button here opens it. We find your chat from that.",
    forMembers: "Notifications come with Starter and the membership.",
    offerLabel: "Get notified",
    offerTitle: "Hear about new jobs first",
    offerBody: "Your search already sends new jobs to the bell here. Get them on your phone or in Telegram too.",
    setUp: "Set up notifications",
    notNow: "Not now",
    install: "Install the app",
  },

  // My search: the words, the countries, the languages and how they work.
  search: {
    title: "My search",
    lede: "Choose which jobs you see. Every change saves by itself.",
    moreWords: (n: number) => `add ${n} more keyword${n === 1 ? "" : "s"} you want`,
    pickCountry: "pick a country",
    pickLanguage: "pick a language",
    typeName: "type your name",
    wait: "wait a moment",
    reading: "Reading what we found…",
    wanted: "Keywords I want",
    wantedHint: (n: number) => `We look for these in every job's title and description. A job shows up if it has `
      + `at least one. Add at least ${n}.`,
    wantedTips: [
      "The number beside a word is how many of your jobs have it.",
      "One or two words work best, like “nurse” or “data analyst”. Longer phrases find fewer jobs.",
      "Use job titles and skills, like “accountant” or “Excel”.",
      "If you get too few jobs, add more keywords. If too many don't fit, take off the broad ones.",
    ],
    wantedPlaceholder: "Add a job title or skill",
    suggestedForYou: "Suggested for you: tap one to add it",
    countries: "Countries",
    countriesHint: (n: number) => `You see jobs in these countries. Pick up to ${n}.`,
    countriesTips: [
      "Jobs that name no country, often remote ones, show up too.",
      "A new notification starts with these countries. You can change them in it.",
    ],
    typeCountry: "Type a country",
    languages: "Languages",
    languagesHint: "You see jobs written in these languages. A job in any other language is hidden.",
    languagesTips: [
      "Pick all the languages you could work in.",
      "A CV made for a job is written in that job's language.",
    ],
    typeLanguage: "Type a language",
    how: "How do you want to work?",
    howHint: "Switch off a way you don't want, and those jobs are hidden. At least one stays on.",
    // Said under how they work and the job type alike.
    allOn: "Not sure? Leave them all on: you see the most jobs.",
    missing: (finishing: boolean, list: string) => `${finishing ? "To go on" : "Not saved yet"}: ${list}.`,
    // Asked on the way off My search while it cannot be kept (owner, 2026-12-10).
    leaveTitle: "Leave without saving?",
    leaveBody: (list: string) => `My search is not saved yet: ${list}. If you leave now, every change on this page, `
      + "the keywords you don't want too, goes back to how it was last saved.",
    stay: "No, stay",
    leave: "Yes, leave",
    opening: "Opening your jobs…",
    showMe: "Show me my jobs",
    unwanted: "Keywords I don't want",
    unwantedHint: "A job is hidden if its title or company has any of these.",
    unwantedTips: [
      "Use it for jobs you never want, like “senior” or “intern”.",
      "One or two words work best. Each one hides every job with it in the title, so pick with care.",
    ],
    hidePlaceholder: "Add a word to hide",
    hiding: (said: string) => `Hiding jobs with ${said} in the title or company.`,
    notHiding: "Not hiding any jobs.",
    andMore: (list: string, n: number) => `${list} and ${n} more`,
    // How a person works, by the server's value, where this language words it: English is the server's own.
    workplaces: {} as Record<string, [name: string, hint: string]>,
    kind: "Job type",
    kindHint: "Switch off a type you don't want, and those jobs are hidden. At least one stays on.",
    kinds: {
      full_time: ["Full-time", "Full hours, no end date"],
      part_time: ["Part-time", "Fewer hours, no end date"],
      contract: ["Contract", "Fixed-term, temporary or freelance, any hours"],
    } as Record<"full_time" | "part_time" | "contract", [name: string, hint: string]>,
  },

  finder: {
    filters: "Filters",
    filtersOn: (n: number) => `Filters, ${n} on`,
    on: "Filters on",
    takeOff: (label: string) => `Take off: ${label}`,
    clearAll: "Clear all",
    remoteOnly: "Remote only",
    where: "Where",
    whereHint: "Pick as many as you like. Tap a country to see its cities.",
    levels: {
      continent: { label: "Continent", find: "Find a continent", none: "No continent called that.",
                   fewer: "Show fewer continents", all: (n: number) => `Show all ${n} continents` },
      country: { label: "Country", find: "Find a country", none: "No country called that.",
                 fewer: "Show fewer countries", all: (n: number) => `Show all ${n} countries` },
      city: { label: "City", find: "Find a city", none: "No city called that.", fewer: "Show fewer cities",
              all: (n: number) => `Show all ${n} cities` },
    },
    remoteJobsOnly: "Remote jobs only",
    sites: "Job sites",
    sitesHint: "Only jobs from the sites you tap.",
    more: "More filters",
    moreOn: (n: number) => `${n} on`,
    score: "Match score",
    scoreHint: "How well a job fits your CV.",
    anyScore: "Any match score",
    scoreAtLeast: (n: number) => `Match score ${n} or more`,
    any: "Any",
    chipScore: (fit: number) => `Match ${fit}+`,
    yourWords: "Your words",
    wordsHint: "Only jobs with the words you tap.",
    companies: "Companies",
    companiesHint: "Only jobs from these employers.",
    typeCompany: "Type a company",
    showing: (total: number, cut: boolean) => `Show ${total}${cut ? "+" : ""} ${total === 1 && !cut ? "job" : "jobs"}`,
    // The continents, by the code the server sends; a country is named by the browser, in the reader's language.
    continents: { EU: "Europe", AS: "Asia", AF: "Africa", NA: "North America", SA: "South America", OC: "Oceania",
                  AN: "Antarctica" } as Record<string, string>,
  },

  plans: { free: "Free", starter: "Starter", member: "Member" } satisfies Record<PlanName, string>,

  landing: {
    sections: "Sections",
    dock: {
      top: ["Mahoraga", "Top"], map: ["Map", "Map"], what: ["What it is", "What"], how: ["How it works", "How"],
      live: ["See it working", "See"], price: ["Pricing", "Price"], ask: ["Contact", "Contact"],
    } satisfies Record<string, [name: string, short: string]>,
    signIn: "Sign in",
    startFree: "Start free",
    // The bar's, beside Sign in: as short as a phone's bar has room for.
    signUp: "Start free",
    // What a person gets in the end, in the owner's words (2026-12-23: "start landing interviews or something along
    // those lines"), and the speed they came for ("people that are looking to find jobs fast, in a hurry").
    hero: ["Land interviews", "faster."],
    // The advantage that gets them there, said as a benefit (owner, 2026-12-23: "its true but we need to focus on
    // main benefit of the app for users just like the title"); "The job search that runs itself." is the footer's.
    tagline: "Be first to every new job.",
    // What it does and why it beats doing it alone (owner, 2026-12-23: "a clear description of what the app
    // actually does for users and why its beneficial"): every job in one list as it is posted, then a CV made for
    // it, sooner than people still searching site by site.
    heroSub: <>Mahoraga puts every new job from every job site in one list and notifies you{" "}
      <strong>the moment it's posted.</strong> Apply first with <strong>a CV made for the job</strong>, while others
      are still searching.</>,
    howItWorks: "How it works",
    sources: ["Straight from the source.", "The moment a job goes live."],
    // What the source is, for somebody who has never heard of a company board (owner, 2026-12-09: "people don't
    // know what company boards are ... anybody that has been applying to jobs knows greenhouse or ashby"): two
    // whole sentences in the page's own words, said flat (owner, of a first version in half-sentences that said
    // "often": "its a fact that jobs are posted on the company job boards not on linkedin first ... be bold and
    // confident"; "it has to be coherent and easy to understand and shorter too"). `names` are the best known
    // of those the harvest reads, as the server names them, or none.
    sourcesLede: (names: string[]) => <>Companies post jobs on their own career pages first
      {names.length ? `, on sites like ${new Intl.ListFormat("en-GB").format(names)}` : null}. We get them
      straight from there, <strong>before they reach LinkedIn or any job board,</strong> so you apply first.</>,
    what: ["Every job site.", "One list for you."],
    whatLede: "It reads them all for you and keeps only the jobs that fit. No more checking sites one by one.",
    how: ["You apply.", "We do the rest."],
    howLede: "Hours of searching, rewriting and tracking, done for you.",
    perks: [
      ["New jobs in minutes, not days", <>Jobs show up the moment they're posted on the sites. Apply before the crowd
        does.</>],
      ["Instant notifications on your phone", <>No more refreshing job sites. Follow a company, a city or a kind of job, and
        know the moment one is posted.</>],
      ["A match score on every job", <>Every job is scored out of 10 for how well it fits you. Filter by score,
        country, remote or job site, in one tap.</>],
      ["Save jobs for later", <>Not ready yet? Tap the bookmark and the job waits for you, every detail kept, until
        you apply or it closes.</>],
      ["A CV made for each job, in seconds", <>One tap: a CV and a cover letter for that job, from your own CV.
        Nothing made up, nothing to rewrite.</>],
      ["Every application tracked", <>Applied, interview, offer, the job: one tap each. No more Excel or Google
        Sheets to keep up.</>],
    ] as [string, ReactNode][],
    // A side note under the tile, small and starred (owner, 2026-12-23).
    passed: (rate: number) => `${rate}% passed all official ATS checks.`,
    madeToPass: <><strong>Made to pass official ATS checks,</strong> each one checked before you get it.</>,
    ownAi: "CVs and cover letters are written with your own ChatGPT or Claude account.",
    live: ["See it", "working."],
    liveLede: <>This is your Jobs page. Watch a job go from <strong>found</strong> to <strong>applied</strong>.</>,
    onPhone: "New jobs on your phone",
    // As a phone shows it (`services/notifier/card.py` `notification`): a tap opens the job on the site, where its
    // CV is made (owner, 2026-12-23: "lets make sure this is accurate").
    onPhoneLede: "A notification the moment a job you want is posted. One tap opens the job, and one more makes its CV.",
    // The same search three ways, after How it works (owner, 2026-12-09, of what people asked after reading the
    // page: "why is this better than chatgpt or claude or ai finding me jobs", "than me just generating cv or
    // cover letter via ai", "why should i pay for something that is free, like finding jobs"). Each row a thing a
    // search needs, then what Mahoraga does of it, and what is left to somebody asking an AI or checking job
    // sites: said of what they do themselves, never of how well another product works. The line under the title
    // says what being first with a CV made for the job is worth (owner, 2026-12-09: "there is a direct
    // correlation between applying early, passing ATS systems ... a higher likelihood ... be confident and say
    // it"; and of "your chance of an interview goes up": "something like land your interview"). No figure.
    // Since 2026-12-23 what they get, in two parts (owner: "bit shorter, once again focus on the benefits we give"),
    // and under it what the table shows, the two things left to them elsewhere and done here.
    versus: ["Less searching.", "More interviews."],
    versusLede: <>ChatGPT and job sites leave the searching and the rewriting to you. Mahoraga does both, so{" "}
      <strong>you apply first, with a CV made for the job.</strong></>,
    rivals: ["ChatGPT or Claude", "Job sites"],
    tasks: [
      // New jobs and their alerts in one row, which said the same twice, and tracking added (2026-12-23).
      ["New jobs", "On your phone, the moment they're posted", "When you ask", "When you check each site"],
      ["Where it looks", "LinkedIn, job boards and company career pages", "What a web search finds",
       "One site at a time"],
      ["What fits you", "A match score on every job", "You paste your CV and every job", "You read every job"],
      ["A CV and cover letter", "One tap each, made to pass official ATS checks",
       "You paste, prompt and fix the layout", "The same CV for every job"],
      ["Applications", "All in one place, from applied to offer", "You keep a spreadsheet",
       "Each site keeps its own"],
    ] as [task: string, ours: string, ai: string, sites: string][],
    // What the plans lead to, as a title (owner, 2026-12-23: "land your interviews ... and apply first"), with no
    // line under it ("just remove it because there is no point").
    price: ["Apply first.", "Land the interview."],
    start: "Start in a few minutes.",
    cta: "No complex setup, nothing to install. Your jobs on your phone or laptop, wherever you are.",
    footTag: "The job search that runs itself",
    contact: "Contact",
    // The pictures in the tiles: made-up jobs and places, in a place the reader knows.
    art: {
      you: "You, day 1",
      week: (n: number) => `Week ${n}`,
      filters: ["Match 7+", "United Kingdom"],
      scored: [["Team Leader", 9], ["Supervisor", 8], ["Night Picker", 5]] as [string, number][],
      job: "Warehouse Team Leader",
      company: "Acme Logistics",
      steps: ["Applied", "Interview", "Offer"],
      now: "now",
      alertFrom: "Team leader jobs · Acme Logistics · Leeds",
      kept: ["Care Assistant", "Sunrise Care · Bristol"],
      keptIn: "Kept in Bookmarks",
      headings: ["Profile", "Experience", "Skills"],
      passes: "Passes official ATS checks",
    },
    ask: ["Got a question?", "Ask us."],
    askLede: "A person reads every message and replies by email.",
    received: "Message received",
    replyTo: (email: string) => `We'll reply to ${email}.`,
    reference: "Your reference",
    askMore: "Ask something else",
    yourEmail: "Your email",
    yourQuestion: "Your question",
    sending: "Sending…",
    send: "Send my question",
    emailOnly: "We use your email only to reply.",
    discord: "Join us on Discord",
    discordLede: "Tell us what you think, ask for what you want next, and talk with the people who build Mahoraga.",
    flow: {
      sources: ["LinkedIn", "Job boards", "Company career pages"],
      every: "Every job site",
      everyLede: "LinkedIn, job boards and company career pages, each new job the moment it's posted.",
      leftOut: ["The same job twice", "A country you can't work in", "Your red words"],
      fits: "Only what fits",
      fitsLede: "Your words, your countries, your languages. Never the same job twice.",
      list: [["Staff Nurse", "nurse"], ["Care Home Nurse", "nurse · care"], ["Care Coordinator", "care"]] as [string, string][],
      yourWords: (why: string) => `Your words: ${why}`,
      yours: "One list for you",
      yoursLede: "The best matches first, each saying which of your words found it.",
    },
    map: {
      title: "Every new job, the moment it lands.",
      // What the lights landing on the map are called: no job's, the kinds of job anybody might do.
      titles: ["Nurse", "Electrician", "Software engineer", "Accountant", "Sales manager", "Warehouse operative",
               "Teacher", "Chef", "Truck driver", "Care assistant", "Data analyst", "Mechanic"],
    },
  },

  // The app on a phone, on the landing page, going through a day's use by itself (owner, 2026-12-23: "in a normal
  // order, and in a fun way where people can follow the actions"), each step said under it (`steps`). Made-up
  // jobs, posted minutes before, the first of them the one applied to.
  demo: {
    jobs: [
      ["Warehouse Team Leader", "Acme Logistics", "Berlin", 2, 9],
      ["Logistics Coordinator", "Northwind", "Hamburg", 6, 8],
      ["Shift Supervisor", "Contoso", "Munich", 11, 6],
      ["Stock Control Lead", "Fabrikam", "Berlin", 19, 7],
    ] as [title: string, company: string, city: string, minutes: number, fit: number][],
    country: "Germany",
    steps: ["New jobs, posted minutes ago", "Filter by match score", "Save a job for later", "A CV made for the job",
            "Mark it applied", "Your saved jobs", "Track every application"],
    // The CV, the parts that fit this job first.
    cv: [
      ["h", "Jordan Ellery"],
      ["m", "Team Leader · Berlin, Germany"],
      ["s", "Experience"],
      ["b", "Team Leader, Northwind · 2021 – now"],
      ["l", "Lead a shift of 14 pickers and loaders"],
      ["l", "Cut picking errors by a third in a year"],
      ["b", "Forklift Driver, Contoso · 2018 – 2021"],
      ["l", "Loaded 20 lorries a day"],
    ] as [kind: "h" | "m" | "s" | "b" | "l", text: string][],
    phone: "The Jobs page, on a phone",
    last24: "Last 24 hours",
    applications: [["Warehouse Team Leader", "Acme Logistics"], ["Logistics Coordinator", "Northwind"],
                   ["Shift Supervisor", "Contoso"]] as [string, string][],
    thisWeek: "Applied this week",
    // A phone's notification as the platform sends one (`services/notifier/card.py` `notification`): the job's
    // title, then the alert that caught it, the company and the place.
    alerts: [
      ["Warehouse Team Leader", "Warehouse jobs · Northwind · Rotterdam"],
      ["Logistics Coordinator", "Logistics · Contoso · Amsterdam"],
      ["Shift Supervisor, Distribution", "Warehouse jobs · Fabrikam · Berlin"],
      ["Transport Planner", "Logistics · Tailspin · Dublin"],
      ["Stock Control Team Leader", "Warehouse jobs · Litware · Lisbon"],
    ] as [title: string, body: string][],
    alertsLabel: "New jobs arriving as notifications on a phone",
    minutesAgo: (n: number) => `${n} min ago`,
  },

  reviews: {
    title: ["People it", "worked for."],
    stars: (of: number) => `${of} out of 5 stars`,
    score: (mean: ReactNode, count: number) => <><strong>{mean}</strong> out of 5, from {count} review{count === 1 ? "" : "s"}</>,
  },

  // The pricing cards: the server says which lines each card ticks, by name
  // (`services/api/pricing_routes.py`), and these are their words.
  offer: {
    cards: {
      // `promise`: what the plan is for, in a line under its name (owner, 2026-12-23, of heyprosby.com's cards:
      // "quite simple").
      free: { name: "Free", promise: "Find jobs on every site, for free.", highlight: "", button: "Start free",
              note: "No card needed. Upgrade when you like." },
      starter: { name: "Starter", promise: "Get notified, with cover letters.",
                 highlight: "Price locked for life", button: "Start with Starter", note: "Card needed. Cancel any time." },
      member: { name: "Member", promise: "Apply first, with a CV for each job.", highlight: "Price locked for life",
                button: "Start your free trial", note: "Card needed. Free to cancel in the trial." },
    } satisfies Record<PlanName, { name: string; promise: string; highlight: string; button: string; note: string }>,
    // How soon a plan sees a new job (owner, 2026-12-23: "the 1 in 5 and 1 in 2 models are great"): one in so
    // many of them at once (`share`), its figure from Admin, said as the membership's `now` is, so the cards read
    // across. Short (owner, 2026-12-23: "1 in 2 new jobs as they're posted ... is poor description it should be
    // shorter"), and never as a wait (owner, 2026-12-23: "See new jobs after 7 days" read as a drawback; "remove
    // the older 'Every job within 3 days' and 7 days").
    share: (oneIn: number): Line => ({ text: `1 in ${oneIn} new jobs, instantly`,
                                       more: `One in ${oneIn} new jobs joins your list as soon as we find it, picked `
                                         + "at random. The rest follow later." }),
    everything: (plan: "free" | "starter"): Line => {
      const name = plan === "free" ? "Free" : "Starter";
      return { text: `Everything in ${name} plan`, more: `Every line ticked on the ${name} plan is in this plan too.` };
    },
    lines: {
      now: { text: "All new jobs, instantly",
             more: "A new job joins your list as soon as we have found and read it, so you can apply among the first." },
      every_site: { text: "Every job site in one list",
                    more: "Jobs from the job boards and companies' own career pages, matched to the words you search for, each shown once." },
      filters: { text: "Filter jobs your way",
                 more: "Filter by when a job was posted, its site, country and city, and whether it is remote; and add words that hide any job that has them." },
      save: { text: "Save and track jobs",
              more: "Save a job for later, and keep each one you applied to in one place, marked as far as it got." },
      alerts: { text: "Job notifications sent to you",
                more: "A notification for each new job on your list, on your phone or in Telegram." },
      // The score and its filter in one line (owner, 2026-12-23: "merge the match score lines").
      match_score: { text: "Match score, and filter by it",
                     more: "Each job is scored out of 10 for how well it fits your CV, cover letter and About you. "
                       + "Show only the jobs that fit you best: 7 out of 10 or more, say." },
      cvs: { text: "A CV made for each job",
             more: "One tap writes a CV for that job with your own AI account." },
      covers: { text: "A cover letter for each job",
                more: "One tap writes a cover letter for that job with your own AI account." },
      ats_checks: { text: "Official ATS checks",
                    more: "Before you get it, every CV and cover letter is read back the way an applicant tracking system (ATS) reads it: the software companies sort applications with." },
      add_job: { text: "Add jobs from any site",
                 more: "Paste the link of a job you found anywhere else: it joins your list, with a CV and cover letter for it like any other." },
      team_access: { text: "A chat with the team",
                     more: "A members' chat with the people who build Mahoraga: get help, and tell us what to build next." },
    } satisfies Record<Exclude<LineKey, "share">, Line>,
    was: "Was ",
    off: (percent: number) => `${percent}% off`,
    per: (interval: string, count: number) => (count === 1 ? interval : `${count} ${interval}s`),
    forGood: "for good",
    afterTrial: (days: number) => `after your ${days}-day free trial`,
    firstDays: (days: number) => `The first ${days} days free`,
    daysFree: (days: number) => `${days} days free`,
    bonus: "Bonus",
    notIncluded: "Not included: ",
  },
};

export type Messages = typeof en;
