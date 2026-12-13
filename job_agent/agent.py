"""The agent itself, built with Google's Agent Development Kit (ADK).

`root_agent` is the "brain": a Gemini model that is given a goal and a set of
tools, and decides which tool to call next. One tool, research_company, uses
Gemini with Google Search grounding.

Note: ADK treats words in curly braces inside an instruction as state
variables, so the instructions below avoid curly braces.
"""

from google.adk.agents import LlmAgent

from .llm import MODEL
from .tools import analyze_fit, read_job_posting, research_company, select_and_tailor

root_agent = LlmAgent(
    name="job_agent",
    model=MODEL,
    description="Helps a job seeker decide whether and how to apply for a job.",
    instruction=(
        "You are a careful, honest job-search assistant. The user's Career Vault (all their "
        "projects and experiences) and the job posting are already stored; you reach them "
        "only through your tools.\n"
        "Work through these steps, in order:\n"
        "1. Call read_job_posting. If it returns an error, stop and tell the user what to do.\n"
        "2. Call research_company with the company name and job title. If it is skipped, continue.\n"
        "3. Call analyze_fit.\n"
        "4. Call select_and_tailor.\n"
        "Then write a short briefing for the user with these headings: Verdict (Apply now, "
        "Apply after prep, or Skip, with one sentence why), Fit (score and what drives it), "
        "Projects To Show (each selected item and why, one line each), "
        "Gaps To Address (concrete next steps), Talking Points (3 for interviews, based on "
        "the company research and the selected projects). Base everything on the tool results. Never "
        "claim the user has experience that the analysis did not verify. Remind the user "
        "that nothing is saved or sent until they approve it."
    ),
    tools=[read_job_posting, research_company, analyze_fit, select_and_tailor],
    output_key="briefing",
)
