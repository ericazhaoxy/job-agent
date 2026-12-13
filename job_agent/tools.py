"""The tools the agent can choose to call.

Each tool reads its inputs from the shared session state (your Career Vault and
the job input) and writes its results back to the state, so the web app can
show them. The return value is a short summary for the agent to reason about.
"""

from __future__ import annotations

import re
from typing import Literal

import requests
from bs4 import BeautifulSoup
from google.adk.tools import ToolContext
from pydantic import BaseModel, Field

from . import llm
from .scoring import check_bullet, fit_score, verify_requirements

MAX_JOB_CHARS = 15_000


# ---------- Shapes of the answers we ask Gemini for ----------

class Requirement(BaseModel):
    requirement: str = Field(description="One skill, qualification or responsibility, in a few words")
    importance: Literal["must_have", "nice_to_have"]


class JobInfo(BaseModel):
    company: str
    title: str
    location: str = ""
    summary: str = Field(description="Two sentences on what the role does")
    requirements: list[Requirement]


class RequirementMatch(BaseModel):
    requirement: str
    importance: Literal["must_have", "nice_to_have"]
    match_level: Literal["strong", "partial", "none"]
    evidence_quote: str = Field(description="Exact text copied from the materials, or empty if none")
    evidence_item: str = Field("", description="id of the vault item the evidence belongs to")
    reasoning: str = Field(description="One sentence")


class FitAnalysis(BaseModel):
    matches: list[RequirementMatch]


class TailoredBullet(BaseModel):
    targets_requirement: str
    source_quote: str = Field(description="The exact text from the materials this bullet is based on")
    tailored: str = Field(description="The rewritten resume bullet")


class SelectedItem(BaseModel):
    item_id: str
    relevance: int = Field(description="0 to 100")
    why_selected: str = Field(description="One sentence")
    angle: str = Field(description="How to frame this item for THIS role, in one sentence")
    bullets: list[TailoredBullet]
    interview_story: str = Field(description="How to tell this story in an interview for this role, 2-3 sentences")


class LeftOut(BaseModel):
    item_id: str
    reason: str


class Selection(BaseModel):
    selected: list[SelectedItem]
    left_out: list[LeftOut]


# ---------- Helpers ----------

def _looks_like_url(text: str) -> bool:
    return bool(re.match(r"^https?://\S+$", text.strip()))


def download_text(url: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (job-agent; personal use)"}
    page = requests.get(url, headers=headers, timeout=20)
    page.raise_for_status()
    soup = BeautifulSoup(page.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return re.sub(r"\n\s*\n+", "\n\n", soup.get_text("\n")).strip()


def _vault_digest(vault: dict) -> str:
    lines = []
    for it in vault["items"]:
        lines.append(f"[{it['id']}] ({it['kind']}) {it['title']} {('@ ' + it['organization']) if it['organization'] else ''} {it['dates']}")
        lines.append(f"  summary: {it['summary']}")
        lines.append(f"  skills: {', '.join(it['skills'])}")
        for f in it["facts"]:
            lines.append(f"  - {f}")
    return "\n".join(lines)


def _requirements_text(job: dict) -> str:
    return "\n".join(f"- [{r['importance']}] {r['requirement']}" for r in job["requirements"])


# ---------- Tools ----------

def read_job_posting(tool_context: ToolContext) -> dict:
    """Reads the job posting the user provided (a URL or pasted text) and
    extracts the company, title and a list of requirements.

    Returns:
        A short summary of the job, or an error message.
    """
    job_input = (tool_context.state.get("job_input") or "").strip()
    if not job_input:
        return {"status": "error", "message": "No job posting provided."}

    if _looks_like_url(job_input):
        try:
            job_text = download_text(job_input)
        except Exception as exc:  # site blocked us, timed out, etc.
            return {"status": "error",
                    "message": f"Could not open the link ({exc}). Ask the user to paste the job text."}
        tool_context.state["job_url"] = job_input
    else:
        job_text = job_input
    job_text = job_text[:MAX_JOB_CHARS]
    tool_context.state["job_text"] = job_text

    job = llm.ask_json(
        "Extract the key facts from this job posting. List 6 to 12 distinct requirements, "
        "marking each as must_have (explicitly required) or nice_to_have (preferred/bonus).\n\n"
        f"JOB POSTING:\n{job_text}",
        JobInfo,
    )
    tool_context.state["job"] = job.model_dump()
    return {"status": "ok", "company": job.company, "title": job.title,
            "requirement_count": len(job.requirements)}


def research_company(company: str, job_title: str, tool_context: ToolContext) -> dict:
    """Searches the web (Google Search) for recent, job-seeker-relevant facts
    about the company and team.

    Args:
        company: The company name.
        job_title: The job title, to focus the research.

    Returns:
        A short research brief, or a note that research was unavailable.
    """
    try:
        brief = llm.search_web(
            f"I am applying for the {job_title} role at {company}. Using Google Search, report in "
            "at most 6 short bullets: what the company or team does, recent news from the last 6 "
            "months, products relevant to the role, and anything useful in an interview. Say "
            "when you could not find something; never guess."
        )
    except Exception as exc:  # out of quota etc.: carry on without research
        tool_context.state["company_brief"] = "_Company research was unavailable this time._"
        return {"status": "skipped", "message": f"Research unavailable ({str(exc)[:120]}). Continue without it."}
    tool_context.state["company_brief"] = brief
    return {"status": "ok", "brief": brief}


def analyze_fit(tool_context: ToolContext) -> dict:
    """Compares the user's whole Career Vault with the job requirements. Every
    match must be backed by an exact quote from the user's materials; quotes
    that cannot be found are downgraded. Computes a transparent fit score.

    Returns:
        The fit score, coverage of must-have requirements and the main gaps.
    """
    corpus = tool_context.state.get("corpus", "")
    vault = tool_context.state.get("vault")
    job = tool_context.state.get("job")
    if not corpus or not vault or not job:
        return {"status": "error", "message": "Need a Career Vault and a parsed job posting first."}

    result = llm.ask_json(
        "You are a strict, honest recruiter. For EACH requirement, judge how well the "
        "candidate's materials show it: strong, partial or none. For evidence_quote, COPY the "
        "exact words from the RAW MATERIALS (no paraphrasing) and give the id of the item it "
        "belongs to. If there is no evidence, use none and an empty quote. Never give credit "
        "for skills that are not in the materials.\n\n"
        f"REQUIREMENTS:\n{_requirements_text(job)}\n\nITEMS:\n{_vault_digest(vault)}\n\n"
        f"RAW MATERIALS:\n{corpus}",
        FitAnalysis,
    )
    matches = verify_requirements([m.model_dump() for m in result.matches], corpus)
    score = fit_score(matches)
    tool_context.state["fit"] = {"matches": matches, **score}

    gaps = [m["requirement"] for m in matches
            if m["match_level"] == "none" and m["importance"] == "must_have"]
    downgraded = sum("downgraded" in m.get("verification_note", "") for m in matches)
    return {"status": "ok", **score, "must_have_gaps": gaps,
            "claims_rejected_by_verifier": downgraded}


def select_and_tailor(tool_context: ToolContext) -> dict:
    """Chooses which projects and experiences from the Career Vault to show for
    this job (a one-page resume has limited space), ranks them, and writes
    role-specific bullets and an interview story for each. Bullets that are
    not grounded in the user's materials are flagged automatically.

    Returns:
        Which items were selected and how many bullets passed the grounding check.
    """
    corpus = tool_context.state.get("corpus", "")
    vault = tool_context.state.get("vault")
    job = tool_context.state.get("job")
    if not corpus or not vault or not job:
        return {"status": "error", "message": "Need a Career Vault and a parsed job posting first."}
    max_items = int(tool_context.state.get("max_items", 4))
    bullets_per_item = int(tool_context.state.get("bullets_per_item", 3))

    result = llm.ask_json(
        f"A one-page resume for the {job['title']} role at {job['company']} has room for only "
        f"{max_items} projects/experiences. From the ITEMS, select the {max_items} that best "
        "prove the candidate can do THIS job, ranked by relevance; list every other item in "
        "left_out with a short reason. For each selected item, decide the angle that matters "
        f"to this employer and write {bullets_per_item} resume bullets. The same project can "
        "be told differently for different roles: emphasize what this job cares about. Rules: "
        "every fact must come from the materials; never add tools, numbers, titles or results "
        "that are not there; use the job's vocabulary only where it honestly applies; strong "
        "verb first; one line each. For source_quote, COPY the exact text from the RAW "
        "MATERIALS that the bullet is based on.\n\n"
        f"JOB SUMMARY: {job['summary']}\nREQUIREMENTS:\n{_requirements_text(job)}\n\n"
        f"ITEMS:\n{_vault_digest(vault)}\n\nRAW MATERIALS:\n{corpus}",
        Selection,
    )
    known = {it["id"]: it for it in vault["items"]}
    selected = []
    for s in sorted(result.selected, key=lambda s: -s.relevance)[:max_items]:
        if s.item_id not in known:
            continue  # the model referred to an item that does not exist
        entry = s.model_dump()
        entry["item"] = known[s.item_id]
        entry["bullets"] = [check_bullet(b, corpus) for b in entry["bullets"]]
        selected.append(entry)
    tool_context.state["selection"] = {
        "selected": selected,
        "left_out": [l.model_dump() for l in result.left_out if l.item_id in known],
    }
    all_bullets = [b for s in selected for b in s["bullets"]]
    return {"status": "ok", "selected": [s["item_id"] for s in selected],
            "bullets": len(all_bullets), "grounded": sum(b["grounded"] for b in all_bullets)}
