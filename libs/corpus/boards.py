"""A board's name as people write it, and where a job from it is applied to: one answer, for the Jobs page
(through the feed) and a Telegram alert alike. Nobody applies through this site (owner, 2026-11-06)."""
from __future__ import annotations

from libs.corpus.repository import LINK, TYPED

# Anything not listed is its own name, capitalised.
BOARD_NAMES = {"linkedin": "LinkedIn", "justjoinit": "Just Join IT", "nofluffjobs": "No Fluff Jobs",
               "workingnomads": "Working Nomads", "themuse": "The Muse",
               "smartrecruiters": "SmartRecruiters", LINK: "Added by link",
               # Remote OK's terms ask for its name as it writes it.
               "remoteok": "Remote OK", "platsbanken": "Platsbanken", "web3career": "web3.career",
               "teachingvacancies": "Teaching Vacancies", "nav": "NAV Arbeidsplassen",
               # Catalonia's public employment service, which its licence asks to be credited.
               "feinaactiva": "Feina Activa (SOC)",
               # Úřad práce ČR, where each of its ads is shown: in English, as the site is, and since its own
               # name's letters on the landing page's strip had the browser fetch one more font (2026-12-02).
               "uradprace": "Czech Labour Office",
               # Germany's employment agency, Croatia's employment service and Portugal's largest board, by
               # their own names: letters the landing page's font has already.
               "arbeitsagentur": "Bundesagentur für Arbeit", "hzz": "HZZ Burza rada",
               "netempregos": "Net-Empregos", "nhsjobs": "NHS Jobs",
               "apprenticeships": "Find an apprenticeship", "francetravail": "France Travail",
               "karriere": "karriere.at", "jobbird": "Jobbird", "ejobs": "eJobs", "helplavoro": "Helplavoro",
               "efinancialcareers": "eFinancialCareers",
               # Tirolerjobs stands for its sister sites too, one for each part of Austria.
               "willhaben": "willhaben", "tirolerjobs": "Tirolerjobs & Co.", "nachrichten": "OÖNachrichten",
               "meinjob": "meinjob.at", "stellenanzeigen": "stellenanzeigen.de", "greenjobs": "greenjobs.de",
               "nva": "NVA (Latvia)", "cvlt": "CV.lt", "kandideeri": "Kandideeri", "joblab": "JobLab",
               "djinni": "Djinni"}


def board_name(source: str) -> str:
    """"LinkedIn", "No Fluff Jobs", "Greenhouse": what the board is called."""
    return BOARD_NAMES.get(source) or source[:1].upper() + source[1:]


def apply_on(source: str) -> str:
    """What follows "Apply on": the board's name, or "the job's site" for a job somebody added, whose board
    is wherever its link goes."""
    return "the job's site" if source in (LINK, TYPED) else board_name(source)
