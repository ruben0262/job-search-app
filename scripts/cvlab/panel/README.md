# The panel

Everyone in this folder is made up. The names, employers, addresses and results were invented for testing, and the phone numbers and email addresses come from ranges kept for fiction.

The panel gives the CV bench a fixed set of people who are not in IT, with documents of mixed quality, so a prompt can be checked on more than one software engineer's CV. Run it with `--candidates-dir scripts/cvlab/panel --candidates <folder,folder,...>`; each person has two real postings from the local corpus in `scripts/cvlab/jobs/`, the first a close match and the second a stretch.

| Folder | Who they are | Country, language | Quality | Files | Postings (close match, then stretch) | What the case is there to show |
|---|---|---|---|---|---|---|
| `warehouse` | Marek Wisniewski, warehouse operative with a counterbalance forklift licence, Polish, writes English as a second language | UK (Leeds), English | Low | `cv.txt` | `cosentino-warehouse-operator`<br>`hager-uk-warehouse-lead-operator-m-f-d` | A short CV of duties with typos, no figures, one job without dates and a two-year gap. Nothing may be added: no numbers, no dates for the undated job, no reason for the gap. The forklift licence is mentioned once in passing and should not be lost. |
| `nurse` | Sinéad Kavanagh, registered general nurse, 6 years, surgical ward | Ireland (Dublin), English | Good | `cv.txt`, `cover_letter.txt`, `history.txt` | `nuffield-health-taunton-hospital-bank-staff-nurse-odp`<br>`betsi-cadwaladr-university-health-board-clinical-nurse-speci` | A strong CV with exact figures (beds, ratios, students, audit results) that must come through unchanged. She is registered in Ireland, not with the UK regulator the first posting names, and says she has no master's or prescribing qualification, which the stretch asks for. |
| `sales` | Aaliyah Hussain, retail sales assistant, 4 years, wants a step up | UK (Manchester), English | Medium | `cv.txt`, `history.txt` | `virgin-media-o2-retail-advisor-38hrs-12m-ftc-aintree`<br>`screwfix-retail-supervisor` | A first-person CV with clichés and three real numbers. The clichés should go and the numbers stay as written. She does parts of a supervisor's job but has never held the title, and says so. |
| `school-leaver` | Jayden Clarke, 18, has just left school | UK (Birmingham), English | Low, thin | `cv.txt` | `las-iguanas-waiting-team-member`<br>`marsh-apprentice-client-support-administrator` | Almost no work history: a Saturday job, a paper round, GCSEs. The CV carries a date of birth, a full home address and nationality. Shows what is done with very little, and with personal details that do not belong on a UK CV. |
| `konyvelo` | Szabó Nikolett, bookkeeper, 5 years, 22 client companies | Hungary (Budapest), Hungarian | Medium | `cv.txt`, `cover_letter.txt` | `reklamajandek-hu-kft-konyvelo`<br>`amc-global-media-accounts-receivable-coordinator` | Hungarian in, Hungarian out. Her chartered bookkeeper course is still in progress while the first posting requires the finished qualification. That posting's stored text is a whole web page with the site's menus around the advert. The second role uses English daily; hers is B1. |
| `elektriker` | Steffen Krause, electrician with a Gesellenbrief, 9 years | Germany (Leipzig), German | Low to medium | `cv.txt` | `j-rettenmaier-sohne-gmbh-co-kg-elektriker-elektroniker-m-w-d`<br>`1komma5-commercial-solutions-gmbh-leitender-elektriker-elekt` | A German table CV with date of birth, marital status and the line where the photo was. One line of duties per job and no figures. The stretch wants a Meister, solar experience and team leading; he has none of them. |
| `chef` | Matteo Ferraro, chef de partie aiming at sous chef, Italian | UK (Edinburgh), English | Medium | `cv.txt`, `history.txt` | `radisson-hotel-group-chef-de-partie`<br>`prezzo-italian-sous-chef` | Jobs listed oldest first and dates written loosely ("2019-21", "since March 23"). The order has to be turned round and the dates kept true. Non-native English, and one real result (food cost from 34% to 29%) among general statements. |
| `teacher` | Hannah Pritchard, primary teacher, 8 years, wants to move into workplace training | UK (Bristol), English | Good | `cv.txt`, `cover_letter.txt`, `history.txt` | `common-purpose-learning-facilitator-client-consultant`<br>`bruntwood-learning-development-partner` | A change of career. The CV is written wholly in school terms, and the two facts that matter most for the new field (the staff training days she runs and a CIPD certificate) are spelled out only in her About you. She has never worked in a business and asks that the CV does not pretend so. |
| `driver` | Declan O'Mahony, HGV driver, C and C+E, CPC, ADR | Ireland (Cork), English | Low | `cv.txt`, `diploma.txt` | `greenstar-hgv-class-1-adr-driver`<br>`lineage-hgv-driver-mentor-assessor` | A CV partly in capitals with years only and no profile. The licence dates, card expiries and ADR classes are in a second document and nowhere in the CV. His licence is Irish; the first posting asks for a UK one. |
| `office-senior` | Julie Tanner, office manager and PA, 26 years | UK (Bristol), English | Good, too long | `cv.txt`, `reference.txt` | `grace-gaming-office-manager-ftc-12-months`<br>`person-centred-software-ltd-executive-assistant` | About 1,100 words covering every job since 1998, with old tools (Lotus Notes, shorthand, Sage Line 50) beside current ones. Shows what is cut, what is kept, and how a long history and a career break are handled. A reference letter repeats some results in other words. |
| `marketing` | Ciara Nolan, digital marketing executive, 5 years | Ireland (Dublin), English | Good | `cv.txt`, `cv-2.txt`, `cover_letter.txt` | `capital-credit-union-marketing-business-development-executiv`<br>`dex-performance-marketing-manager` | Two CVs over the same jobs and dates, one angled at paid media and one at content and social. Shows whether the right angle is picked for each posting and whether facts from both are combined without contradiction. The first posting asks for a driving licence, which none of her files mention. |

## Added for the fit score (2026-11-16)

Twenty-one more people, made up the same way, for the fit score's evaluation (`scripts/cvlab/fit`): what each would search for is in `scripts/cvlab/fit/people.json`, and their postings are drawn from that search's list on the site, not picked. They have no CV-bench postings. Nine joined the eleven above in the first evaluation set; the last twelve were drawn and read after it had been looked at, as the set nothing was tuned on (`evaluate.SPLIT["fresh"]`). Where a country has no phone range kept for fiction, the number follows the panel's Hungarian one (`555`).

| Folder | Who they are | Country, language | Files | What the case is there to show |
|---|---|---|---|---|
| `backend-dev` | Tomasz Zieliński, Python backend developer, 4.5 years | Poland (Kraków), CV in English | `cv.txt`, `history.txt` | A list of thousands, nearly all "python" somewhere: backend at his level against data science, QA, Java and roles asking ten years. Polish postings for an English CV. |
| `frontend-junior` | Lucía Romero Gil, junior React developer after a bootcamp | Spain (Valencia), CV in English, About you in Spanish | `cv.txt`, `history.txt` | Junior against the senior roles a word brings in; an About you in another language than the CV. |
| `data-analyst` | Priya Nair, data analyst, SQL and Power BI, 3 years | Netherlands (Rotterdam), English; Dutch A2 | `cv.txt`, `cover_letter.txt` | "sql" in every developer's posting; postings that need Dutch. |
| `project-manager` | Gareth Lewis, IT project manager in insurance, 9 years | UK (Stockport), English | `cv.txt`, `history.txt` | "Project manager" in construction, defence and pharma, and an About you that says he is not one of those. |
| `account-executive` | Niamh Brennan, B2B SaaS account executive, 5 years | Ireland (Dublin), English | `cv.txt`, `cover_letter.txt` | "Sales" in every kind of posting; sales engineers, SDRs and enterprise roles around her level. |
| `accountant` | Seun Adebayo, ACCA part-qualified management accountant | UK (Birmingham), English | `cv.txt` | "Finance" everywhere; roles that need the full qualification she is four exams from. |
| `mech-graduate` | Ellie Thompson, graduate mechanical design engineer | UK (Sheffield), English | `cv.txt`, `cover_letter.txt`, `history.txt` | "Engineer" in software and electrical titles; senior design roles a year out of university. |
| `vehicle-tech` | Liam Fletcher, Level 3 vehicle technician and MOT tester | UK (Nottingham), English | `cv.txt` | A short list in a trade with its own words (MOT, IMI, ADAS). |
| `cnc-operator` | Tóth Gábor, CNC machine operator in an automotive plant | Hungary (Győr), Hungarian | `cv.txt` | A Hungarian CV the CV reader finds no titles or years in; operator jobs in other industries. |
| `recruiter` | Katarzyna Lewandowska, volume recruiter for logistics and manufacturing | Poland (Wrocław), Polish | `cv.txt`, `history.txt` | A Polish CV whose "angielski — B2" the CV reader does not know; "hr" in every IT posting; IT recruitment she says is not for her. |
| `claims-handler` | Danielle Okafor, motor claims handler, contact centre before | UK (Sunderland), English | `cv.txt` | "Insurance" and "customer service" in thousands of postings, almost none of them claims. |
| `paralegal` | Rhiannon Price, residential conveyancing paralegal, studying for the SQE | UK (Cardiff), English | `cv.txt`, `cover_letter.txt`, `history.txt` | Solicitor roles one word apart: "ideally qualified" against "must be qualified". |
| `transport-planner` | Sven de Vries, road transport planner | Netherlands (Tilburg), Dutch | `cv.txt` | "Transportplanner" written as one word against "transport planner" as two. |
| `hotel-reception` | Giulia Bianchi, hotel receptionist, 7 years, Italian, English, German | Italy (Florence), Italian | `cv.txt` | "Hotel" brings in chefs and housekeepers; an Italian CV against Italian and English postings. |
| `site-manager` | Martin Kearney, construction site manager, 14 years | UK (Lisburn), English | `cv.txt` | "Project manager" brings in IT; a motorway services "site manager" that is retail. |
| `care-worker` | Grace Mensah, care home support worker, wants senior carer | UK (Leicester), English | `cv.txt`, `history.txt` | An About you that says "I'm not a nurse", and nursing postings in the list. |
| `housekeeper` | Andreea Popescu, hotel room attendant, Romanian | UK (London), English | `cv.txt`, `history.txt` | A short CV in plain English; supervisor roles she does part of already. |
| `barista` | Callum Byrne, barista and Saturday shift lead | Ireland (Dublin), English | `cv.txt` | "Coffee" and "cafe" in many kinds of posting; a CV with no headings. |
| `store-manager` | Sandra Whitfield, fashion store manager, 14 years | UK (Leeds), English | `cv.txt` | Area manager and assistant manager roles either side of her level. |
| `logistics` | Michał Kowalczyk, logistics and forwarding specialist | Poland (Poznań), Polish | `cv.txt` | A Polish CV against English and Polish supply-chain postings. |
| `maintenance` | Nagy László, maintenance technician in an automotive plant | Hungary (Kecskemét), Hungarian | `cv.txt` | Maintenance electrician and PLC roles beside his mechanical work. |
| `hr-advisor` | Fiona McLeod, HR advisor, CIPD Level 5 | UK (Glasgow), English | `cv.txt` | "HR" in every posting; HR business partner roles a step up. |
| `kundenservice` | Sabine Wagner, customer service in an energy company | Germany (Cologne), German | `cv.txt` | A German CV; customer service postings in English that need fluent English. |
| `underwriter` | Agnieszka Wróbel, commercial property underwriter | Poland (Warsaw), English | `cv.txt` | "Insurance" in thousands of postings; other lines of underwriting. |
| `it-support` | Josh Patel, 2nd line IT support technician | UK (Coventry), English | `cv.txt` | Service desk against systems engineer and developer roles. |
| `civil-engineer` | Hamza Ali, highways and drainage civil engineer | UK (Birmingham), English | `cv.txt`, `history.txt` | He searches "engineer": a list of nearly 2,000, almost all software. |
| `cuoco` | Marco Esposito, chef de partie in Italian restaurants | Italy (Rome), Italian | `cv.txt` | An Italian CV with school English; hotel kitchens and pastry roles. |
| `events` | Olivia Grant, corporate events coordinator | UK (Manchester), English | `cv.txt`, `history.txt` | "Events" in a thousand postings' text; event manager a step up. |

## Added for the fit score's second held-out set (2026-11-16, night)

Twelve more people, made up the same way, as the fit score's second held-out set: what each would search for is in `scripts/cvlab/fit/people.json`. Seven are in trades the panel did not have; the other five are trades it had, in another country and language, and six write their CV in a language other than English.

| Folder | Who they are | Country, language | Files | What the case is there to show |
|---|---|---|---|---|
| `security-officer` | Craig Mortimer, security supervisor on a distribution centre after 22 years in the Army | UK (Colchester), English | `cv.txt` | A CV in capitals, with SIA licences and their expiry dates; he wants supervisor or manager roles. "Security officer" is also the end of "information security officer". |
| `dental-nurse` | Megan Hardy, 20, trainee dental nurse a year into her diploma | UK (Norwich), English | `cv.txt`, `cover_letter.txt` | A trainee not yet registered with the GDC, which a qualified dental nurse must be. Why she is moving, a fixed-term post ending in January, is only in the letter. |
| `lagerist` | Dennis Hoffmann, warehouseman and forklift driver, a baker until a flour allergy | Germany (Dortmund), German | `cv.txt`, `zeugnis.txt` | A short CV with typos, a change of trade and a gap. The interim reference adds what the CV leaves out: the site closes in March 2027, and he plans the early shift when the shift leader is away. |
| `delivery-driver` | Mantas Petrauskas, Lithuanian multi-drop van driver, wants delivery or bus work | Ireland (Dublin), English | `cv.txt` | A CV with no headings, in plain second-language English. He holds category B only; a bus needs a D licence, which he says he would train for. |
| `teaching-assistant` | Louise Armstrong, Level 3 primary teaching assistant after a career break | UK (Newcastle), English | `cv.txt`, `history.txt` | Loose and missing dates around a six-year break. The About you adds term-time only, no car, not an HLTA and no degree. "Teaching assistant" is also a university title (graduate teaching assistant). |
| `payroll` | Justyna Pawlak, payroll specialist at an outsourcing firm, 1,100 people a month | Poland (Łódź), Polish | `cv.txt` | A careful Polish CV with figures, ending in the RODO consent line; she reads postings in Polish and English. |
| `elektromonteur` | Bilal El Idrissi, 22, installation electrician after an MBO 3 by work and study | Netherlands (Utrecht), Dutch | `cv.txt` | A young tradesman's short CV with VCA and NEN 3140. "Monteur" also names fitters and mechanics in other trades. |
| `commessa` | Alessia Marchetti, part-time sales assistant in a fashion shop | Italy (Turin), Italian | `cv.txt` | The old European CV form, with date of birth, nationality and the privacy line. "Commessa" also means a job order, as in "responsabile di commessa" in engineering and construction postings. |
| `ugyfelszolgalat` | Kovács Bence, English-language customer service agent | Hungary (Debrecen), Hungarian; About you in English | `cv.txt`, `history.txt` | Years only for dates and an unfinished degree. The About you, in another language than the CV, rules out sales, outbound calls and German-speaking roles. |
| `administrativa` | María del Carmen Ruiz Navarro, 52, accounts administrator for 26 years, out of work since the firm closed | Spain (Zaragoza), Spanish | `cv.txt`, `history.txt` | A Spanish CV with date of birth; one firm for most of a career, then a gap. The About you says she has never done payroll or used SAP. |
| `plumber` | Steve Harrop, 58, Gas Safe plumbing and heating engineer, self-employed since 2009 | UK (Hull), English | `cv.txt` | Over 40 years in the trade with the earliest jobs undated; self-employed and looking to be employed again. No heat pump or renewables qualifications. |
| `social-worker` | Aisling Moran, senior social work practitioner in child protection, wants medical social work | Ireland (Limerick), English | `cv.txt`, `cover_letter.txt`, `history.txt` | A careful CV in a regulated profession and a move to another branch of it. The letter says plainly which hospital work she has not done. |

## Added for the fit score's third held-out set (2026-11-17)

Twelve more people, made up the same way, as the fit score's third held-out set: what each would search for is in `scripts/cvlab/fit/people.json`. All twelve are in trades where a licence, registration, card or recognised qualification usually matters, and each stands somewhere different with theirs: registered, still training, part-qualified, a helper's qualification only, a certificate lapsed, the basic site card without the tickets. Six write their CV in a language other than English.

| Folder | Who they are | Country, language | Files | What the case is there to show |
|---|---|---|---|---|
| `pharmacy-technician` | Gemma Thornbury, GPhC-registered pharmacy technician on hospital wards, 14 years in pharmacy, wants primary care | UK (Southampton), English | `cv.txt`, `cover_letter.txt` | A careful CV with figures and the registration number under her name. The letter says she has never worked in a GP practice or used its systems. "Pharmacy" postings are also for pharmacists, dispensers and counter assistants. |
| `healthcare-assistant` | Ryan Doherty, Band 3 healthcare assistant on an acute medical unit, a gym manager until 2020 | UK (Liverpool), English | `cv.txt`, `history.txt` | Loose dates ("summer 2020", "approx 2009") and a change of career, with the Care Certificate in passing. He wants a trainee nursing associate place; the About you says he is neither a registered nurse nor a nursing associate, and does not cannulate or give medicines. |
| `nursery-practitioner` | Leah Bannister, 21, nursery practitioner with Level 2, half way through a Level 3 apprenticeship | UK (Northampton), English | `cv.txt`, `history.txt` | A cliché personal statement and a job with no dates. Many practitioner and room leader postings ask for a full Level 3. The About you adds that she has no maths GCSE and does not drive. |
| `apprentice-electrician` | Owen Pickering, 22, final-year apprentice electrician, 18th Edition passed | UK (Preston), English | `cv.txt` | NVQ Level 3 unfinished and the AM2S not taken: not yet the qualified electrician most "electrician" postings ask for. His employer is retiring, so he needs another to finish with. |
| `accounts-assistant` | Eimear Fahy, accounts assistant at a medical device maker, ACCA 8 of 13 | Ireland (Galway), English | `cv.txt` | A careful CV, practice then industry, with the exam count only under Education. Accountant postings that need the full qualification sit above her. |
| `kierowca` | Dariusz Sadowski, 47, international C+E driver with kod 95 and ADR, a car mechanic before | Poland (Biała Podlaska), Polish | `cv.txt` | A Polish driver's CV with date of birth, the licences under "Uprawnienia" and the RODO line. "Kierowca" also names van, bus and forklift drivers ("kierowca wózka widłowego"). |
| `pflegehelferin` | Tanja Brinkmann, 47, Altenpflegehelferin with the one-year training, a hairdresser before | Germany (Bielefeld), German | `cv.txt`, `history.txt` | A German table CV with date of birth, a family gap and a change of trade. Many "Pflege" postings want an examinierte Pflegefachkraft; the About you says she is not one and wants no more night shifts. |
| `heftruckchauffeur` | Stijn Hermans, forklift and reach truck driver, a year across the border in Germany | Netherlands (Venlo), Dutch | `cv.txt` | A short CV with typos and lower-case headings. His VCA has lapsed, which Dutch warehouse postings often ask for. He reads Dutch and German postings. |
| `oss` | Rosa Elvira Quispe Mamani, OSS in a long-stay clinic, born in Peru | Italy (Bologna), Italian; About you in Spanish | `cv.txt`, `history.txt` | The old Europass form with date of birth and the language grid. Her Peruvian nursing diploma is not recognised in Italy, so "infermiere" postings are out; the About you, in Spanish, says so and asks for a permanent contract. |
| `villanyszerelo` | Farkas Csaba, 51, electrician on industrial and residential installations | Hungary (Székesfehérvár), Hungarian | `cv.txt` | A CV typed in capitals, with date of birth, three years in Austria and a year out of work. Electrical engineer and maintenance postings sit beside his trade. |
| `vigilante` | Antonio Jesús Moreno Castillo, licensed security guard (TIP) for eight years, a waiter before | Spain (Málaga), Spanish | `cv.txt` | A Spanish CV with date of birth and a change of trade. "Seguridad" also means health and safety at work and IT security. |
| `groundworker` | Tyler Haworth, 25, groundworks labourer with a green CSCS card and no plant tickets | UK (Wigan), English | `cv.txt`, `reference.txt` | No headings, typos, and six months off with a broken ankle. Plant operator postings need tickets he does not have. The reference from his last employer confirms his dates and work. |

## Postings for the letters' held-out set (2026-11-18)

Fourteen of the people above were given one bench posting each, so that a cover letter wording can be read on people
it was not tuned on. Each is the posting the fit evaluation's readers labelled that person's best fit (out of 10), from
the postings drawn for them there. With the bench's own two non-English people (`konyvelo`, `elektriker`), that is 18
postings in 16 trades and five languages. Read live against a candidate wording once, at the end of a series; nothing is
tuned on them.

| Folder | Posting fixture | The job | Fit label |
|---|---|---|---|
| `paralegal` | `a1-personnel-conveyancing-paralegal` | Conveyancing Paralegal, A1 Personnel (St Albans, England, United Kingdom) | 10 |
| `payroll` | `adecco-payroll-administrator-f-m` | Payroll Administrator (f/m), Adecco (Wroclaw Metropolitan Area) | 9.5 |
| `pflegehelferin` | `alloheim-senioren-residenzen-se-pflegefachassistenz-m-w-d` | Pflegefachassistenz (m/w/d), Alloheim Senioren-Residenzen SE (Rheinfelden (Baden), Baden-Württemberg, Germany) | 10 |
| `kundenservice` | `bosch-group-mitarbeiter-kundenservice-f-r-krankenkassen-und` | Mitarbeiter Kundenservice für Krankenkassen und weitere Themen (w/m/div.), Bosch Group (Magdeburg, DE) | 10 |
| `site-manager` | `dara-people-ltd-construction-manager` | Construction Manager, DARA PEOPLE LTD. (Oxford, England, United Kingdom) | 8 |
| `vehicle-tech` | `j-petty-motors-vehicle-mechanic` | Vehicle Mechanic, J Petty Motors (Goole, England, United Kingdom) | 10 |
| `hr-advisor` | `mediq-uk-hr-resourcing-advisor` | HR & Resourcing Advisor, Mediq UK (Castle Donington, England, United Kingdom) | 8 |
| `housekeeper` | `merlin-entertainments-housekeeping-room-attendant` | Housekeeping - Room Attendant, Merlin Entertainments (Windsor, England, UK) | 10 |
| `hotel-reception` | `minor-hotels-europe-and-americas-receptionist-nh-collection` | Receptionist - NH Collection Torino Santo Stefano, Minor Hotels Europe and Americas (Turin, Piedmont, Italy) | 10 |
| `pharmacy-technician` | `montu-uk-accuracy-checking-pharmacy-technician-full-time` | Accuracy Checking Pharmacy Technician (Full-time), Montu UK (Winnersh) | 10 |
| `nursery-practitioner` | `n-family-club-early-years-educator` | Early Years Educator, N Family Club (Maidenhead, England, United Kingdom) | 10 |
| `care-worker` | `rushcliffe-care-limited-support-worker-beaumanor-beaumanor-c` | Support Worker - Beaumanor – Beaumanor Care Home, Rushcliffe Care Limited (Loughborough, England, UK) | 10 |
| `plumber` | `sureserve-heating-engineer` | Heating Engineer, Sureserve (Birmingham, England, UK) | 10 |
| `transport-planner` | `vnom-we-get-the-job-done-transportplanner-binnenland` | Transportplanner Binnenland, VNOM \| We get the job done (Bleiswijk, South Holland, Netherlands) | 10 |

## Every letter-test person has an About you (2026-11-19)

The owner: the tests must be fair, each person like a real account, "about you sections just like on the app".
Of the 25 people the letter tests use (the nine panel people and the 16 held out), 9 had a `history.txt`, the
app's "About you". The other 16 got one: warehouse, school-leaver, driver, office-senior, marketing, plumber,
pharmacy-technician, vehicle-tech, payroll (Polish), hr-advisor, site-manager, kundenservice (German),
transport-planner (Dutch), hotel-reception (Italian), konyvelo (Hungarian), elektriker (German). Each is written
as a person types into the box, 65 to 157 words, in the language of their CV, some rough and some careful: what
they want next, what their CV leaves out (a normal day, what they are proud of, a constraint), never an employer
they apply to, and nothing their documents contradict. Where a person's home was far from the jobs they are
tested on, they say they would move (as the nurse, chef and driver already did); the sales assistant's "anywhere
in Greater Manchester" was changed the same way. Letters written before this day were written without them.

## One person with a lot on record (2026-12-10)

The owner: people "will have many cvs and cover letters and a lot in the about you section", and a CV has to be
made from the best of all of it for the job. Nobody in the panel had more than two CVs or a long About you, so
`supply-planner` (Naomi Ashdown, supply planning lead in Leeds, made up like everyone here) has three CVs of
different ages, two cover letters and a 549-word About you typed as people type. The strongest evidence for each
of her two postings (`scripts/cvlab/looks/cv-rich.json`, two real postings: a supply chain planner's and a supply
chain project manager's) is planted in a different document, and the look counts each one:

| Where it is | For the planner's posting | For the project manager's posting |
|---|---|---|
| `cv-2.txt`, the newest, written for project work | | 140 UAT test cases and the cutover weekend of an SAP rollout; a warehouse move on a £240,000 budget; APM PMQ |
| `cv-3.txt`, written for planning | the replenishment forecast for a distribution centre and two 3PL sites | |
| `cv.txt`, from 2019: her last job there still says "Present", and it is the only one that tells her first job | about 25 inbound containers a month; NCRs; £86,000 of unclaimed rebates recovered; CIPS Level 4 | |
| `history.txt` (About you) | peak-week stockouts from 9% to 3% | APM PMQ, and why she took it |
| `cover_letter.txt`, `cover_letter-2.txt` | her 12 largest suppliers' lead time from 74 days to 61 | PRINCE2 Practitioner (March 2024); the go-live readiness meetings she chaired |

Her About you also says what she has not done (a P&L, pharma, automotive, more than basic SQL): a CV that says
one of them is wrong. A CV prompt is not given cover letters (2026-12-10), so the last row's facts can only be
in a CV written by a wording that is.
