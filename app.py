"""Web app: run with  streamlit run app.py"""

import json
import os

import pandas as pd
import streamlit as st
from docx import Document
from dotenv import load_dotenv
from pypdf import PdfReader

load_dotenv()
# On Streamlit Cloud the key lives in "Secrets" instead of a .env file.
try:
    if not os.getenv("GOOGLE_API_KEY") and "GOOGLE_API_KEY" in st.secrets:
        os.environ["GOOGLE_API_KEY"] = st.secrets["GOOGLE_API_KEY"]
except Exception:
    pass  # no secrets file locally

from job_agent import export, tracker, vault  # noqa: E402
from job_agent.llm import MODEL  # noqa: E402
from job_agent.runner import run_agent  # noqa: E402
from job_agent.tools import download_text  # noqa: E402

# On a public deployment, keep each visitor's data private to their session.
PUBLIC = os.getenv("PUBLIC_DEMO", "").lower() == "true"
try:
    PUBLIC = PUBLIC or str(st.secrets.get("PUBLIC_DEMO", "")).lower() == "true"
except Exception:
    pass
LAST_RESULT = vault.VAULT_PATH.parent / "last_result.json"
if PUBLIC:
    vault.STORE = st.session_state
    tracker.STORE = st.session_state

st.set_page_config(page_title="Job Agent", page_icon="🧭", layout="wide")
st.title("🧭 Job Agent")
st.caption(f"Your whole career, tailored to every job in minutes · Gemini ({MODEL}) + Google ADK · "
           "the agent proposes, code verifies, you decide")

if not os.getenv("GOOGLE_API_KEY"):
    st.error("No GOOGLE_API_KEY found. Add it to your .env file (see README).")
    st.stop()

MATCH_ICON = {"strong": "🟢 Strong", "partial": "🟡 Partial", "none": "🔴 None"}


def read_upload(f) -> str:
    name = f.name.lower()
    if name.endswith(".pdf"):
        reader = PdfReader(f)
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
        # Hyperlinks (LinkedIn, GitHub, portfolio) are not part of the visible text.
        links = []
        for page in reader.pages:
            for annot in page.get("/Annots") or []:
                uri = (annot.get_object().get("/A") or {}).get("/URI")
                if uri and uri not in links and not str(uri).startswith("mailto:"):
                    links.append(str(uri))
        return text + ("\nLinks in this document: " + ", ".join(links) if links else "")
    if name.endswith(".docx"):
        return "\n".join(p.text for p in Document(f).paragraphs)
    return f.read().decode("utf-8", errors="ignore")


vault_tab, tailor_tab, tracker_tab = st.tabs(["① My Career Vault", "② Tailor For A Job", "③ My Tracker"])

# ------------------------------------------------------------------ Vault
with vault_tab:
    data = vault.load()
    st.write("Gather everything once: long resume, project write-ups, GitHub, portfolio. "
             "The agent organizes it into one library it can pick from for every job.")
    if PUBLIC:
        st.info("Public demo: your data stays in this browser session only and disappears when you close it.")
    if st.button("Just Trying It? Load A Sample Profile"):
        data = vault.load_sample()

    c1, c2 = st.columns(2)
    with c1:
        files = st.file_uploader("Documents (PDF, DOCX, TXT, MD)", type=["pdf", "docx", "txt", "md"],
                                 accept_multiple_files=True)
        notes = st.text_area("Anything else (projects not written up anywhere, extra details)", height=120)
    with c2:
        gh_user = st.text_input("GitHub username (reads each public repo's README)")
        urls = st.text_area("Web pages, one per line (e.g. your portfolio site)", height=120)

    if st.button("Build / Update My Vault", type="primary"):
        sources = list(data["sources"]) if data else []
        new = []
        with st.status("Gathering your materials…", expanded=True) as status:
            for f in files or []:
                new.append({"name": f"File: {f.name}", "text": read_upload(f)})
            if notes.strip():
                new.append({"name": "Notes", "text": notes})
            if gh_user.strip():
                try:
                    repos = vault.github_sources(gh_user.strip())
                    new += repos
                    st.write(f"✓ Read {len(repos)} GitHub repos")
                except Exception as exc:
                    st.warning(f"Could not read GitHub: {exc}")
            for url in [u.strip() for u in urls.splitlines() if u.strip()]:
                try:
                    new.append({"name": f"Web: {url}", "text": download_text(url)})
                    st.write(f"✓ Read {url}")
                except Exception as exc:
                    st.warning(f"Could not read {url}: {exc}")
            names = {s["name"] for s in new}
            sources = [s for s in sources if s["name"] not in names] + new
            if not sources:
                status.update(label="Add at least one source first", state="error")
            else:
                st.write(f"Organizing {len(sources)} sources with Gemini…")
                data = vault.build(sources)
                status.update(label="Vault ready", state="complete")

    if data:
        v = data["vault"]
        st.divider()
        kinds = pd.Series([it["kind"] for it in v["items"]]).value_counts().to_dict()
        st.subheader(f"{len(v['items'])} items from {len(data['sources'])} sources")
        st.caption(" · ".join(f"{n} {k}" for k, n in kinds.items()))
        for it in v["items"]:
            with st.expander(f"{it['kind'].title()} · {it['title']}"
                             + (f" · {it['organization']}" if it["organization"] else "")):
                st.write(it["summary"])
                st.caption("Skills: " + ", ".join(it["skills"]))
                for fact in it["facts"]:
                    st.markdown(f"- {fact}")
                st.caption("Sources: " + "; ".join(it["sources"]))
        if st.button("Start Over (Delete Vault)"):
            vault.delete()
            st.rerun()

# ------------------------------------------------------------------ Tailor
with tailor_tab:
    data = vault.load()
    if not data:
        st.info("Build your Career Vault first (tab ①).")
    else:
        if st.button("Use A Sample Job Posting"):
            st.session_state["job_input"] = (vault.SAMPLE_PATH.parent / "sample_job.txt").read_text()
        job_input = st.text_area("Paste a job link or the full job description", height=200, key="job_input")
        c1, c2 = st.columns(2)
        max_items = c1.slider("Projects/experiences that fit on the page", 2, 6, 4)
        bullets_per_item = c2.slider("Bullets per item", 2, 4, 3)

        if st.button("Run Agent", type="primary", disabled=not job_input.strip()):
            with st.status("Agent is working…", expanded=True) as status:
                try:
                    st.session_state["result"] = run_agent(
                        data, job_input,
                        {"max_items": max_items, "bullets_per_item": bullets_per_item},
                        on_step=lambda s: st.write("✓ " + s))
                    status.update(label="Done", state="complete")
                    if not PUBLIC:  # keep the latest result across restarts
                        LAST_RESULT.write_text(json.dumps(st.session_state["result"], default=str))
                except Exception as exc:
                    status.update(label="Something went wrong (details below)", state="error")
                    st.session_state["error"] = exc
                    import traceback
                    if not PUBLIC:
                        (vault.VAULT_PATH.parent / "last_error.txt").write_text(traceback.format_exc())
            if st.session_state.get("error"):
                st.exception(st.session_state.pop("error"))

        if "result" not in st.session_state and not PUBLIC and LAST_RESULT.exists():
            st.session_state["result"] = json.loads(LAST_RESULT.read_text())
        result = st.session_state.get("result")
        if result:
            job, fit = result.get("job", {}), result.get("fit", {})
            selection = result.get("selection", {"selected": [], "left_out": []})
            st.divider()
            st.header(f"{job.get('title', '?')} · {job.get('company', '?')}")

            if fit:
                c1, c2, c3 = st.columns(3)
                c1.metric("Fit Score", f"{fit['score']}/100")
                c2.metric("Must-Have Coverage", f"{fit['must_have_coverage']}%"
                          if fit["must_have_coverage"] is not None else "—")
                c3.metric("Nice-To-Have Coverage", f"{fit['nice_to_have_coverage']}%"
                          if fit["nice_to_have_coverage"] is not None else "—")

            st.subheader("Agent Briefing")
            st.markdown(result.get("briefing", "_No briefing._"))

            with st.expander("Requirement-By-Requirement Evidence"):
                st.caption("Every match must quote your materials. Quotes the verifier cannot "
                           "find are downgraded automatically.")
                rows = [{"Requirement": m["requirement"],
                         "Importance": m["importance"].replace("_", " "),
                         "Match": MATCH_ICON[m["match_level"]],
                         "Evidence": m["evidence_quote"],
                         "Check": m.get("verification_note", "")} for m in fit.get("matches", [])]
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

            with st.expander("Company Research (Google Search)"):
                st.markdown(result.get("company_brief", "_No research._"))

            st.subheader("What To Show, And How To Tell It")
            st.caption("Ranked for this role. Nothing is saved until you approve. Bullets that "
                       "fail the grounding check are unticked by default.")
            approved_selection = []
            for rank, s in enumerate(selection["selected"], start=1):
                item = s["item"]
                st.markdown(f"#### {rank}. {item['title']}  ·  relevance {s['relevance']}")
                st.markdown(f"**Why:** {s['why_selected']}  \n**Angle for this role:** {s['angle']}")
                chosen = []
                for j, b in enumerate(s["bullets"]):
                    label = b["tailored"] if b["grounded"] else f"⚠️ {b['tailored']}"
                    if st.checkbox(label, value=b["grounded"], key=f"b_{rank}_{j}_{abs(hash(b['tailored']))}"):
                        chosen.append(b["tailored"])
                    st.caption(f"Based on: “{b['source_quote']}”"
                               + (f" · Issues: {'; '.join(b['issues'])}" if b["issues"] else ""))
                with st.expander("How to tell this story in the interview"):
                    st.write(s["interview_story"])
                if chosen:
                    approved_selection.append({**s, "approved_bullets": chosen})

            if selection["left_out"]:
                with st.expander(f"Left out this time ({len(selection['left_out'])})"):
                    for l in selection["left_out"]:
                        st.markdown(f"- **{l['item_id']}**: {l['reason']}")

            st.divider()
            c1, c2, c3 = st.columns(3)
            if c1.button("✅ Approve & Add To Tracker", type="primary", disabled=not approved_selection):
                tracker.add(job.get("company", ""), job.get("title", ""), result.get("job_url", ""),
                            fit.get("score", 0), approved_selection)
                st.success("Added to your tracker as Ready To Apply.")
            if approved_selection:
                slug = f"{job.get('company', 'job')}_{job.get('title', '')}".replace(" ", "_")[:60]
                c2.download_button("Download Word Draft",
                                   export.to_docx(data["vault"], job, approved_selection),
                                   file_name=f"Resume_{slug}.docx")
                c3.download_button("Download Markdown",
                                   export.to_markdown(data["vault"], job, approved_selection),
                                   file_name=f"Resume_{slug}.md")

# ------------------------------------------------------------------ Tracker
with tracker_tab:
    df = tracker.load()
    if df.empty:
        st.info("Nothing yet. Approve a tailored version in tab ② and it shows up here automatically.")
    else:
        stats = tracker.funnel(df)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tracked", stats["tracked"])
        c2.metric("Applied", stats["applied"])
        c3.metric("Interviews", stats["interviews"])
        c4.metric("Interview Rate", f"{stats['interview_rate']}%"
                  if stats["interview_rate"] is not None else "—")
        st.bar_chart(pd.Series(stats["counts"], name="Applications"))

        ready = df[df["status"] == "Ready To Apply"]
        if not ready.empty:
            st.subheader("Ready To Apply")
            for idx, row in ready.iterrows():
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"**{row['title']}** · {row['company']} · fit {row['fit_score']}")
                if c2.button("I Applied", key=f"applied_{idx}"):
                    tracker.set_status(idx, "Applied")
                    st.rerun()

        st.subheader("All Applications")
        edited = st.data_editor(
            df, hide_index=True, width="stretch",
            column_config={"status": st.column_config.SelectboxColumn(options=tracker.STATUSES)},
        )
        if st.button("Save Changes"):
            tracker.save(edited)
            st.success("Tracker updated.")
