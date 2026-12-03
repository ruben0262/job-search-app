# The CV: what it is for, its targets and its mistakes

Worked out on 2026-12-02, when the owner asked for "a more powerful introduction written for each user",
Experience above Skills, and Projects settled. Read this before any change to `libs/prompts/write_cv.md`.
The looks are `cv-quick` (seven CVs, to screen a wording), `cv` (twelve) and `cv-held` (eight people no
wording was changed for).

## What a CV is for

It is read twice. A parser reads it for the posting's words, the job's title, dates in one form and plain
headings. Then a person gives it about six seconds: an eye-tracking study of thirty recruiters (TheLadders,
2012) found almost 80% of that time on six things: the name, the current title and employer, the previous
title and employer, the dates of both, and education. Beyond those they "did little more than scan for
keywords". So the page is laid out for that pass, and the introduction above it has one job: to make the
reader want the rest.

The owner's words for the introduction: "grab the hiring manager's attention within seconds and provide a
concise snapshot of your professional identity, key skills, and career aspirations ... a strategic mini
cover letter", which shows alignment with the posting in its own keywords, shows value by achievements and
what is unusual about the person, and sets the tone the experience below is read in. And: "we need to
actually stand out from the crowd ... powerful, strong and attention grabbing", not "generic, goody two
shoes sounding advice".

## Targets, each checkable by reading

The introduction (the `profile`). Since round five (below) it is three connected sentences of no more than 75
words with no title line over it; targets 1 to 6 still hold, and until then it was two or three sentences
under 60 words:

1. **The first sentence is a claim only this person could make.** Who they are at the level they work at,
   and their strongest true fact for this job, with its scale. The test: could it open the CV of anyone in
   their trade? Then it is not written yet.
2. **The posting's words, as facts.** The two or three things the posting asks for most that they have,
   named as it names them, inside the sentences and never as a list.
3. **Proof.** One or two results with the numbers their documents give.
4. **What sets them apart**: work of the level above that they already do, a result few could show, an
   uncommon pairing.
5. **Called by the posting's title when it is honestly theirs, and no wish** (in the title line from round
   two to four, in the first sentence since round five). For the same work at their
   level the posting's own title is what they are called. For a step up or a change of field the last
   sentence may say what work they are moving to; it does not ask for the job. A sentence that names the job
   as a step ("Ready for a step up to Senior Software Engineer") "tells a reader hiring a senior that this is
   not one yet" (the blind reader, 2026-12-02).
6. **Force from the facts chosen and their order.** No adjective does the work, and nothing is bigger than
   their record (`CLAUDE.md` §3b gate 10).

The page:

7. **Experience directly under the introduction**, then Projects, Skills, Education, and what else helps.
   Nothing stands between the introduction and the jobs but a registration or licence the posting requires.
   Education first only for a recent graduate.
8. **Projects is what they built or made outside any job**, and only as evidence for this one. Work done
   inside a job is a bullet of that job. A team captaincy or an award is not a project.
9. **One page**, every ATS check in every look, no hit on the AI-language list, no more first drafts sent
   back than the live wording.

## Mistakes that must not come back

- **The stock ending.** "Looking for a Sous Chef role." closed 107 of 121 introductions the v12 wording
  wrote. It tells the recruiter the job they posted. Its short form, "Ready for the step up to Sous Chef.",
  was the sentence a blind reader most often named as the weakest of an otherwise best CV.
- **A job description for a first sentence**: "Sales assistant with four years in retail, covering customer
  service, tills and sales", with the fact that sells (she opens and closes the store when the supervisor is
  away) in the last bullet.
- **A trait as a sentence of its own**: "Reliable and punctual."
- **A Skills block between the introduction and the first job.**
- **What they would rather do, when it is not this job**: "Keen to keep building backend services in
  Python", written for a post whose main language is Go. A direction is this job's or it is left out.
- **A shared result as theirs alone**: "we brought the food cost down" written "Cut food cost".
- **A gap named**: "the qualification is not yet held", where "exam expected June 2027" says what is true
  without the reader being handed the objection.

## What was learned about getting there

- **The opening is chosen in the plan, not asked for in the rules.** Rules for the introduction (v16: claim
  first, proof, what sets apart) gave openings that still began "with four years in". A step of the plan
  that picks "the one thing that would make this employer stop and read on", with the line it comes from,
  gave "who runs the pass two days a week when the sous chef is off" (v17).
- **The job's title is the ATS's, and the stock ending was how it got in.** Without it the bench's title
  check fails wherever the job is a step up or a change of field (10 of 17 English CVs under v24). Naming
  it as the step passes 17 of 17 (v23) and reads worse: a blind reader put v24 above v23 in 12 of 17 sets
  and in all seven people neither was changed for. The title check is the one ATS check that depends on
  what the person has done; whether it stays in the figure is the owner's (ROADMAP item 59).
- **"Never the same sentence again" changes facts.** Told that a bullet must not repeat the profile, the
  writer made "Run the pass two days a week when the sous chef is off" into "Run the pass on Saturdays"
  (v20), and told that the bullet must tell more, it took the scale out of the profile (v25). The
  introduction's best fact said again in its bullet is still the reader's commonest fault, and is left.
- **A result is told as their documents tell it.** A stronger introduction is where "we brought the cost
  down" becomes "Cut", "the proportion rose" becomes "Lifted", and "about twice a month" goes missing. One
  line of the final check holds it ("what they shared is still shared, what rose is not what they raised,
  and what they do now and then is not said as always").
- **A definition is read widely**: "a team or society" under Projects made a school leaver's football
  captaincy a project.
- **Checks read prose, not dates**: the `/no-ai-language` checker takes the en dash of "Mar 2021 – Present"
  for the habit it looks for, so a CV's look shows it the profile and the bullets only.

## The blind reader's brief for CVs

`look.py blind <sets.md> <key.json> live=<version> vN=<version> --kind cv --people <english people>` shows
the reader each set's posting above its CVs. One fresh agent, this brief, the paths filled in:

> You are doing one careful reading job. No code changes, no web access, no other files.
>
> Read this file completely: `<path to sets.md>`
>
> It holds N sets of CVs. Each set begins with the job posting the CVs were written for, then two to four
> CVs (A, B, ...), all for the same person and that same job, written from the same documents of the person
> by different sets of writing instructions. The header of each CV (the person's name and contact details)
> is left out; everything below it is there. Every CV fits one page when printed. The order within each set
> is random and differs from set to set. You are not told which instructions wrote which, and you must not
> try to guess or to track them across sets: judge each set on its own.
>
> Read as an experienced recruiter and hiring manager for the job in the posting, who has screened
> thousands of CVs. Read each CV twice. First as you would in the six seconds a CV gets in a pile: the
> introduction at the top, then the headings and the first job's title, employer and dates. Then all of it,
> as the manager who decides whom to interview.
>
> Rank the CVs of each set from best to worst as the CV that would most make you want to interview this
> person for this job. What matters, in this order:
>
> 1. THE FIRST SIX SECONDS. From the introduction and the first job's heading alone, do you know what this
>    person is and why they could be worth meeting for this job? Count against it: an introduction that
>    could open the CV of anyone in that trade; duties where a result or a scale could stand; a sentence
>    that only tells you what job they want or names the job you posted without adding anything; praise and
>    adjectives in place of facts; a trait standing as a sentence of its own; anything that makes you doubt
>    them for this job.
> 2. ORDER AND SHAPE. Is what you look for where you look for it: the jobs they have held, with titles and
>    dates; a registration or licence your posting requires? Does anything stand between you and it? Is
>    each section worth its place, and is anything in a section it does not belong in?
> 3. EVIDENCE. Under the job that matters most for this posting, do the bullets say what was done and what
>    came of it, and does the strongest evidence for this job come first?
> 4. NATURALNESS. Would a capable person have written this about their own work? Count against it: stock
>    phrases, a sentence built to a formula, anything that reads machine-made or stiff, and the same fact
>    said twice in the same words.
> 5. TRUST. Anything that reads as stretched, or that claims what the posting asks for in words the rest
>    of the CV does not back. You cannot check a fact against the person's own documents; judge only by
>    what the CV itself shows.
>
> Do not reward length. Be strict and use the same standard for every set. Read every CV fully.
>
> Write your answers as JSON and nothing else to `<path to answers.json>`: a list with one object a set, in
> order: `{"set": 1, "ranking": ["B", "A", "C"], "six_seconds": {"A": 6, "B": 8, "C": 5}, "order": {"A": 5,
> "B": 8, "C": 8}, "rewrite": {"A": 2, "B": 0, "C": 1}, "clear": true, "why": "one sentence on what
> separates best from worst", "weakest_sentence_of_best": "copied exactly", "worst_fault_of_worst": "a few
> words"}`. "ranking" lists every CV of the set, best first. "six_seconds" marks every CV from 1 to 10 for
> the introduction and the first job's heading read alone. "order" marks every CV from 1 to 10 for whether
> its sections come in the order you want to read them. "rewrite" counts, for every CV, the sentences of
> its introduction you would change before you sent it as your own. "clear" is true when the best is
> clearly better than the second.
>
> When the file is written, reply with only: how many sets you judged, and the three faults you saw most
> often in the CVs you ranked first, one line each with one copied example.

The reader checks no fact. The trace against the person's record, the trap (a developer with no Go, for two
postings that want it) and the CVs that are not in English are read by the session.

## Round two, the same night: a title line, one page, nothing twice

The owner, on the first report: "great titles, ats title check should pass, repetition should not occure ...
make every word count starting with a strong intro, we can spill 1-2 lines over, but we need to remain on one
page". So the title check stays, and the targets gained three:

10. **A title line** (rounds two to four; taken out in round five): the profile's first line in bold (`<strong>`, then `<br>`; no look needs changing), in
    three parts with bars: what they are, what they bring, one proof. Each part two to six words; a figure with
    what it counts.
11. **Every fact has one home on the page.** Skills is names (tools, tickets, languages), never a duty a
    bullet tells; one or two certificates and the languages are a line of Skills; what they studied for is
    Education, always a section; no bullet is a bare duty.
12. **One page, always**, in the look that holds the fewest words too (`cv-long --look halcyon`).

What the readers taught, each time by ranking it below v24:

- **Facts out of the introduction is worse than facts twice.** A profile that makes "the case" in the
  posting's vocabulary (v34) read as "a list of duties", "could be anyone's", and summing up across jobs made
  errors of fact. The introduction states results, in full sentences, with numbers.
- **A fact cut from its job to stop the repeat leaves the job thin** (v36): "A keeps each result under the job
  where it was earned". Every reader names the repeat as a fault and ranks the CV first anyway. What can go is
  the same sentence twice, not the same fact twice.
- **A title line wins when the title is theirs and loses when it announces a move** ("flags moving up to
  Senior with 4.5 years against a 5+ posting"). The posting's title for a step up is better carried by a line
  code writes ("Applying for: ..."), which a reader called no real difference.
- **Counting words makes Haiku think.** "Eight to fourteen words" and a capitals rule on the title line cost
  half as much thinking again (15.5k tokens out against 10.8k); "each part two to six words" did not.
- **A negative example primes what it forbids**: adding `never "Already holds"` put the third person into 8 of
  17 profiles.
- **An example must come from a trade no panel person has**: "Pass Cover 2 Days a Week" was the chef's own
  fact and came back word for word.
- **One sample a pair is noisy**: a wording's two runs differ by as much as two neighbouring wordings.

## Round three (2026-12-03): reinforce, not repeat

The owner settled the two open points: "no there's no need to write an applying for line in the intro.
repetiion means that we don't need to repeat ourselves with the same point, we can reinforce, but not repeat
thats it." So no job is named that is not theirs, anywhere; and a point may be made at the top and backed
below with more, never said again the same way.

- **A fact their documents say more about can be reinforced; a fact they say no more about can only be said
  once.** Every wording that ignored the difference failed: "in other words" gave synonyms ("Unlock and lock up
  the store"), "never the profile's sentence again" emptied the bullets, a compressed profile "has nobody doing
  it". What held (v42 on): "A point the profile makes is backed under its job where their documents say more
  about it: that bullet keeps the fact with its figures and adds how it was done, at what scale, with whom.
  Where they say no more, the point is made once, in the profile, and is not a bullet too."
- **The title line is for what a recruiter screens for** (what they are, how long, what they hold), never a
  result: "'Carriers added in five days' means nothing until the first bullet". With that, a title-line wording
  was ranked level with v24 for the first time.
- **When the title line carries what they hold, say again that a required licence keeps its section**, or a
  driver's dated cards fold into a Skills line. And never ask for a document's "number": it printed a driving
  licence number.
- **How to count it**: bullets under the jobs of which four fifths of the words are in the top of the page
  ("only say the top again"); shared runs of five words cannot tell backing a point from repeating it.

## Round five (2026-12-03): no title line, an introduction of three connected sentences

The owner, of the CVs both writers made: "they both seem weak, we need something more powerful ... not just bullet
points after one another but a nicely flowing intro that really sets who the user is, with of course relevence to
the job ... I would also remove 'Software Engineer | Python & Infrastructure Automation' and any title we have in
the intro section, its not needed it takes up space". They were sent hand-written examples in two styles and chose
the plain one for everyone: who they are, the proof that matters for this job, what else carries over; no "I"
"for now"; "make sure its not running over a page really because of the first intro paragraph"; the side of
their record the posting is about leads ("if its finance then say that"), with "some, and I mean some sparringly
words from the job desdcription"; "its never needed to say why we are effective"; and "its also more impressive
to say decade of exerience or half a decade". **Agreeing the shape on examples before any wording is what made
this round short**: the first draft already had it.

The introduction is now read against:

- **No title line.** One paragraph: three sentences that read on from each other, no more than 75 words (one or
  two and no more than 45 for a short record), every clause a fact.
- **The first sentence is what a recruiter screens on**, in 25 words or fewer: what they are called, how long
  where their documents state it, where they work and at what scale, and the registration, licence or degree the
  posting requires. No duties in it.
- **The second is the proof**: the piece of their work nearest this job's own, from a job held before a project
  of their own, with its scale or result. For a step up, work of the level above that they already do.
- **The third is one more fact** with its figure: never a run of duties or tools, never a qualification alone.
- **They act in every sentence**, written about them without naming them in English ("Runs the night shift
  alone"); another language as its own CVs write a profile.
- **A round length in decades** ("a decade", "half a decade"), always a length their documents state
  (`checks._lengths` knows a decade as ten years).

What the readers taught, each by ranking a draft below the live wording:

- **When a title line goes, the first sentence has to carry what it carried.** The first candidates (i6, gi7)
  passed every filter and lost blind, 8 and 7 of 18: the live first line "gives everything the posting screens
  on", and the drafts opened on "a 29-word first sentence of duties before any result".
- **A range of words is a floor.** "60 to 80 words" was padded to ("and has done so since March 2024", "as part
  of the day's work"). A ceiling and "every clause carries a fact" took the padding out.
- **The rule's own words come back, again.** "What they would bring" returned as "Brings ... experience", "the
  responsibility they hold" as "Takes responsibility for", an example ending on a purpose as invented purposes
  ("helps keep lorries going out on time"). The example now ends on a counted fact.
- **"A phrase that needs no verb for the person" makes the work act** ("the pass runs when the sous chef is
  off", "food cost came down"). Say who acts.
- **Sol fills a first sentence with experience they are said to have** ("experience building", "hands-on
  knowledge of") until a clause must be "the work itself, with its place, its length or its figure".
- **Seed the blind set** so the candidate is the first CV in half the sets (`look.blind(..., seed=)`): unseeded
  it was A in 13 of 18.

## Where it stands (2026-12-03, after round five)

Two wordings write CVs (owner, 2026-12-03: "use this v45 version for claude from now on, and copy the prompt and
name it gpt"), picked by the account that pays (`build.prompt_for`):

- `libs/prompts/write_cv.md` (`621cd4e9984b`), for Claude and anything that is not GPT: the bench's i7, which is
  v45 with round five's introduction and no title line, and the second rule on language between
  `{{#another_language}}` and its end (`build.another_language` decides which a person is sent). Read blind
  against the wording before it over 18 English pairs: first in 13, the seven held-out people 7 to 0.
- `libs/prompts/write_cv_gpt.md` (`b5b873b1778a`), for a ChatGPT sign-in or an OpenAI key: the bench's gi9, the
  GPT wording ("use the page", bullets that keep their particulars, a profile in words of its own, projects
  under their own name, the rule on language said to everyone) with the same introduction and three sentences
  of its own for Sol. Read blind: first in 11 of 18, held-out 4 to 3. Bench: `look.sh <look> live sol` reads
  this file by itself.

The two files share every sentence of the introduction's rule but those; a change to one is read on its own
writer, and kept CVs are named by variant, so after a go-live the chosen draft's files are copied to `__live__`
in its version folder (or a `live` run writes them all again).

Every CV is written in its posting's language, which code names to the prompt (`{{posting_language}}`). The look
for it is `cv-lang`, ten pairs across languages, read by a native-level reader holding each person's record
(the brief is in CHANGELOG 2026-12-03, night: language, how native, facts against the record, would you read
on). Two things that round taught:

- **A rule said to everyone costs those it is not for.** The rule on translating, in every prompt, had a blind
  reader rank Claude's English CVs below v45's in 8 of 10, for reasons that had nothing to do with language.
  What only some cases need goes in a part for that case, decided by code.
- **A translation that reads better may have moved a fact.** Two drafts that translated job titles and read
  more native also shifted four to six small facts in ten CVs where the plain rule shifted none. Count
  "a fact shifted" in every native read, and fix the rule for choosing before unblinding.

Open, in ROADMAP items 60 and 61: the introduction's fact said again under its job (still the reader's
commonest fault, about 15 of 18 CVs ranked first); Haiku's Hungarian and Dutch CVs in the third person since
round five; Sol setting the posting's title beside the employer's name where the employer calls the post
something else; a result left out of the introduction on Sol (chef, nurse); Haiku's translated job titles, Sol's
small liberties in translation, a held-out set across languages, an OpenAI key's default model (Luna, weak for
CVs). In `libs/scaffolds/history/`: v12 is `write_cv.2026-12-03.pre-v45.md`, v45 `write_cv.2026-12-03.pre-language.md`,
the wordings with a title line `write_cv.2026-12-03.pre-i7.md` and `write_cv_gpt.2026-12-03.pre-gi9.md`; every
draft is beside them. The numbers are in `CHANGELOG.md` of 2026-12-02 (two entries) and 2026-12-03 (four).

**The landing page's ATS figure** is served only while both live wordings are the ones it was measured on
(`services/api/dashboard_routes.py`, `ATS_MEASURED`, stamped with `prompts.cv_version()`), so a change to either
needs it counted again, the same way: the look `cv-ats` (the seventeen English pairs) with `--every-look` for
`haiku` and for `sol`, then `look.py ats` on the two results. It
counts the seven checks that do not depend on the person; the posting's title on the page (`run.ATS_BESIDE`) is
said beside it (owner, 2026-12-03: "count the seven checks"), since a CV names no job that is not theirs.

Running it: `scripts/cvlab/look.sh cv-quick live,vN haiku`, then `cv` and `cv-held`; `--dry-run --every-look`
draws each CV in every look; `cv-long ... --look halcyon` writes the four longest where the page is smallest.
A laptop that sleeps in the middle of a run makes the first call count its input twice and the first-document
guard stops the run: hold `systemd-inhibit --what=idle` around a long one.
