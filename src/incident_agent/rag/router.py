"""Select sources from explicit intent, otherwise search both technical sources."""
import re

from contracts.rag import DocType


def route(query: str) -> list[DocType]:
    patterns = {
        "runbook": r"runbooks?|fix|mitigate|steps|rollback|roll back|how (?:do|to)",
        "postmortem": r"post[ -]?mortems?|past|previous|similar|history|historical|rca",
        "ownership": r"owners?|owns|ownership|on[ -]?call|approvers?|who can approve|escalat\w*|contact|which team",
    }
    selected = [kind for kind, pattern in patterns.items()
                if re.search(rf"\b(?:{pattern})\b", query, re.I)]
    return selected or ["runbook", "postmortem"]
