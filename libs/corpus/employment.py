"""Whether a posting is full-time, part-time or a contract,
read from the board's own words for it, its title and
its text, in the languages its boards write in. No AI: words, in this order of trust.

- **What the board says** (`stated`): its own field, passed on by the harvest as its words ("Part-time",
  "Teilzeit, befristet", "fulltime_fixed_term", "Contracte laboral temporal"). It decides whatever it speaks
  of.
- **The title**: "Part-time Receptionist", "Pflegefachkraft (m/w/d) Teilzeit", "12 month FTC".
- **The text**: a line that names the kind ("Job type: Part-time", "Vrsta zaposlenja: Na određeno"), then a
  phrase that can mean nothing else ("this is a full-time role", "befristet auf 12 Monate") or the hours of
  a week.

What each is (`EMPLOYMENT`):
- *full_time*: a full working week.
- *part_time*: fewer hours than a full week, a share of one (20 hours, 50%), or work as and when it is needed
  (bank, casual, zero hours, on call, a Minijob, a Czech DPP).
- *contract*: not open-ended: a fixed term, a temporary post or cover, seasonal work, or freelance and
  self-employed work (a Polish B2B, a Catalan "contracte mercantil"). An internship or an apprenticeship is
  neither a contract nor not one by that word alone.

A job can be full-time and part-time ("full or part time"), and either of them a contract. One that says
nothing of its hours is full-time, and one that says nothing of its term is not a contract: a part-time job or
a contract says so, as it is the exception (measured in CHANGELOG 2026-12-09).
"""
from __future__ import annotations

import re

from libs.db.models.corpus import EMPLOYMENT

FULL, PART, CONTRACT = EMPLOYMENT
# Said of a job, it is not a contract: it stops a weaker reading from making it one.
PERMANENT = "permanent"


def _any(*phrases: str) -> str:
    return "|".join(phrases)


def _words(alternatives: str) -> re.Pattern:
    """Whole words, case ignored."""
    return re.compile(rf"(?<![\w-])(?:{alternatives})(?![\w-])", re.I)


# ── what a word means wherever it is the job's own: a board's field, a line naming the kind ──────────────
# Each language's words for one kind. A word that also names something else ("bank", "casual", "B2B" in "B2B
# Sales") is here, where the board itself or a labelled line says it, and in a title or a sentence only as the
# phrases further down allow.

_FULL = _any(
    r"full[- ]?time", r"vollzeit\w*", r"temps (?:plein|complet)", r"plein temps",
    r"jornada (?:completa|intensiva)", r"tiempo completo", r"tempo (?:pieno|inteiro|integral)", r"voltijd\w*",
    r"pe[lł]n[ya]m? (?:etat|wymiar)\w*", r"pe[lł]en etat", r"ca[lł]y etat", r"pln[yý]m? [uú]v[aä]z\w*",
    r"pln[eé]ho [uú]v[aä]z\w*", r"teljes munkaid\w*", r"f[őo]áll[áa]s\w*", r"puno radno vrijeme",
    r"punim radnim vremenom", r"polni delovni [čc]as", r"poln\w* delovn\w* [čc]as\w*",
    r"norm[ăa] [îi]ntreag[ăa]", r"program complet", r"heltid\w*", r"fuldtid\w*", r"fuld tid", r"kokoaikai\w*",
    r"t[äa]iskoha\w*", r"t[äa]ist[öo][öo]aeg\w*", r"pilna slodze", r"pilnu slodzi", r"pilnas etatas",
    r"visu etatu", r"πλήρη[ςσ]? απασχόληση[ςσ]?", r"πλήρους απασχόλησης", r"пълен работен ден",
    r"hlavní pracovní poměr", r"full[- ]or[- ]part[- ]time", r"全职")

_PART = _any(
    r"part[- ]?time", r"teilzeit\w*", r"minijob\w*", r"werkstudent\w*", r"working student",
    r"geringf[üu]gig\w*", r"temps partiel", r"mi[- ]temps", r"media jornada", r"jornada parcial\w*",
    r"mitja jornada", r"tiempo parcial", r"tempo parcial", r"tempo parziale", r"meio per[ií]odo",
    r"deeltijd\w*", r"p[óo][lł] etatu", r"cz[eę][sś][cć] etatu", r"niepe[lł]n\w* (?:etat|wymiar)\w*",
    r"zkr[aá]cen\w* [uú]vaz\w*", r"[čc][aá]ste[čc]n\w* [uú]vaz\w*", r"polovi[čc]n\w* [uú]vaz\w*",
    r"skr[aá]ten\w* [uú]v[aä]z\w*", r"[čc]iasto[čc]n\w* [uú]v[aä]z\w*", r"r[ée]szmunkaid\w*",
    r"nepuno radno vrijeme", r"nepunim radnim vremenom", r"skra[ćc]eno radno vrijeme",
    r"kraj[šs]\w* delovn\w* [čc]as\w*", r"norm[ăa] par[țţt]ial[ăa]", r"jum[ăa]tate de norm[ăa]", r"deltid\w*",
    r"osa-aikai\w*", r"osalise t[öo][öo]ajaga", r"osaline t[öo][öo]aeg", r"nepiln\w* slodz\w*",
    r"ne visu etatu", r"nepilnu etatu", r"puse etato", r"μερική[ςσ]? απασχόληση[ςσ]?", r"μερικής απασχόλησης",
    r"непълен работен ден", r"extrajobb", r"brig[áa]d\w*", r"aushilfe\w*",
    r"dohod\w* o (?:proveden[ií]|pracovn[ií])\w*", r"dpp", r"dp[čc]", r"job[- ]?share",
    r"bijbaan", r"full[- ]or[- ]part[- ]time", r"兼职")

_PERMANENT = _any(
    r"permanent\w*", r"unbefristet\w*", r"cdi", r"contrat [àa] dur[ée]e ind[ée]termin[ée]e", r"indefinid[oa]",
    r"indefinit", r"tempo indeterminato", r"sem termo", r"vast contract", r"vaste aanstelling",
    r"onbepaalde tijd", r"(?:czas|okres)\w* nieokre[sś]lon\w*", r"nieokre[sś]lon\w* czas\w*",
    r"dobu neur[čc]it\w*", r"hat[áa]rozatlan\w*", r"na neodre[đd]eno", r"neodre[đd]eno vrijeme",
    r"nedolo[čc]en\w* [čc]as\w*", r"perioad[ăa] nedeterminat[ăa]", r"durat[ăa] nedeterminat[ăa]",
    r"tillsvidare\w*", r"tills vidare", r"fast anst[äa]llning", r"fast stilling", r"fast ansettelse",
    r"fastans[æa]t\w*", r"fast", r"vakituinen", r"toistaiseksi voimassa\w*", r"t[äa]htajatu",
    r"beztermi[ņn]a", r"nenoteiktu laiku", r"neterminuot\w*", r"αορίστου χρόνου", r"безсрочен", r"regular\w*",
    r"alkalmazotti jogviszony", r"indefinite", r"open[- ]ended")

# "Contract" alone is one, and a "permanent contract" or an "employment contract" is not (Arbeitnow's
# "Indefinite contract (unbefristeter Arbeitsvertrag)", 2026-12-09).
_CONTRACT = _any(
    r"fixed[- ]?term\w*", r"ftc", r"temporary", r"temp", r"interim\w*", r"locum\w*", r"freelance\w*",
    r"self[- ]employed", r"contractor",
    r"(?<!permanent )(?<!indefinite )(?<!open-ended )(?<!open ended )(?<!employment )contract",
    r"maternity (?:leave )?cover", r"mat cover",
    r"parental leave cover", r"secondment", r"seasonal", r"b2b", r"(?<!un)befristet\w*",
    r"elternzeitvertretung", r"mutterschutzvertretung", r"krankheitsvertretung", r"freiberuflich\w*",
    r"saisonkraft", r"ferienjob", r"cdd", r"contrat [àa] dur[ée]e d[ée]termin[ée]e", r"int[ée]rim\w*",
    r"saisonnier\w*", r"contrato temporal", r"contracte (?:laboral )?temporal", r"temporal",
    r"contracte mercantil", r"mercantil", r"interinidad", r"tempo determinato", r"contratto a termine",
    r"stagional\w*", r"a termo(?: certo| incerto)?", r"tempor[aá]ri[oa]", r"recibos verdes", r"tijdelijk\w*",
    r"bepaalde tijd", r"jaarcontract", r"uitzend\w*", r"zzp\w*", r"(?:czas|okres)\w* okre[sś]lon\w*",
    r"okre[sś]lon\w* czas\w*", r"umow\w* zlecen\w*", r"zlecenie", r"umow\w* o dzie[lł]o", r"zast[eę]pstw\w*",
    r"dobu ur[čc]it\w*", r"ur[čc]itou dobu", r"hat[áa]rozott idej\w*", r"hat[áa]rozott id[őo]re",
    r"szezon[áa]lis", r"id[ée]nymunka", r"v[áa]llalkoz[óo]i jogviszony", r"megb[íi]z[áa]sos\w*",
    r"megb[íi]z[áa]si (?:szerz[őo]d[ée]s|jogviszony)\w*", r"na odre[đd]eno", r"odre[đd]eno vrijeme",
    r"sezonski\w*", r"(?<!ne)dolo[čc]en\w* [čc]as\w*", r"perioad[ăa] determinat[ăa]",
    r"durat[ăa] determinat[ăa]", r"sezonier\w*", r"visstidsanst[äa]llning", r"tidsbegr[äa]nsad\w*",
    r"vikariat\w*", r"sommarjobb\w*", r"s[äa]songsanst[äa]llning", r"projektanst[äa]llning",
    r"midlertidig\w*", r"engasjement", r"sommerjobb", r"tidsbegr[æa]nset", r"barselsvikariat\w*",
    r"m[äa][äa]r[äa]aikai\w*", r"sijaisuu\w*", r"t[äa]htajali\w*", r"noteiktu laiku", r"terminuot\w*",
    r"ορισμένου χρόνου",
    r"срочен договор", r"fixed", r"temp to perm", r"upp till \d+ dagar", r"v[áa]llalkoz[óo]i", r"sesong\w*",
    r"prosjekt\w*", r"[åa]rem[åa]l\w*", r"selvstendig n[æa]ringsdrivende")

# Work as it is needed: not open-ended, and of fewer hours than a week's where no hours are said beside it.
# NHS Jobs lists a bank post in its full-time list too ("Full time, Bank").
_AS_NEEDED = _words(_any(
    r"zero[- ]hours?", r"casual", r"bank", r"timanst[äa]llning", r"behovsanst[äa]llning", r"ekstrahjelp",
    r"tilkallingsvikar\w*", r"di[áa]kmunka"))

# A length ("6 månader eller längre", "Duration: 6 months"): a term, unless the words call the job permanent,
# as a trial period is a length too ("CDI (avec 3 mois de période d'essai)").
_LENGTH = re.compile(
    r"(?i)(?<![\w-])\d+ ?(?:months?|years?|m[åa]nader|m[åa]neder|monate?n?|mois|meses|mesi|maanden|"
    r"miesi[eę]c\w*|m[ěe]s[ií]c\w*|h[óo]nap\w*|mjesec\w*|kuukau\w*|mesos)(?![\w-])"
    r"(?! (?:a|per|each|every|of the) )")

# The words of a board's field and of a labelled line: each kind the words name.
_SAID = {FULL: _words(_FULL), PART: _words(_PART), PERMANENT: _words(_PERMANENT), CONTRACT: _words(_CONTRACT)}


def _said(words: str) -> set[str]:
    """Each kind these words name, as a board's own field or a labelled line says them. A board's code reads
    as words: "fulltime_fixed_term" and "FULL_TIME" as "fulltime fixed term", "partTime" as "part Time"."""
    plain = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", words).replace("_", " ")
    plain = re.sub(r"(?i)\b(full|part)(time)\b", r"\1 \2", plain)
    kinds = {kind for kind, pattern in _SAID.items() if pattern.search(plain)}
    if _AS_NEEDED.search(plain):
        kinds |= {CONTRACT} if kinds & {FULL, PART} else {CONTRACT, PART}
    if PERMANENT not in kinds and _LENGTH.search(plain):
        kinds.add(CONTRACT)
    return kinds


# ── a title, and a sentence of the text: only what can mean nothing else ───────────────────────────────

_ROLE = (r"(?:role|position|post|job|opportunity|vacancy|contract|basis|employment|hire|appointment|"
         r"assignment|engagement|placement|gig|work|worker|staff|employee|team member|permanent|temporary|"
         r"fixed)")
_HOW_MANY = (r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|eighteen|"
           r"twenty[- ]four)")

# "Full-time or part-time", "part-time e full-time".
_OR = r"(?:or|and|/|e|ou|y|o|et)"

_IN_TITLE = {
    FULL: _words(_any(r"full[- ]?time", r"vollzeit\w*", r"temps plein", r"tempo pieno", r"jornada completa",
                      r"tiempo completo", r"voltijd\w*", r"pe[lł]ny etat", r"teljes munkaid\w*",
                      r"f[őo]áll[áa]s\w*",
                      r"heltid\w*", r"fuldtid\w*", r"kokoaikai\w*", r"puno radno vrijeme", r"plný úvazek",
                      r"tempo inteiro", r"norm[ăa] [îi]ntreag[ăa]")),
    PART: _words(_any(r"part[- ]?time", r"teilzeit\w*", r"minijob\w*", r"werkstudent\w*", r"working student",
                      r"temps partiel", r"mi[- ]temps", r"media jornada", r"jornada parcial",
                      r"tiempo parcial",
                      r"tempo parcial", r"tempo parziale", r"deeltijd\w*", r"p[óo][lł] etatu",
                      r"r[ée]szmunkaid\w*", r"deltid\w*", r"osa-aikai\w*", r"zero[- ]hours?",
                      r"job[- ]?share",
                      r"aushilfe\w*", r"di[áa]kmunka", r"brig[áa]d\w*", r"timanst[äa]llning",
                      r"behovsanst[äa]llning", r"extrajobb", r"ekstrahjelp", r"nepuno radno vrijeme",
                      r"zkr[aá]cen\w* [uú]vaz\w*", r"norm[ăa] par[țţt]ial[ăa]",
                      r"\(bank\)|[-\u2013|] *bank\b|\bbank (?:only|staff|nurse|healthcare|health care|hca|"
                      r"support|care|carer|midwife|porter|domestic|practitioner|physiotherapist|pharmacist|radiographer|"
                      r"phlebotomist|theatre|registered|rgn|rmn|mental health|doctor|clinical|odp|"
                      r"occupational|"
                      r"speech|paramedic|housekeeper|receptionist|administrator|admin|worker|assistant|cleaner|"
                      r"chef|cook|kitchen|catering|driver|social worker|therapist|technician|psychologist|"
                      r"sonographer|dietitian|optometrist|dental|sister|charge nurse|staff nurse|nursing)",
                      r"\(casual\)|[-\u2013|] *casual\b|\bcasual (?:staff|worker|position|role|contract|"
                      r"basis|bar|waiting|kitchen|event|catering|retail|sales|cleaner|assistant|team member|"
                      r"crew)")),
    PERMANENT: _words(_any(r"permanent", r"unbefristet\w*", r"cdi", r"tempo indeterminato", r"indefinid[oa]",
                           r"tillsvidare\w*", r"fast anst[äa]llning", r"fast stilling", r"vakituinen",
                           r"hat[áa]rozatlan\w*", r"na neodre[đd]eno", r"sem termo")),
    CONTRACT: _words(_any(
        r"fixed[- ]?term\w*", r"ftc", r"temporary", r"temp", r"interim", r"locum\w*", r"freelance\w*",
        r"self[- ]employed", r"maternity (?:leave )?cover", r"mat cover", r"parental leave cover",
        r"secondment",
        r"seasonal", r"temp to perm", r"(?<!un)befristet\w*", r"elternzeitvertretung",
        r"mutterschutzvertretung",
        r"krankheitsvertretung", r"freiberuflich\w*", r"saisonkraft", r"ferienjob", r"cdd", r"int[ée]rim\w*",
        r"saisonnier\w*", r"contrato temporal", r"temporal", r"tempo determinato", r"stagional\w*",
        r"a termo", r"tempor[aá]ri[oa]", r"tijdelijk\w*", r"jaarcontract", r"zzp\w*", r"zast[eę]pstw\w*",
        r"hat[áa]rozott idej\w*", r"na odre[đd]eno", r"vikariat\w*", r"vikarie\w*", r"sommarjobb\w*",
        r"sommerjobb", r"midlertidig\w*", r"m[äa][äa]r[äa]aikai\w*", r"sijaisuu\w*",
        r"visstidsanst[äa]llning", r"umowa zlecenie", r"zlecenie", r"umowa o dzie[lł]o",
        r"contractor", r"contractual",
        rf"{_HOW_MANY}[- ](?:months?|mo|weeks?|years?)[- ](?:contract|ftc|fixed[- ]term)",
        r"\(contract\)|[-\u2013|,] *contract\b|\bcontract *[-\u2013|]|"
        r"\bcontract (?:role|position|basis|only|job|work)",
        r"b2b *(?:contract|kontrakt|umowa|/ *uop|\+ *uop)|uop *[/+] *b2b|(?:contract|kontrakt|umowa) *b2b")),
}

_TEXT = {
    FULL: _words(_any(
        # Not "this is not a full-time role".
        rf"(?<!not a )(?<!not )full[- ]?time,? (?:{_ROLE})", r"(?:on|in) a full[- ]?time basis",
        r"(?<!not )(?:is|be) (?:a )?full[- ]?time",
        r"permanent,? full[- ]?time", r"full[- ]?time,? permanent", r"work(?:ing)? full[- ]?time",
        rf"full[- ]?time {_OR} part[- ]?time", rf"part[- ]?time {_OR} full[- ]?time",
        r"(?:in )?vollzeit\w*", r"temps (?:plein|complet)", r"jornada completa", r"tiempo completo",
        r"tempo pieno",
        r"voltijd\w*", r"pe[lł]n\w* (?:etat|wymiar)\w*", r"pe[lł]en etat", r"pln\w* [uú]v[aä]z\w*",
        r"teljes munkaid\w*", r"f[őo]áll[áa]s\w*", r"puno radno vrijeme", r"punim radnim vremenom",
        r"poln\w* delovn\w* [čc]as\w*", r"norm[ăa] [îi]ntreag[ăa]", r"heltid\w*", r"fuldtid\w*",
        r"kokoaikai\w*", r"tempo inteiro", r"tempo integral", r"regime (?:de )?full[- ]?time")),
    PART: _words(_any(
        rf"part[- ]?time,? (?:{_ROLE})", r"(?:on|in) a part[- ]?time basis",
        r"not a full[- ]?time (?:role|job)",
        r"(?:is|be) (?:a )?part[- ]?time",
        r"permanent,? part[- ]?time", r"part[- ]?time,? permanent", r"work(?:ing)? part[- ]?time",
        rf"full[- ]?time {_OR} part[- ]?time", rf"part[- ]?time {_OR} full[- ]?time",
        r"zero[- ]hours? (?:contract|role|position|basis)", r"(?:in )?teilzeit\w*", r"minijob\w*",
        r"geringf[üu]gig\w*",
        r"temps partiel", r"mi[- ]temps", r"media jornada", r"jornada parcial", r"tiempo parcial",
        r"tempo parcial", r"tempo parziale", r"deeltijd\w*", r"p[óo][lł] etatu",
        r"niepe[lł]n\w* (?:etat|wymiar)\w*",
        r"zkr[aá]cen\w* [uú]vaz\w*", r"[čc][aá]ste[čc]n\w* [uú]vaz\w*", r"r[ée]szmunkaid\w*",
        r"nepuno radno vrijeme", r"nepunim radnim vremenom", r"kraj[šs]\w* delovn\w* [čc]as\w*",
        r"norm[ăa] par[țţt]ial[ăa]", r"deltid\w*", r"osa-aikai\w*", r"timanst[äa]llning",
        r"behovsanst[äa]llning", r"di[áa]kmunka", r"regime (?:de )?part[- ]?time")),
    CONTRACT: _words(_any(
        r"fixed[- ]?term (?:contract|role|position|post|basis|appointment|employment|assignment|until|for|of|"
        r"\d|period)", r"(?:a|on a|is a|this|initial|initially) fixed[- ]?term",
        rf"{_HOW_MANY}[- ](?:months?|weeks?|years?)(?:'s?)? (?:fixed[- ]term |temporary |initial |rolling )?"
        r"(?:contract|assignment|secondment|ftc|fixed[- ]term|maternity cover)",
        r"(?:initial|rolling) (?:\d{1,2}[- ](?:months?|weeks?)|contract)",
        r"contract (?:role|position|post|length|duration|basis|until|term|assignment|opportunity|job|vacancy|"
        r"rate|for \d|of \d|of (?:six|twelve|three|nine|one))",
        r"(?:on|in) a (?:contract|contractual|freelance|temporary|fixed[- ]term|interim|locum|consultancy|"
        r"day[- ]rate|self[- ]employed|seasonal) basis",
        rf"temporary (?:{_ROLE})", r"(?:this is|is) a temporary", r"temp to perm",
        # Not the benefit: "comprehensive maternity cover, dental and vision".
        r"(?<!comprehensive )(?<!enhanced )(?<!generous )(?<!excellent )(?<!medical )"
        r"maternity (?:leave )?cover"
        r"(?!,? (?:and )?(?:dental|paternity|vision|pay|benefit|polic))",
        r"parental leave cover", r"cover (?:for|during) (?:a |an )?"
        r"(?:maternity|parental|sick|long[- ]term)", r"(?:inside|outside)(?: of)? ir35", r"day rate",
        r"freelance (?:role|position|basis|contract|project|opportunity|job|assignment|work)",
        r"as a freelancer", r"(?<!or an )(?<!and )independent contractor", r"contract[- ]based",
        r"project[- ]based (?:work|role|position|contract)",
        r"seasonal (?:role|position|job|work|contract|worker|staff|employment|opportunity)",
        r"(?:refor[çc]o|campanha) (?:de |do |para o )?(?:natal|ver[ãa]o)",
        r"[ée]poca (?:de natal|natal[íi]cia|de ver[ãa]o|balnear|de passagem de ano)",
        r"interim (?:role|position|assignment|contract|basis|mandate)",
        r"self[- ]employed (?:basis|role|position|contract|opportunity)",
        r"\(b2b\)", r"(?:umow\w*|kontrakt\w*|wsp[oó][lł]prac\w*|forma zatrudnienia:?|contract|agreement) b2b",
        r"b2b (?:contract|kontrakt|umow\w*|agreement|cooperation|wsp[oó][lł]prac\w*|rate)",
        r"(?<!un)befristet\w*", r"elternzeitvertretung", r"mutterschutzvertretung", r"krankheitsvertretung",
        # Not "customer due diligence (CDD)".
        r"(?:en|un|contrat|poste en) cdd", r"cdd (?:de|d'une|\d)", r"contrat [àa] dur[ée]e d[ée]termin[ée]e",
        r"dur[ée]e d[ée]termin[ée]e", r"contrato temporal",
        r"contracte (?:laboral )?temporal", r"contrato de duraci[oó]n determinada", r"tempo determinato",
        r"contratto a termine", r"contrato a termo", r"a termo (?:certo|incerto)",
        r"tijdelijk\w* (?:contract|baan)",
        r"jaarcontract", r"contract voor bepaalde tijd", r"(?:czas|okres)\w* okre[sś]lon\w*",
        r"umow\w* zlecen\w*", r"umow\w* o dzie[lł]o", r"dobu ur[čc]it\w*", r"ur[čc]itou dobu",
        r"hat[áa]rozott idej\w*", r"hat[áa]rozott id[őo]re", r"na odre[đd]eno", r"odre[đd]eno vrijeme",
        r"(?<!ne)dolo[čc]en\w* [čc]as\w*", r"perioad[ăa] determinat[ăa]", r"durat[ăa] determinat[ăa]",
        r"visstidsanst[äa]llning", r"tidsbegr[äa]nsad\w* anst[äa]llning", r"vikariat\w*", r"midlertidig\w*",
        r"m[äa][äa]r[äa]aikai\w*", r"sijaisuu\w*", r"t[äa]htajali\w*")),
}

# A line of the text that names a kind: "Job type: Part-time", "Contract: Permanent", "Anställningsform:
# Vikariat".
_LABELS = _any(
    r"(?:job|employment|position|contract|work|role|engagement|appointment|vacancy) ?types?",
    r"type of (?:job|employment|contract|position|role|work)",
    r"contract(?: type| length| term| duration)?",
    r"(?:working |work |contracted )?hours(?: of work| per week)?",
    r"working (?:pattern|time|type)", r"schedule", r"duration", r"employment", r"contract basis", r"basis",
    r"arbeitszeit\w*", r"anstellungsart\w*", r"anstellung", r"besch[äa]ftigungsart",
    r"besch[äa]ftigungsumfang",
    r"vertragsart", r"art der (?:anstellung|besch[äa]ftigung)", r"befristung", r"stellenumfang",
    r"(?:arbeits)?pensum",
    r"umfang", r"dauer", r"rodzaj umowy", r"typ umowy", r"forma zatrudnienia", r"rodzaj zatrudnienia",
    r"wymiar (?:pracy|etatu|czasu pracy)", r"tipo de (?:contrato|empleo|jornada|contrataci[oó]n)", r"jornada",
    r"horario(?: de trabajo)?", r"type de contrat", r"contrat", r"temps de travail",
    r"tipologia contrattuale",
    r"tipo di contratto", r"contratto", r"orario", r"dienstverband", r"contractvorm", r"uren", r"munkaid[őo]",
    r"foglalkoztat[áa]s (?:jellege|t[íi]pusa)", r"jogviszony", r"vrsta (?:zaposlenja|ugovora)",
    r"radno vrijeme",
    r"(?:druh |typ )?pracovn[ií]ho pom[ěe]ru", r"pracovn[ií] pom[ěe]r", r"[uú]vazek", r"anst[äa]llningsform",
    r"omfattning", r"varaktighet", r"arbetstid", r"anst[äa]llning", r"ansettelsesform", r"stillingsprosent",
    r"ans[æa]ttelsesform", r"arbejdstid", r"ty[öo]suhde", r"ty[öo]aika", r"tipul contractului",
    r"tip contract",
    r"program de lucru", r"norma")
_LINE = re.compile(
    rf"(?im)^[ \t•*·\-\u2013]*(?:{_LABELS})[ \t]*(?:\([^)\n]*\))?[ \t]*[:\uff1a|][ \t]*([^\n]{{1,100}})$")


# Hours a week: "37.5 hours per week", "20-30 Stunden pro Woche", "32 uur per week", "40 timmar/vecka".
_UNIT = (r"(?:hours?|hrs?|h|stunden|std\.?|wochenstunden|uur|timmar|tim|timer|godzin\w*|godz\.?|hodin\w*|"
         r"[óo]r[áa]\w*|sati|horas|heures|ore|tuntia)")
_WEEK = (r"(?:(?:per|a|/|pro|in der|each|every|i|w|na|por|par|en la|a la|alla|la)\s*(?:week|woche|vecka|"
         r"veckan|semana|semaine|settimana|uke|uge|tydzień|tydzien|týden|hét|tjedan|wk)|weekly|p\.? ?w\.?|"
         r"tjedno|týdně|tygodniowo|hetente|heti|semanales|semanais|hebdomadaires|settimanali|viikossa|"
         r"i veckan|per vecka|pro woche|w[öo]chentlich|per uke|om ugen)")
_WEEKLY = re.compile(
    rf"(?i)(?<![\w.,])(\d{{1,2}}(?:[.,]\d{{1,2}})?)(?:\s*(?:-|\u2013|to|bis|a|à|til|till)\s*(\d{{1,2}}(?:[.,]\d{{1,2}})?))?"
    rf"\s*{_UNIT}\s*{_WEEK}(?!\w)"
    r"|(?i:wochenstunden|stunden/woche|std\./woche)\W{1,3}(\d{1,2}(?:[.,]\d{1,2})?)")
# Hours a day in Hungarian ads: "4 órás", "6 órás munkaidő".
_DAILY_HU = re.compile(r"(?i)(?<![\w.,])([2-8])\s*órás\b")


def _weekly(text: str) -> set[str]:
    """The kinds the hours of a week name: 35 or more a full week, 30 or fewer part of one."""
    kinds = set()
    for match in _WEEKLY.finditer(text):
        numbers = [float(n.replace(",", ".")) for n in match.groups() if n]
        if not numbers or max(numbers) > 60 or min(numbers) < 1:
            continue
        if max(numbers) >= 35:
            kinds.add(FULL)
        if min(numbers) <= 30:
            kinds.add(PART)
    for match in _DAILY_HU.finditer(text):
        kinds.add(FULL if int(match.group(1)) >= 8 else PART)
    return kinds


def _text(text: str) -> set[str]:
    """What the text says: its labelled lines, and where they say nothing of a kind, its phrases and hours."""
    lines = set().union(*(_said(match.group(1)) for match in _LINE.finditer(text)))
    phrases = {kind for kind, pattern in _TEXT.items() if pattern.search(text)} | _weekly(text)
    hours = ({FULL, PART} & lines) or ({FULL, PART} & phrases)
    term = ({CONTRACT, PERMANENT} & lines) or ({CONTRACT} & phrases)
    return hours | term


def read(stated: str | None, title: str, text: str | None) -> list[str]:
    """What the posting is, of `EMPLOYMENT`, in that order: never empty."""
    said = _said(stated or "")
    named = {kind for kind, pattern in _IN_TITLE.items() if pattern.search(title or "")}
    written = _text(text or "")
    hours = ({FULL, PART} & said) or ({FULL, PART} & named) or ({FULL, PART} & written) or {FULL}
    term = ({CONTRACT, PERMANENT} & said) or ({CONTRACT, PERMANENT} & named) or ({CONTRACT} & written)
    return [kind for kind in EMPLOYMENT if kind in hours or (kind == CONTRACT and CONTRACT in term)]
