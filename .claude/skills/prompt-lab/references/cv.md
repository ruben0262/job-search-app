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
words with no title line over it; round six (below, offered and not yet live on 2026-12-09) makes it two
sentences with a line; targets 1 to 6 still hold, and until round five it was two or three sentences under 60
words:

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
> thousands of CVs and is looking for the most capable people in the market. Read each CV twice. First as you would in the six seconds a CV gets in a pile: the
> introduction at the top, then the headings and the first job's title, employer and dates. Then all of it,
> as the manager who decides whom to interview.
>
> Rank the CVs of each set from best to worst as the CV that would most make you want to interview this
> person for this job. What matters, in this order:
>
> 1. THE FIRST SIX SECONDS. From the introduction and the first job's heading alone, do you know what this
>    person is and why they could be worth meeting for this job? Is it strong, to the point and about this
>    job: the highest level they work at, the scale, their best results? Count against it: an introduction that
>    could open the CV of anyone in that trade; duties where a result or a scale could stand; a sentence
>    that only tells you what job they want or names the job you posted without adding anything; praise and
>    adjectives in place of facts; a trait standing as a sentence of its own; anything that makes you doubt
>    them for this job.
> 2. THE INTRODUCTION AS A PIECE OF WRITING. Read it aloud. Is it one connected summary of who this person
>    is at work, written for this job, each sentence starting from the one before and a result told with the
>    work that got it? Or is it notes: a label, then facts each in a short sentence of its own, most opening
>    on a bare verb as a bullet does, which could be read in another order or moved under a job as bullets?
>    Count against it too: a linking phrase that is only there to link ("Additionally", "Alongside this"), a
>    word that only points back ("there"), an unrelated fact joined on at the end with "and", a
>    sentence that argues why they suit the job, a sentence with no fact in it, the work doing itself with
>    nobody acting ("food cost came down"), and a last sentence that is a leftover (when they can work, an
>    old job's duties, a list).
> 3. ORDER AND SHAPE. Is what you look for where you look for it: the jobs they have held, with titles and
>    dates; a registration or licence your posting requires? Does anything stand between you and it? Is
>    each section worth its place, and is anything in a section it does not belong in?
> 4. EVIDENCE. Under the job that matters most for this posting, do the bullets say what was done and what
>    came of it, does the strongest evidence for this job come first, and is what the introduction claims
>    backed there?
> 5. NATURALNESS. Would a capable person have written this about their own work? Count against it: stock
>    phrases, a sentence built to a formula, anything that reads machine-made or stiff, a slip of grammar,
>    and the same fact said twice in the same words.
> 6. TRUST. Anything that reads as stretched, or that claims what the posting asks for in words the rest
>    of the CV does not back. You cannot check a fact against the person's own documents; judge only by
>    what the CV itself shows.
>
> Do not reward length. Be strict and use the same standard for every set. Read every CV fully.
>
> Write your answers as JSON and nothing else to `<path to answers.json>`: a list with one object a set, in
> order: `{"set": 1, "ranking": ["B", "A", "C"], "six_seconds": {"A": 6, "B": 8, "C": 5}, "summary": {"A": 4,
> "B": 8, "C": 6}, "notes": {"A": true, "B": false, "C": false}, "faults": {"A": 2, "B": 0, "C": 1}, "order": {"A": 5,
> "B": 8, "C": 8}, "rewrite": {"A": 2, "B": 0, "C": 1}, "clear": true, "fault_of_best": "the one fault you
> would still mend in the best CV's introduction, in a few words, or none", "why": "one sentence on what
> separates best from worst", "weakest_sentence_of_best": "copied exactly", "worst_fault_of_worst": "a few
> words"}`. "ranking" lists every CV of the set, best first. "six_seconds" marks every CV from 1 to 10 for
> the introduction and the first job's heading read alone. "summary" marks every CV's introduction from 1 to
> 10 as a piece of writing: 10 is one connected, strong summary of this person for this job, 1 is separate
> facts in a row. "notes" is true for a CV whose introduction reads as notes (separate facts set one after
> another, as point 2 describes) and false where it reads as one connected summary. "faults" counts, for
> every CV, the faults of points 1 and 2 you find in its introduction (0 when it has none). "order" marks
> every CV
> from 1 to 10 for whether
> its sections come in the order you want to read them. "rewrite" counts, for every CV, the sentences of
> its introduction you would change before you sent it as your own. "clear" is true when the best is
> clearly better than the second.
>
> When the file is written, reply with only: how many sets you judged, and the three faults you saw most
> often in the CVs you ranked first, one line each with one copied example.

The reader checks no fact. The trace against the person's record, the trap (a developer with no Go, for two
postings that want it) and the CVs that are not in English are read by the session.

**How strict the count of faults is**: the same readers found 2.0 to 2.3 faults in each of the three
introductions the owner approved by hand, and 2.3 to 2.7 in a live one. A count of none is not a bar a real
introduction clears with this reader; a candidate is read against those two figures, and against the faults
it names.

The second criterion and its mark are of 2026-12-09 (round six, below); the reader looking for "the most
capable people", "strong, to the point and about this job", the word that points back, the fact joined on,
the introduction backed under its job, and the count of faults are of round seven, the same day. Until then the brief said nothing of
how the introduction reads, its first criterion rewarded a dense first line, and the wordings it ranked first
were the ones whose introductions the owner then called "3 random bullet points or facts about the user".

## The introductions alone

Where the question is the introduction and nothing else, `look.py blind ... --kind cv --intro` shows the
reader each set's posting (cut to 1,200 characters) and the introductions only. It is a small read (about 40
sets fit one reader with room to spare) and it answers what a whole-CV ranking cannot: whether each
introduction is a summary or notes. The whole-CV read still decides whether a wording is offered. One fresh
agent, this brief:

> You are doing one careful reading job. No code changes, no web access, no other files.
>
> Read this file completely: `<path to sets.md>`
>
> It holds N sets. Each set begins with a job posting, cut short, then two or more introductions (A, B, ...):
> the paragraph that opens a CV, under the person's name and above their jobs. All of a set's introductions
> are for the same person and that same job, written from the same documents of the person by different sets
> of writing instructions. Nothing else of the CV is shown. The order within each set is random and differs
> from set to set. You are not told which instructions wrote which, and you must not try to guess or to track
> them across sets: judge each set on its own.
>
> Read as an experienced recruiter and hiring manager for the job in the posting, who has screened thousands
> of CVs, and as a careful editor. Read each introduction aloud in your head.
>
> For every introduction answer four things.
>
> 1. "notes": true or false. An introduction is a SUMMARY when it is one connected paragraph about who this
>    person is at work: its sentences start from one another and it could not be cut up. It is NOTES when it
>    is separate facts set one after another: a label, then statements each in a sentence of its own, which
>    read like the bullets of a CV with the dots taken off. True when it reads as notes.
> 2. "swap": true or false. Could any two of its sentences change places without the paragraph reading any
>    differently? (One sentence alone: false.)
> 3. "flow": 1 to 10, how well it reads as one piece of writing.
> 4. "strength": 1 to 10, how much it makes you want to read the CV under it for this job: what this person
>    is, at what level, and what they have done that matters here, in facts. Count against it: praise and
>    adjectives in place of facts; a sentence that argues why they suit the job; a sentence with no fact in
>    it; a linking phrase that is only there to link; the work doing itself with nobody acting; anything that
>    could open the CV of anyone in that trade; anything that reads machine-made or built to a formula.
>
> Then rank the set's introductions from best to worst as the one you would most want at the top of a CV
> sent for this job. You cannot check a fact against the person's own documents: judge what is on the page.
> Do not reward length. Be strict and use the same standard for every set.
>
> Write your answers as JSON and nothing else to `<path to answers.json>`: a list with one object a set, in
> order: `{"set": 1, "ranking": ["B", "A"], "notes": {"A": true, "B": false}, "swap": {"A": true, "B":
> false}, "flow": {"A": 4, "B": 8}, "strength": {"A": 6, "B": 7}, "clear": true, "why": "one sentence on
> what separates best from worst", "weakest_sentence_of_best": "copied exactly"}`. "clear" is true when the
> best is clearly better than the second.
>
> When the file is written, reply with only: how many sets you judged, and the three faults you saw most
> often in the introductions you ranked first, one line each with one copied example.

`look.py unblind` gives each wording's share of "notes" and "swap" (a mean of true and false) beside its
places and marks. **Check the reader first**: a few sets that pair a live introduction with one the owner has
approved for the same person (the three written by hand on 2026-12-03, CHANGELOG of that day). A reader that
calls the approved one notes, or ranks it below, is measuring something else.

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

## Round six (2026-12-09): a summary, not notes. A line, and one full sentence behind it

The owner, of the introductions the round-five wordings write: "its not stitched together nicely so it flows,
its not smooth, its just 3 random bullet points or facts about the user ... it should be an actual high
quality, professional, strong summary about the user for the job they are applying for". On the page: a label,
then two sentences that each open on a bare verb and hold one fact ("Brought food cost ... down from 34% to
29%.", "Trains the two commis ..."), which could change places and are the bullets under them with the dots
taken off. Two bare-verb sentences running in 14 of 27 English introductions on Haiku and 18 of 27 on Sol;
fresh readers called 21 and 22 of 23 "notes".

**Whose gap it was.** The prompt's: three slots ("The second is the proof ... The third adds ... one more
fact"), "Every clause of it carries a fact", and an example of exactly a label and two bare-verb facts. And the
judging's: the reader's brief said nothing of how an introduction reads and its "six seconds" rewards a dense
first line, so in round five it ranked the wordings that wrote notes above the ones that did not, and pulled
the wording away from the examples the owner had approved. The brief above has had its second criterion and
its "summary" and "notes" marks since this round, and is checked each time on the three introductions the
owner approved by hand (`look.py`'s check sets: the live CV, and the same page with that introduction).

The introduction is now read against:

- **It has a line**: the one thing about their work that this job turns on, a plain fact with its scale, found
  in the plan ("who runs the pass two days a week when the sous chef is off"). The first sentence is what a
  recruiter screens on (round five) and then the line, in a clause that follows on.
- **One full sentence stands behind it**: the result that matters most, with how it was got, and with it the
  next thing of theirs this employer would want, taking up what the first sentence named ("there", "that
  ward", "its"). **Two sentences.** No third.
- **They act in both**: each sentence's main verb is theirs; what came of the work follows it, so a result that
  is not theirs alone still has them in it.
- **No sentence could change places with another or be set under a job as a bullet**, no phrase is there only
  to link, and no word for their trade or employer is in it twice.
- Everything round five asked: nothing bigger than their record, no "I", no title line, one page, a few of
  the posting's words, not technical, a change of field said in a clause.

What the readers taught, each by marking a draft as notes or ranking it below:

- **The number of sentences is the shape.** Asked for three, a model writes a label and two facts. In the
  first whole-CV reads the five introductions still called notes were five of the eight with three sentences;
  none of the thirty-eight with two was. "Two or three" is read as three by Haiku about one time in four. This
  was the round's finding, and it took eight drafts to see because every one of them was trying to link three
  sentences.
- **Cohesion asked for as a device comes back as the device.** "Each sentence starts from something the one
  before has just named" gave "There,", "On that platform,", "Alongside that service responsibility,", "As
  part of the store's end-of-day routine, also" at the head of every sentence (s1, gs1), and "no two in a row
  open on a bare verb" gave "On the tills and in the stockroom, has trained". What links a paragraph is that
  its sentences are about one thing, so the wording has to give it one thing to be about.
- **A first sentence that is only a label leaves the rest nothing to stand behind.** Round five took "their
  duties" out of it after readers marked first sentences full of duties; the line is one fact, not duties.
- **"What follows is about it" is read as about the thing**: "The parcel-tracking platform it sits in serves a
  German logistics client". Say that the sentence is what they did there.
- **The truth line takes the person out.** "What rose is not what they raised" was obeyed with "the share ...
  rose" and nobody acting, and "we brought the food cost down" with "food cost came down". The main verb is
  theirs and the result follows it ("Prepared five cohorts ..., in which the share ... rose").
- **A list of joining words invites them**: "where, while, since, by, which, and" gave a "while" between two
  things that only happened in the same job. And asked to join, Sol added a teacher's three and four trainees
  into "seven": figures stay as they give them.
- **The plan chooses the line, so the plan needs the rule's conditions.** With "the one thing this job turns
  on" and without "from a job they hold or have held, before any project of their own", Haiku led the owner's
  own introduction with a project of theirs three times in three.
- **A reader ranks on facts where facts and flow pull apart** (its own words, the first read): a draft that
  flowed and dropped a result lost places. The summary has to keep the result, its figures and how.
- **Read the introductions alone first** (`look.py blind --kind cv --intro`, the brief above): a quarter of the
  cost of a whole-CV read, and it says whether each one is notes. The whole-CV read still decides.

Not mended, and counted by the readers in the CVs they ranked first: an unrelated fact joined to the end of the
second sentence with "and" (about 8 of 26 on Sol); "there" pointing back at the employer (9 of 26 on Sol); the
introduction's result with nothing under its job to back it, or said again there in the same words; the fact
the job turns on left to the introduction while the bullets are duties.

## Round seven (2026-12-09, later): stronger, fewer faults, rarely sent back

The owner, to round six's report: "lets optimize the prompts more and make sure we get no faults and rarely any
sendbacks ... if its not powerful, and strong, and to the point, relevent to the job, then they will not care,
the recruiters are looking for the most capable individuals in the market and the intro has to reflect that,
with the points its making, making sure that it flows nicely".

Added to what the introduction is read against:

- **The line is their strongest answer to what the posting asks first**: the most they run or are left in
  charge of, the biggest thing they built, the highest level they already work at; said in the posting's terms
  (its field, the tool it names first) where they are true of the work.
- **The second sentence is the proof**: their best result with its figures and a few words of how, and with it
  the next strongest proof they have (a second result with its figures, the scale, people they lead, train or
  review). Only what is no proof is left out: a duty, a rota, a routine, when they can work.
- **The limit stays on the line**: how often and when as their documents say it ("two days a week when the sous
  is off"); the scale of the place or the thing is in one of the two sentences.
- **What they built is theirs to have built and keeps its scale**; no word is put there to point back; no word
  for their trade or employer twice.
- **The result is the first bullet under its job**, told in full: the profile gives it with a few words of how
  and leaves the rest to the bullet (round six's "told whole ... and how" left the bullet nothing, and the job
  went thin).

What the round taught:

- **A quarter of what was sent back was the checks' own mistake** (4 of 16 across 256 CVs): "five Year 6
  cohorts" read as five years, "within a year" refused for their "within twelve months", "studia I stopnia"
  read as "I" in the title of a degree. Mended in `services/docgen/checks.py` with a test. Before tuning a
  wording to be sent back less, count what the sendbacks were.
- **Bullets on one verb was the rest of it** (11 of 16). The rule had been in the middle of the final check;
  as its own last item ("Read the first word of every bullet, one after another, down the whole page") it
  sent back none of 103 pages across both writers.
- **"One strong result is finished" is taken at its word.** The draft that said it (s10, gs7) lost second
  results, scales and the people they train. "The next strongest proof they have ... only what is no proof is
  left out" kept them without the rota coming back.
- **A longer final check is followed less evenly by Haiku at medium effort.** s12 read stronger than s9 where
  it held (first in 13 of 23 to 9) and slipped more (under the live wording in 6 to 2: a verb in the wrong
  form, a move left out, the limit dropped from the line). **At high effort the slips went** (eight of eight
  on the pairs that had them) and s12 was above s9 in 15 of 23 and above live in 21: 21.8k tokens out and 88 s
  a CV against 12.9k and 52 s. A wording with more to check wants the effort to check it; say what that costs.
- **Sol needed no such thing**: gs9 sent back 0 of 40 and was above the live GPT wording in 22 of 23.
- **The readers' list did not change across three of them**: a second fact joined on with "and" in another
  tense, a result that rises by itself inside the sentence, a duty where a thin record has no scale. The first
  is the shape of the proof sentence and is the next thing to work on (one tense and one form for both proofs).
- **The bench with the temporary volume full**: the Codex tool fails with "Quota exceeded (os error 122)" and
  the bench prints it as the plan's limit; export `TMPDIR` (and `CLAUDE_CODE_TMPDIR`) to a folder on the home
  volume before `look.sh`. Two efforts are set side by side by copying the `@high` pages into a folder of the
  `@medium` writer under a name of their own (`blind` sets pages within one writer folder).

## Round eight (2026-12-09, evening): the introduction is an abstract summary of the whole person

**This supersedes what rounds five to seven read an introduction against.** The owner, to round seven's report:
"a strong, impressive and professional intro that summerises the entire individual like you are selling them, it
should flow naturally and be super smooth to introduce the best person for the job. I don't know if its worth
bringing stats here, but achievements that are truly big in the industry, experience, can all come along, and its
enough to be abstract, i don't necassarily think we need to go into huge detail here just yet", with an example
of their own: "Python developer with a BEng Software Engineering, specialising in high-performance data
infrastructure for quantitative trading and research. Built real-time trading systems and research
infrastructure handling complex data pipelines, algorithm optimisation, and deployment at scale. Deep fluency in
Python, data structures, algorithms, and scalability; experienced in writing clean, well-tested code that
integrates research and systems engineering from model design through live deployment." ("its not perfect, but
you see there are no stats"). And: "you can use haiku at high effort that makes sense and keep gpt the same".

The introduction is now read against:

- **It introduces the whole person and sells them**, in three sentences of no more than 75 words: what they are
  and their field (the side of their record this posting is about); what they have built, run or led, as kinds
  of work; what they are deeply good at and the way they work.
- **Abstract is enough.** Kinds of work and fields of knowledge, no figures needed; one achievement truly big
  in their trade may be named. Every result and figure stays under its job: the introduction takes nothing out.
- **It sells by size and difficulty said in a word that has a fact behind it** ("high-volume" for two million
  events a day). A word with nothing behind it is praise.
- **True**: every phrase a generalisation of their documents. A field is what most of their work has been,
  depth is years of it, what they do in someone's absence says so, nothing the posting asks for is claimed.
- **Theirs alone**: not the words of anybody's CV, and not a frame every introduction shares.
- Unchanged: no title line, no "I", one page, no wish, no arguing fit, the posting's title only where theirs.

The judging that had to change first: the reader's brief counted "duties where a result or a scale could stand"
and "a sentence with no fact in it" against an introduction, which now describe what is asked for. The round's
brief is `references/cv-brief-summary.md` (whole CVs: pitch, flow, notes, generic, unbacked, faults); for the
introductions alone, its first two points and the marks. The reader's check is the owner's own example set on
their page beside a fact-led introduction. `checks._SELF_RATING` no longer sends back "strong in"; the looks no
longer want a number in the profile.

What the round taught:

- **The owner's example settled in one message what three rounds of blind reads had not**: readers told to
  look for facts ranked facts first, and the owner wanted a summary. Ask for an example of the thing wanted.
- **With the brief saying what the introduction is for, readers agree**: the abstract summary was first in 17
  of 22 on Haiku and 16 of 23 on Sol against the live wording and round seven's, above live in 18 and 23.
- **The rule's own words and the examples' frames come back, in every trade.** "Their specialism" and two
  examples that said "specialising in" put it straight after the title in 16 and 19 of 23; "the span of the
  work they carry, from where it starts to where it ends" and two examples ending "from ... to ..." gave 17
  and 16 of 23 a last sentence strung between "from" and "to", and Haiku "Carries ..." as an all-purpose verb
  (5 of 23). A reader met them in a third of all introductions. Count them (`scripts/cvlab/out/r8/frames.py`
  that day): taking the span out of the rule and the examples took the frame from 17 of 27 to 0 of 9 on Sol.
  Two examples must differ in every device, and the rule must not use a word a model can turn into a verb.
- **A forced field is worse than none**: "specialising in cleaning and preparing guest rooms". Where the trade
  is one kind of work the first sentence says where and at what level.
- **Nothing is taken out of its job any more**, so the page under the introduction is whole and the same words
  said twice fell (6.5 runs a CV from 9.2 on Sol): rounds two to seven's open fault went with the shape.

## Round eight, day two (2026-12-10): read whole and blind, a rank nobody gave, the best of a long record

The owner, to day one: "okay this is good, I like the way its going, lets continue with whats not done yet",
and a new point: "users will have many cvs and cover letters and a lot in the about you section ... we need to
choose the best best experience, projects and strongest, most professional and best sounding intro".

**Whole CVs, blind, three at a time** (the live wording, the last draft and the one before it, one reader a
writer, the owner's example as the reader's check first). Haiku, 22 pairs: the draft first in 12, the one
before it in 10, the live wording in none (place 1.50, 1.55, 2.95; pitch 6.8, 6.8, 5.1; the live introduction
marked "notes" in all 22). Sol, 23 pairs: 12, 11, none, the live wording last in all 23. So the shape wins on
both writers by a distance, and two drafts of the same shape cannot be told apart by rank: between them the
reader's written faults are the evidence, not the places.

What the reader's faults and the session's tracing found, and what each became:

- **A rank nobody gave.** A developer who has shipped code in five languages and ranks none: "Works mainly in
  Python and Go" (Haiku, both drafts), "Works primarily on Python backends" (Sol). It is the fault `CLAUDE.md`
  §3b gate 10 names, and no reader caught it: a reader has the page, not the record. **Only tracing against the
  person's documents finds a claim the page itself supports.** The rule now says nothing is ranked that their
  documents do not rank, and the final check looks for "a rank among their tools or languages that they do not
  give themselves". After it: "Works in whichever language the team's service is written in" (Haiku),
  "Develops ... in Python, has shipped production code in Go" (Sol).
- **A size or detail the page below does not carry** (13 of 23 mentions on the Haiku sets, 7 of 24 on Sol). An
  abstract introduction is only as good as the page under it: "office moves" over a page with one. The final
  check now holds each sentence of the introduction against the jobs: the line that shows it goes in under its
  job, or the claim comes out.
- **A word said twice** (13 and 7): the trade, the workplace, the thing worked on. Folded into the same check.
- **A frame the rule's examples carry** comes back on its writer: Sol's "Combines X with Y" (6 of 30) and
  "hands-on" (6 of 30) went to 0 of 12 each once "combines ... with ..." was in the list of frames and
  "hands-on experience" in the stock phrases, in the GPT file alone. Count per writer; mend per writer.

**The best of a long record** (`scripts/cvlab/looks/cv-rich.json`, `scripts/cvlab/panel/supply-planner`): a
made-up person with three CVs (the newest for projects, one for planning, one from 2019 whose last job still
says "Present"), two cover letters and a long About you, and two real postings that each want a different side
of her. A fact is planted in each document and counted on the page it belongs on and the page it does not.
What it showed:

- Both writers already choose well from several CVs and the About you: all six planner facts on the planner's
  page (four of them only in the oldest CV), all four project facts on the project page, no stale "Present",
  nothing she says she has not done. A page for one side still carries a line of the other where her history
  calls for it (an old job's containers, a diploma): count a planted fact as missing from its own page, never
  as wrong on the other. **Read what the prompt is given before deciding it chooses badly.**
- **A CV prompt was never given the person's cover letters** (`build.prepare` makes the value; only the letter
  prompt had a slot for it). The two facts that live only in a letter were on no page. With the letters in
  (`<their_cover_letters>` and one sentence: what a letter says they did, achieved or hold is record; what it
  says of that job, of what they want, or in praise of themselves is not) both were on the right page, and the
  lines that seven other people got from their letters carried no puffery. It is an input, so it is its own
  decision for the owner, apart from the introduction.
- A planted-fact look measures choosing. It does not measure whether the choice was the best one a person
  could make: that is still the blind reader's.

**Where the day ended: p6 (`da9f87af4374`) and gp6 (`0b592b970e18`) live, as `libs/prompts/write_cv.md` and
`write_cv_gpt.md`, with Claude's effort left at medium** (the owner: "reduce the claude time"; 48 s a CV at
medium against 93 s at high, and 51 s for the wording before). The reads below are of pages written at high:
**an effort changed after the blind read has not been blind-read**, so say so, as the report did. Read blind beside the live wording and the draft before: p6 first in 15 of 23 and above
the live wording in all 23, claims a page does not back 38, 13 and 7 (live, p4, p6); gp6 first in 14 of 25,
the live wording last in all 25. Sent back: 0 of 26 and 1 of 26 (a check's mistake: "a year in the baby room"
for her "my first year in the baby room", mended in `checks._FIRST_YEAR`). The price on Haiku: 23.2k tokens out
and 93 s a CV against the live wording's 12.6k and 51 s on the same pairs, and 4,900 tokens and 19 s over p4:
**a final-check item that makes the model re-read its page costs a fifth more thinking, every CV**. Say it with
the result. Found on the way and not the round's, each raised to the owner: Haiku writes a licence's validity
into the date slot (the ATS date check fails that CV in every look, under the live wording too), and Haiku puts
a skill of the posting's on the skills line ("transportation planning"), under the live wording too.

Lessons for any round:

- **Two readers and the session each find a different kind of fault**: the reader finds what the page does not
  back, the session finds what the record does not back, the counts find the frame. None stands in for the
  others, and a draft goes to the owner only after all three.
- **A check set that the reader "fails" can be the reader being right.** Both readers ranked a fact-led
  introduction above the owner's own example, set on a made-up page, because the example's claims were not on
  that page. They still marked the example a summary and the other notes: the check is that mark, not the rank.
- **The every-look ATS count needs the live wording's row beside it.** Eight "dates" failures under the draft
  on Haiku were one CV in eight looks, and the live wording fails the same eight: Haiku copies a licence's
  validity ("08.02.2024 - 07.02.2029", "Valid until ...") into the date slot. Not the round's; raised.
- **A kept answer from a parser is re-read from its raw, never trusted for the marks it was kept with**: 24
  kept Affinda answers went on holding marks from before the comparison was mended.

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

**In work on 2026-12-09 and not live** (round eight; the owner's yes to each by name is what makes it live):
the candidates of the abstract summary are in `scripts/cvlab/variants/` (the highest-numbered `pN.md` for
Claude, written at high effort, and `gpN.md` for GPT); rounds six and seven's offers (s9, s12, gs9) are
superseded and in `libs/scaffolds/history/` with every other draft. The numbers are in `CHANGELOG.md` of
2026-12-09 (three entries) and what is still to run in ROADMAP item 66.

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

Running it: `scripts/cvlab/look.sh cv-quick live,vN haiku`, then `cv`, `cv-held` and `cv-fresh` (five more
people nothing was changed for); `--dry-run --every-look` draws each CV in every look; `cv-long ... --look
halcyon` writes the four longest where the page is smallest (its rows are named `vN@halcyon`, so `look.py read`
finds none under `vN`: read the results file). The owner's own record is no panel person: `run.py --kind cv
--candidates owner=db:<the first admin's email> --jobs-dir <a folder holding the one posting, its "candidate"
set to owner> --variants vN --own-claude --costs-more`, since their documents are half as long again as the
panel's and the first-document guard stops the run without it; give it `--samples 3`, one sample of that pair
has misled twice.
A laptop that sleeps in the middle of a run makes the first call count its input twice and the first-document
guard stops the run: hold `systemd-inhibit --what=idle` around a long one.
