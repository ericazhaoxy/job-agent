"""Turn an approved selection into a resume draft (Markdown or Word)."""

from __future__ import annotations

from io import BytesIO

from docx import Document
from docx.shared import Pt

SECTION_TITLES = {"experience": "Experience", "project": "Projects",
                  "education": "Education", "other": "Other"}


def _grouped(selected: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for s in selected:
        groups.setdefault(s["item"]["kind"], []).append(s)
    order = ["experience", "project", "education", "other"]
    return {k: groups[k] for k in order if k in groups}


def _heading_line(item: dict) -> str:
    parts = [item["title"]]
    if item.get("organization"):
        parts.append(item["organization"])
    line = " | ".join(parts)
    return f"{line} ({item['dates']})" if item.get("dates") else line


def to_markdown(vault: dict, job: dict, selected: list[dict]) -> str:
    out = [f"# {vault.get('name') or 'Your Name'}"]
    if vault.get("contact"):
        out.append(vault["contact"])
    out.append(f"\n_Tailored for {job.get('title', '')} at {job.get('company', '')}_\n")
    for kind, items in _grouped(selected).items():
        out.append(f"## {SECTION_TITLES[kind]}")
        for s in items:
            out.append(f"**{_heading_line(s['item'])}**")
            out += [f"- {b}" for b in s["approved_bullets"]]
            out.append("")
    return "\n".join(out)


def to_docx(vault: dict, job: dict, selected: list[dict]) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    doc.add_heading(vault.get("name") or "Your Name", level=0)
    if vault.get("contact"):
        doc.add_paragraph(vault["contact"])
    for kind, items in _grouped(selected).items():
        doc.add_heading(SECTION_TITLES[kind], level=1)
        for s in items:
            doc.add_paragraph().add_run(_heading_line(s["item"])).bold = True
            for b in s["approved_bullets"]:
                doc.add_paragraph(b, style="List Bullet")
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
