/// <reference types="vite/client" />
import type { Language } from "../i18n";

/** What people said about Mahoraga, as the landing page shows it under "See it working".
 *
 * **Every entry below marked `sample` is a stand-in, written to draw the section with, and is nobody's
 * words.** A sample is shown on the development site only (`npm run dev`), never on the built one: a
 * review somebody did not write must not reach a visitor as if they had (EU and UK law both forbid it,
 * and so does this page's own rule that every figure and claim is sourced). To publish a review, write
 * the person's own words here, with the name they agreed to, and leave `sample` off. The section appears
 * on the live site with the first one, and its stars and its count are worked out from what is shown.
 *
 * Each in every language the site is read in (owner, 2026-12-05: "client quotes should be translated too"), so a
 * review without its translation fails the build: translated as they said it, never improved on, and the same
 * for the translation as for the words: the person agrees to it. */
type Said = Record<Language, string>;

export type Review = {
  name: string;
  /** What they do, and where: "Staff nurse, Leeds". */
  role: Said;
  stars: 1 | 2 | 3 | 4 | 5;
  text: Said;
  /** What came of it, in a few words, shown as a mark on the card: "Interview in 9 days". */
  result?: Said;
  sample?: true;
};

/** The stand-ins, inside the condition so the built site's file does not hold them: left out only as the page
 * ran, their words were in what every visitor downloaded, against "never on the built one" above. */
const SAMPLES: Review[] = import.meta.env.DEV ? [
  { name: "Aoife M.", stars: 5, sample: true,
    role: { en: "Staff nurse, Leeds", hu: "Ápoló, Leeds" },
    result: { en: "Interview in 9 days", hu: "Interjú 9 napon belül" },
    text: { en: "I used to check five sites every evening. Now the jobs are just there in the morning, and the CV for each one is already about that ward.",
            hu: "Régen minden este öt oldalt néztem át. Most reggelre egyszerűen ott vannak az állások, és mindegyikhez kész az önéletrajz, ami már arról az osztályról szól." } },
  { name: "Marek K.", stars: 5, sample: true,
    role: { en: "HGV driver, Wrocław", hu: "Kamionsofőr, Wrocław" },
    text: { en: "Set it up on my phone in a break. Two days later I had three jobs I had never seen anywhere else.",
            hu: "Egy szünetben beállítottam a telefonomon. Két nap múlva három olyan állásom volt, amelyet sehol máshol nem láttam." } },
  { name: "Priya S.", stars: 5, sample: true,
    role: { en: "Marketing executive, Manchester", hu: "Marketingmunkatárs, Manchester" },
    result: { en: "3 interviews in a month", hu: "3 interjú egy hónap alatt" },
    text: { en: "The CV it makes reads like me on a good day. Nothing invented, just the right things first.",
            hu: "Az önéletrajz, amelyet készít, úgy szól, mint én egy jó napomon. Semmi kitalált, csak a megfelelő dolgok kerülnek előre." } },
  { name: "Tom B.", stars: 4, sample: true,
    role: { en: "Warehouse operative, Bristol", hu: "Raktári dolgozó, Bristol" },
    text: { en: "Simple. I get a message when something new fits, I tap, I apply. That is all I wanted.",
            hu: "Egyszerű. Kapok egy üzenetet, ha valami új illik hozzám, kattintok, jelentkezem. Csak ennyit akartam." } },
  { name: "Lucía G.", stars: 5, sample: true,
    role: { en: "Sous chef, Valencia", hu: "Sous-chef, Valencia" },
    result: { en: "New job in 5 weeks", hu: "Új állás 5 hét alatt" },
    text: { en: "I applied the same day the job was posted, with a CV written for that kitchen. They called me the next morning.",
            hu: "Még aznap jelentkeztem, amikor meghirdették az állást, egy kifejezetten arra a konyhára írt önéletrajzzal. Másnap reggel felhívtak." } },
  { name: "Jonas W.", stars: 5, sample: true,
    role: { en: "Electrician, Hamburg", hu: "Villanyszerelő, Hamburg" },
    text: { en: "Finally the jobs from company sites too, not only the big boards. Half of mine came from there.",
            hu: "Végre a cégek saját oldalairól is jönnek az állások, nem csak a nagy portálokról. Az enyéim fele onnan jött." } },
  { name: "Hannah O.", stars: 5, sample: true,
    role: { en: "Primary teacher, Dublin", hu: "Általános iskolai tanár, Dublin" },
    text: { en: "The cover letter was the part I dreaded. Now it takes one tap and I only change a line or two.",
            hu: "A motivációs levéltől tartottam a legjobban. Most egy kattintás, és csak egy-két sort írok át." } },
  { name: "Daniel R.", stars: 4, sample: true,
    role: { en: "Retail supervisor, Glasgow", hu: "Bolti műszakvezető, Glasgow" },
    result: { en: "First reply in a week", hu: "Első válasz egy héten belül" },
    text: { en: "I had sent forty applications with no answer. The first week with this I got a reply.",
            hu: "Negyven jelentkezést küldtem el válasz nélkül. Az első héten, amióta ezt használom, kaptam választ." } },
  { name: "Zsófia N.", stars: 5, sample: true,
    role: { en: "Bookkeeper, Budapest", hu: "Könyvelő, Budapest" },
    text: { en: "It keeps track of where I applied and what happened. I threw away my spreadsheet.",
            hu: "Nyilvántartja, hová jelentkeztem és mi lett vele. Kidobtam a táblázatomat." } },
  { name: "Callum J.", stars: 5, sample: true,
    role: { en: "School leaver, Cardiff", hu: "Frissen végzett diák, Cardiff" },
    result: { en: "First job", hu: "Első munkahely" },
    text: { en: "I did not know what to put on a CV. It made one from the little I had and it looked proper.",
            hu: "Nem tudtam, mit írjak egy önéletrajzba. Abból a kevésből, ami volt, készített egyet, és rendesen nézett ki." } },
  { name: "Inês C.", stars: 5, sample: true,
    role: { en: "Office manager, Porto", hu: "Irodavezető, Porto" },
    text: { en: "The red words are brilliant. I never see the agency adverts any more.",
            hu: "A piros szavak zseniálisak. Már soha nem látom a közvetítő ügynökségek hirdetéseit." } },
  { name: "Oliver P.", stars: 5, sample: true,
    role: { en: "Care assistant, Sheffield", hu: "Gondozó, Sheffield" },
    text: { en: "I am not good with computers. This asked me for my CV and a few words and did the rest.",
            hu: "Nem vagyok jó a számítógépekkel. Ez elkérte az önéletrajzomat meg pár szót, a többit elintézte." } },
  { name: "Sofia L.", stars: 4, sample: true,
    role: { en: "Receptionist, Milan", hu: "Recepciós, Milánó" },
    text: { en: "Being early matters more than I thought. I was among the first ten for the job I got.",
            hu: "Többet számít korán jelentkezni, mint gondoltam. Az első tíz között voltam annál az állásnál, amelyet megkaptam." } },
  { name: "Liam D.", stars: 5, sample: true,
    role: { en: "Sales advisor, Liverpool", hu: "Értékesítési tanácsadó, Liverpool" },
    result: { en: "2 offers", hu: "2 állásajánlat" },
    text: { en: "Two offers in six weeks, after four months of nothing. The notifications did it.",
            hu: "Két ajánlat hat hét alatt, négy hónap semmi után. Az értesítéseknek köszönhetem." } },
  { name: "Emma V.", stars: 5, sample: true,
    role: { en: "Lab technician, Utrecht", hu: "Laborasszisztens, Utrecht" },
    text: { en: "Every CV passed the company's online form first time. Before, half of mine were rejected by a machine.",
            hu: "Minden önéletrajzom elsőre átment a cégek online jelentkezési rendszerén. Korábban a felüket egy gép utasította el." } },
  { name: "Noah T.", stars: 5, sample: true,
    role: { en: "Forklift operator, Antwerp", hu: "Targoncavezető, Antwerpen" },
    text: { en: "One list, newest first, on my phone. I stopped scrolling job sites on the bus.",
            hu: "Egy lista, elöl a legújabbak, a telefonomon. Már nem görgetem az állásoldalakat a buszon." } },
  { name: "Chloé F.", stars: 5, sample: true,
    role: { en: "Customer service, Lyon", hu: "Ügyfélszolgálati munkatárs, Lyon" },
    result: { en: "Hired in 4 weeks", hu: "Felvétel 4 hét alatt" },
    text: { en: "I liked that I still apply on the company's own site. It only makes me faster and better prepared.",
            hu: "Tetszett, hogy továbbra is a cég saját oldalán jelentkezem. Csak gyorsabb és felkészültebb leszek tőle." } },
  { name: "Ben H.", stars: 4, sample: true,
    role: { en: "Kitchen porter, Belfast", hu: "Konyhai kisegítő, Belfast" },
    text: { en: "The free plan was enough to see it works. I upgraded when I saw how many jobs I had been missing.",
            hu: "Az ingyenes csomag elég volt, hogy lássam, működik. Akkor váltottam magasabb csomagra, amikor láttam, hány állásról maradtam le." } },
] : [];

/** A person's own words go first here, with `sample` left off. */
const REVIEWS: Review[] = [...SAMPLES];

/** The reviews a visitor is shown: every one on the development site, never a sample on the built one. */
export const reviews: Review[] = import.meta.env.DEV ? REVIEWS : REVIEWS.filter((review) => !review.sample);
