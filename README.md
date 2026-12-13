# Job Agent

![Job Agent](docs/Job_Agent_Cover.png)

**[Live Demo](https://job-agent-erica.streamlit.app)** · **[Demo Video](https://youtu.be/uA4HpIl--7I)** · **[Pitch Deck (PDF)](docs/Job_Agent_Pitch_Deck.pdf)**

Built by Xueyang (Erica) Zhao for AGENT STACK 48 (lablab.build), Human+Tech Week track.

Your whole career, tailored to every job in minutes. Built with **Gemini** and **Google's Agent
Development Kit (ADK)**.

Job seekers have more projects than fit on one page, scattered across resumes, GitHub and portfolio
sites, and every role needs a different selection and a different way of telling the same project.
Job Agent fixes that:

1. **Career Vault**: gather once from documents, GitHub READMEs and web pages; Gemini organizes
   everything into one library of projects and experiences.
2. **Tailor For A Job**: paste a job; the agent researches the company with Google Search, scores your
   fit, **chooses which projects to show**, and writes a role-specific angle, bullets and interview
   story for each. Export a Word or Markdown draft.
3. **Zero-Effort Tracker**: approving a version adds it to your tracker, including which projects you
   showed and how you framed them. One click marks it applied; funnel metrics update automatically.

**You approve everything.** Nothing is saved without your approval, and nothing is ever submitted for you.

## Why It Is Different: The Agent Proposes, Code Verifies, You Decide

LLMs are good at reading and writing but can invent experience. Job Agent adds a verification layer
that does not use AI at all:

| Check | What It Does |
|---|---|
| Evidence Verification | Every "you match this requirement" claim must quote your own materials. Quotes that cannot be found are downgraded to "no match". |
| Transparent Fit Score | Score = weighted coverage of requirements (must-have ×2, nice-to-have ×1; strong = 1, partial = 0.5). No black-box number. |
| Grounding Check | Tailored bullets that cite text not in your materials, or add numbers you never wrote, are flagged and unticked. |
| Human Approval | Nothing is saved to the tracker until you tick and approve it. Nothing is ever sent or submitted. |

## How It Works

```
 Docs + GitHub + Web ──► Career Vault (Gemini organizes, saved once)
                                   │
                ┌──────────────── job_agent (Gemini, Google ADK) ─────────────────┐
  Vault + Job ► │ 1 read_job_posting → 2 company_researcher (Google Search)        │
                │ 3 analyze_fit → verifier   4 select_and_tailor → verifier        │ ► Briefing
                └──────────────────────────────────────────────────────────────────┘
                                   ↓ you approve
                 Word/Markdown draft + Tracker with funnel metrics (Streamlit)
```

| File | Role |
|---|---|
| `job_agent/vault.py` | Career Vault: gathers sources (files, GitHub, web) and organizes them |
| `job_agent/agent.py` | The root agent and the Google Search sub-agent |
| `job_agent/tools.py` | Tools the agent can call (structured Gemini outputs) |
| `job_agent/scoring.py` | Deterministic verification and scoring (no AI) |
| `job_agent/export.py` | Word and Markdown resume drafts |
| `job_agent/tracker.py` | Application tracker and funnel metrics |
| `app.py` | Streamlit web app |

## Try The Live Demo

Open the [live demo](https://job-agent-erica.streamlit.app), click **Just Trying It? Load A Sample Profile** in tab ①,
then **Use A Sample Job Posting** in tab ② and **Run Agent**. Each visitor's data stays in their own browser session.
The demo runs on the Gemini free tier; if models are busy, wait a minute and retry.

## Run It Locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then paste your key from https://aistudio.google.com/apikey
streamlit run app.py
```

Run the tests (no API key needed): `pytest -q`

Developer view of the agent's reasoning: `adk web` (from the project folder).

## Tech Stack

Gemini API (Google AI Studio) · Google ADK · Google Search grounding · GitHub API · Streamlit · pandas · python-docx · pytest
