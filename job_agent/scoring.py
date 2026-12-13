"""Deterministic checks that keep the LLM honest.

Nothing in this file calls an AI model. The model *proposes*; this code
*verifies*:
  1. Every piece of "evidence" the model quotes must really exist in the resume.
  2. The fit score is computed by a transparent formula, not invented by the model.
  3. A tailored bullet is flagged if it cites text that is not in the resume or
     contains numbers the resume never mentions (a common way LLMs fabricate).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

# How much each requirement counts toward the score.
IMPORTANCE_WEIGHT = {"must_have": 2.0, "nice_to_have": 1.0}
# How much credit each match level earns.
MATCH_CREDIT = {"strong": 1.0, "partial": 0.5, "none": 0.0}


def _normalize(text: str) -> str:
    """Lowercase, unify quotes/dashes, collapse whitespace."""
    text = text.lower()
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-").replace("•", " ")
    return re.sub(r"\s+", " ", text).strip()


def quote_in_resume(quote: str | None, resume: str, threshold: float = 0.85) -> bool:
    """True if `quote` appears in `resume` (exactly, or as a near-exact match).

    Near-exact matching tolerates small differences such as punctuation or a
    PDF line break, but not paraphrasing.
    """
    if not quote or not quote.strip():
        return False
    q, r = _normalize(quote), _normalize(resume)
    if len(q) < 8:  # too short to count as evidence
        return False
    if q in r:
        return True
    # Slide a window of the quote's length across the resume and keep the best match.
    window = len(q)
    step = max(1, window // 4)
    best = 0.0
    for start in range(0, max(1, len(r) - window + 1), step):
        ratio = SequenceMatcher(None, q, r[start : start + window]).ratio()
        best = max(best, ratio)
        if best >= threshold:
            return True
    return False


def verify_requirements(requirements: list[dict], resume: str) -> list[dict]:
    """Downgrade any match whose evidence cannot be found in the resume."""
    verified = []
    for req in requirements:
        req = dict(req)
        level = req.get("match_level", "none")
        if level != "none" and not quote_in_resume(req.get("evidence_quote"), resume):
            req["match_level"] = "none"
            req["verification_note"] = "Evidence not found in your materials; downgraded to none."
        else:
            req["verification_note"] = "Verified" if level != "none" else ""
        verified.append(req)
    return verified


def fit_score(requirements: list[dict]) -> dict:
    """Weighted coverage of the job's requirements, from 0 to 100."""
    if not requirements:
        return {"score": 0, "must_have_coverage": 0, "nice_to_have_coverage": 0}

    def coverage(kind: str) -> float | None:
        items = [r for r in requirements if r.get("importance") == kind]
        if not items:
            return None
        return sum(MATCH_CREDIT.get(r.get("match_level"), 0) for r in items) / len(items)

    earned = sum(
        IMPORTANCE_WEIGHT.get(r.get("importance"), 1.0) * MATCH_CREDIT.get(r.get("match_level"), 0)
        for r in requirements
    )
    possible = sum(IMPORTANCE_WEIGHT.get(r.get("importance"), 1.0) for r in requirements)
    must, nice = coverage("must_have"), coverage("nice_to_have")
    return {
        "score": round(100 * earned / possible),
        "must_have_coverage": None if must is None else round(100 * must),
        "nice_to_have_coverage": None if nice is None else round(100 * nice),
    }


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text or "")}


def check_bullet(bullet: dict, resume: str) -> dict:
    """Flag a tailored bullet that is not grounded in the resume."""
    bullet = dict(bullet)
    issues = []
    source = bullet.get("source_quote", "")
    if not quote_in_resume(source, resume):
        issues.append("Source quote not found in your materials")
    new_numbers = _numbers(bullet.get("tailored", "")) - _numbers(resume)
    if new_numbers:
        issues.append("Numbers not in your materials: " + ", ".join(sorted(new_numbers)))
    bullet["grounded"] = not issues
    bullet["issues"] = issues
    return bullet
