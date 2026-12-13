"""Runs the tools end to end with a fake Gemini, so no API key is needed."""

from types import SimpleNamespace

from job_agent import export, llm, tools, tracker
from job_agent.vault import corpus_of

SOURCES = [
    {"name": "File: resume.pdf", "text": """Data Scientist Intern, Acme Corp
- Designed A/B tests for a checkout flow, lifting conversion by 4.2%
- Built Python and SQL pipelines on BigQuery serving 3 teams"""},
    {"name": "GitHub: uplift-kit", "text": "Uplift modeling toolkit on the Criteo dataset using T-learner and Qini curves."},
]
VAULT = {"name": "Test Person", "headline": "", "contact": "test@example.com", "items": [
    {"id": "acme", "kind": "experience", "title": "Data Scientist Intern", "organization": "Acme Corp",
     "dates": "2025", "summary": "x", "skills": ["SQL", "A/B testing"], "facts": [], "links": [],
     "sources": ["File: resume.pdf"]},
    {"id": "uplift-kit", "kind": "project", "title": "Uplift Kit", "organization": "", "dates": "",
     "summary": "y", "skills": ["uplift"], "facts": [], "links": [], "sources": ["GitHub: uplift-kit"]},
]}


def fake_ask_json(prompt, schema):
    if schema is tools.JobInfo:
        return tools.JobInfo(company="Example Co", title="Product Data Scientist", summary="x",
                             requirements=[tools.Requirement(requirement="SQL", importance="must_have"),
                                           tools.Requirement(requirement="Experimentation", importance="must_have"),
                                           tools.Requirement(requirement="Spark", importance="nice_to_have")])
    if schema is tools.FitAnalysis:
        return tools.FitAnalysis(matches=[
            tools.RequirementMatch(requirement="SQL", importance="must_have", match_level="strong",
                                   evidence_quote="Python and SQL pipelines on BigQuery", reasoning="."),
            tools.RequirementMatch(requirement="Experimentation", importance="must_have", match_level="strong",
                                   evidence_quote="Uplift modeling toolkit on the Criteo dataset", reasoning="."),
            tools.RequirementMatch(requirement="Spark", importance="nice_to_have", match_level="strong",
                                   evidence_quote="Scaled Spark to 10TB", reasoning="invented"),
        ])
    return tools.Selection(
        selected=[
            tools.SelectedItem(item_id="uplift-kit", relevance=90, why_selected=".", angle="causal rigor",
                               interview_story=".", bullets=[
                tools.TailoredBullet(targets_requirement="Experimentation",
                                     source_quote="Uplift modeling toolkit on the Criteo dataset",
                                     tailored="Built an uplift modeling toolkit on the Criteo dataset")]),
            tools.SelectedItem(item_id="acme", relevance=80, why_selected=".", angle="experimentation",
                               interview_story=".", bullets=[
                tools.TailoredBullet(targets_requirement="SQL", source_quote="Built Python and SQL pipelines",
                                     tailored="Built SQL pipelines on BigQuery used by 5 teams")]),
            tools.SelectedItem(item_id="ghost", relevance=99, why_selected=".", angle=".",
                               interview_story=".", bullets=[]),
        ],
        left_out=[])


def test_tool_chain(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    ctx = SimpleNamespace(state={"vault": VAULT, "corpus": corpus_of(SOURCES),
                                 "job_input": "We need SQL and A/B testing...", "max_items": 3})
    assert tools.read_job_posting(ctx)["company"] == "Example Co"

    fit = tools.analyze_fit(ctx)
    assert fit["claims_rejected_by_verifier"] == 1     # the invented Spark claim
    assert fit["score"] == 80                           # (2+2+0)/5; GitHub evidence counts

    out = tools.select_and_tailor(ctx)
    assert out["selected"] == ["uplift-kit", "acme"]    # unknown "ghost" item dropped
    assert out["grounded"] == 1                         # "5 teams" is invented

    chosen = [{**s, "approved_bullets": [b["tailored"] for b in s["bullets"]]}
              for s in ctx.state["selection"]["selected"]]
    md = export.to_markdown(VAULT, ctx.state["job"], chosen)
    assert "## Experience" in md and "## Projects" in md
    assert export.to_docx(VAULT, ctx.state["job"], chosen)[:2] == b"PK"   # valid .docx (zip)

    monkeypatch.setattr(tracker, "TRACKER_PATH", tmp_path / "apps.csv")
    tracker.add("Example Co", "PDS", "", 80, chosen)
    tracker.set_status(0, "Applied")
    df = tracker.load()
    assert df.loc[0, "status"] == "Applied" and df.loc[0, "date_applied"]
    assert "Uplift Kit" in df.loc[0, "projects_shown"]
    assert tracker.funnel(df)["applied"] == 1
