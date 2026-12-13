"""Career Vault: every project and experience you have, gathered once and reused.

Sources can be uploaded documents (long resume, project write-ups), your public
GitHub repos (their READMEs) and any web page (e.g. your portfolio site).
Gemini turns them into a structured list of items; the raw source text is kept
as the "corpus" that every later claim is verified against.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

import requests
from pydantic import BaseModel, Field

from . import llm

VAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "vault.json"
SAMPLE_PATH = Path(__file__).resolve().parent.parent / "sample" / "sample_vault.json"
MAX_README_CHARS = 6_000

# When set (e.g. to Streamlit's session_state on a public deployment), data is
# kept per visitor in memory instead of in a file shared by everyone.
STORE = None
MAX_REPOS = 20


class VaultItem(BaseModel):
    id: str = Field(description="Short unique slug, e.g. ab-uplift-kit")
    kind: Literal["project", "experience", "education", "other"]
    title: str
    organization: str = ""
    dates: str = ""
    summary: str = Field(description="One or two sentences")
    skills: list[str] = Field(description="Tools, methods and domains shown by this item")
    facts: list[str] = Field(description="Concrete facts and results, copied as closely as possible from the source")
    links: list[str] = []
    sources: list[str] = Field(description="Names of the sources this item came from")


class Vault(BaseModel):
    name: str = ""
    headline: str = Field("", description="One-line professional headline")
    contact: str = Field("", description="Email, phone, links as one line, if present")
    items: list[VaultItem]


# ---------------------------------------------------------------- gathering

def github_sources(username: str) -> list[dict]:
    """Fetch the README of each public, non-fork repo of a GitHub user."""
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    repos = requests.get(f"https://api.github.com/users/{username}/repos",
                         params={"per_page": 100, "sort": "updated"},
                         headers=headers, timeout=20)
    repos.raise_for_status()
    sources = []
    for repo in [r for r in repos.json() if not r.get("fork")][:MAX_REPOS]:
        readme = requests.get(f"https://api.github.com/repos/{username}/{repo['name']}/readme",
                              headers={**headers, "Accept": "application/vnd.github.raw"}, timeout=20)
        body = readme.text[:MAX_README_CHARS] if readme.ok else ""
        meta = (f"Repository: {repo['html_url']}\nDescription: {repo.get('description') or ''}\n"
                f"Language: {repo.get('language') or ''}\nHomepage: {repo.get('homepage') or ''}\n")
        sources.append({"name": f"GitHub: {repo['name']}", "text": meta + body})
    return sources


def corpus_of(sources: list[dict]) -> str:
    """All source text in one string; used to verify every claim."""
    return "\n\n".join(f"=== SOURCE: {s['name']} ===\n{s['text']}" for s in sources)


# ---------------------------------------------------------------- building

def build(sources: list[dict]) -> dict:
    """Ask Gemini to organize the sources into vault items, then save."""
    vault = llm.ask_json(
        "Organize this person's career materials into a list of items: one per project, job, "
        "education entry or other notable activity. Merge duplicates that describe the same "
        "project in different sources (e.g. a resume bullet and a GitHub README) into ONE item "
        "and list every source it came from. In facts, copy concrete details and results as "
        "closely as possible from the text; never invent numbers or outcomes. Include ALL "
        "projects, even small ones.\n\n" + corpus_of(sources),
        Vault,
    )
    data = {"vault": vault.model_dump(), "sources": sources}
    save(data)
    return data


def save(data: dict) -> None:
    if STORE is not None:
        STORE["vault_data"] = data
        return
    VAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    VAULT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def load() -> dict | None:
    if STORE is not None:
        return STORE.get("vault_data")
    if VAULT_PATH.exists():
        return json.loads(VAULT_PATH.read_text())
    return None


def delete() -> None:
    if STORE is not None:
        STORE.pop("vault_data", None)
    else:
        VAULT_PATH.unlink(missing_ok=True)


def load_sample() -> dict:
    """A fictional demo profile, so anyone can try the app without their own files."""
    data = json.loads(SAMPLE_PATH.read_text())
    save(data)
    return data
