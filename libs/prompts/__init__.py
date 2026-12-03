"""Generation prompts and the label/rubric templates."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

_HERE = Path(__file__).parent

LABEL_TEMPLATE = "label_template.md"
# The wordings a CV is written with: the one Claude and every other model has, and the GPT models' own
# (owner, 2026-12-03). The writer picks between them by the account that pays
# (`services.docgen.build.prompt_for`), and what the site says of the CVs it makes is about both
# (`cv_version`).
CV = "write_cv.md"
CV_GPT = "write_cv_gpt.md"


@lru_cache(maxsize=8)
def load(name: str) -> str:
    """Read a prompt file."""
    return (_HERE / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def version(name: str) -> str:
    """Which wording of a prompt this is: the first twelve hex digits of its text's SHA-256. Kept with every
    document it writes (`BuiltDocument.prompt_version`), so what people say happened to their applications
    is read wording by wording (`libs.tenant.applications.outcomes`). A changed prompt's CHANGELOG entry
    names the version it became."""
    return hashlib.sha256(load(name).encode("utf-8")).hexdigest()[:12]


def cv_version() -> str:
    """Which wordings CVs are written with now, as one stamp: a figure measured over the CVs of every writer
    (`services.api.dashboard_routes.ATS_MEASURED`) is about all of them, and stops being true when either
    changes."""
    return "+".join(version(name) for name in (CV, CV_GPT))
