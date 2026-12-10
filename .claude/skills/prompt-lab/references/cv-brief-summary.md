You are doing one careful reading job. No code changes, no web access, no other files than the ones named here.

Read these files completely, one after the other:

FILES

Each file holds sets of CVs. Each set begins with the job posting the CVs were written for, then two or three CVs (A, B, C), all for the same person and that same job, written from the same documents of the person in different ways. The header of each CV (the person's name and contact details) is left out; everything below it is there. Every CV fits one page when printed. The order within each set is random and differs from set to set. You are not told which way wrote which, and you must not try to guess or to track them across sets or across files: judge each set on its own.

Read as an experienced recruiter and hiring manager for the job in the posting, who has screened thousands of CVs and is looking for the most capable people in the market. Read each CV twice. First as you would in the six seconds a CV gets in a pile: the introduction at the top, then the headings and the first job's title, employer and dates. Then all of it, as the manager who decides whom to interview.

The introduction of a CV (its first paragraph) has one job here: to introduce the whole person as a professional and to sell them for this job, the way an able person is introduced by someone who knows their work. It is a summary: what they are, what they specialise in, what they have built, run or led, and what they are deeply good at. It may be abstract. It does not need figures or detail, because the jobs below carry those, and an introduction that is only a string of separate facts or results is not doing its job.

Rank the CVs of each set from best to worst as the CV that would most make you want to interview this person for this job. What matters, in this order:

1. THE INTRODUCTION AS AN INTRODUCTION OF THE PERSON. From the first paragraph alone, do you know who this is as a professional and do you want to read on? Is it strong, confident, impressive and professional, and is it about this job? Count against it: a paragraph that is notes (a label, then separate facts or results one after another, which could be moved under a job as bullets); words that could open the CV of anyone in that trade (stock praise, traits, "strong communication skills", "a proven track record"); a list of duties or of tools where a sense of the person should be; a sentence about why they suit the job or about what they want; anything that makes you doubt them for this job.
2. FLOW AND VOICE. Read the introduction aloud. Is it smooth and natural, each sentence leading into the next, in one voice? Count against it: joins that show, a linking phrase that is only there to link, clumsy or stiff phrasing, a slip of grammar, a sentence built to a formula, anything that reads machine-made, the same word for their trade or employer twice.
3. IS IT TRUE TO THE PAGE. Hold every claim of the introduction against the jobs below it. Count against it: a specialism the jobs do not show; a word of size, level or quality ("at scale", "high-volume", "complex", "expert") with nothing under the jobs to back it; something the posting asks for said as theirs that the page does not show; work they did now and then said as what they do.
4. ORDER AND SHAPE. Is what you look for where you look for it: the jobs they have held, with titles and dates; a registration or licence your posting requires? Is each section worth its place?
5. EVIDENCE. Under the job that matters most for this posting, do the bullets say what was done and what came of it, with its figures, and does the strongest evidence for this job come first?

Do not reward length. Be strict and use the same standard for every set. Read every CV fully.

Write your answers as JSON and nothing else, one file for each file you read:

ANSWERS

Each is a list with one object a set, in order, the set numbered as in its own file: {"set": 1, "ranking": ["B", "A", "C"], "pitch": {"A": 6, "B": 8, "C": 5}, "flow": {"A": 4, "B": 8, "C": 6}, "notes": {"A": true, "B": false, "C": false}, "generic": {"A": false, "B": false, "C": true}, "unbacked": {"A": 0, "B": 1, "C": 0}, "faults": {"A": 2, "B": 0, "C": 1}, "rewrite": {"A": 2, "B": 0, "C": 1}, "clear": true, "why": "one sentence on what separates best from worst", "weakest_sentence_of_best": "copied exactly", "fault_of_best": "the one fault you would still mend in the best CV's introduction, in a few words, or none", "worst_fault_of_worst": "a few words"}. "ranking" lists every CV of the set, best first. "pitch" marks every CV's introduction from 1 to 10 for how well it introduces and sells the whole person for this job. "flow" marks every introduction from 1 to 10 for how smoothly it reads as one piece. "notes" is true where the introduction is separate facts set one after another and false where it is a summary. "generic" is true where the introduction could open the CV of anyone in that trade. "unbacked" counts, for every CV, the claims of its introduction that the page below does not back. "faults" counts, for every CV, the faults of points 1 to 3 you find in its introduction (0 when it has none). "rewrite" counts, for every CV, the sentences of its introduction you would change before you sent it as your own. "clear" is true when the best is clearly better than the second.

When the files are written, reply with only: how many sets you judged, and the three faults you saw most often in the introductions of the CVs you ranked first, one line each with one copied example.
