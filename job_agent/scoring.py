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


def _alnum(text: str) -> str:
    """Lowercase letters and digits only, single-spaced; ignores punctuation and line breaks."""
    return re.sub(r"[^a-z0-9]+", " ", _normalize(text)).strip()


_SPLIT = re.compile(r"[;()\[\]|\u2022\u2013\u2014:]|\s@\s|\s-\s")


def _fragment_score(fragment: str, corpus_alnum: str, vocab: set[str], bigrams: set[tuple]) -> float:
    """Share of the fragment backed by the materials: 1.0 if it appears verbatim,
    otherwise the share of its adjacent word pairs that appear in the materials."""
    words = fragment.split()
    if not words:
        return 1.0
    if len(words) == 1:
        return 1.0 if words[0] in vocab else 0.0
    if f" {fragment} " in f" {corpus_alnum} ":
        return 1.0
    pairs = list(zip(words, words[1:]))
    return sum(p in bigrams for p in pairs) / len(pairs)


def quote_in_resume(quote: str | None, resume: str, threshold: float = 0.75) -> bool:
    """True if `quote` is backed by `resume` (the user's materials).

    Accepted when the quote appears verbatim (ignoring punctuation and line
    breaks), or when it is stitched together from passages that each appear
    verbatim, covering at least `threshold` of its text. Paraphrased or
    invented text fails.
    """
    if not quote or not quote.strip():
        return False
    q, r = _alnum(quote), _alnum(resume)
    if len(q) < 8:  # too short to count as evidence
        return False
    if f" {q} " in f" {r} ":
        return True
    corpus_words = r.split()
    vocab = set(corpus_words)
    bigrams = set(zip(corpus_words, corpus_words[1:]))
    covered = 0
    total = 0
    for raw in _SPLIT.split(_normalize(quote)):
        parts = [raw]
        if raw.count(",") >= 2:  # a list like "Python, SQL, R": check each item
            parts = raw.split(",")
        for part in parts:
            frag = _alnum(part)
            if not frag:
                continue
            total += len(frag)
            covered += len(frag) * _fragment_score(frag, r, vocab, bigrams)
    return total > 0 and covered / total >= threshold


def verify_requirements(requirements: list[dict], resume: str) -> list[dict]:
    """Downgrade any match whose evidence cannot be found in the resume."""
    verified = []
    for req in requirements:
        req = dict(req)
        level = req.get("match_level", "none")
        req["claimed_level"] = req.get("claimed_level", level)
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
