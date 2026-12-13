"""A zero-effort application tracker stored in a CSV file, plus funnel metrics.

Rows are added automatically when you approve a tailored version, including
which projects you showed and how you framed them, so you can review the exact
story before an interview.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

TRACKER_PATH = Path(__file__).resolve().parent.parent / "data" / "applications.csv"
STATUSES = ["Ready To Apply", "Applied", "Interview", "Offer", "Rejected"]
STORE = None  # see vault.STORE

COLUMNS = ["date_added", "date_applied", "company", "title", "url", "fit_score", "status",
           "projects_shown", "story_angles", "approved_bullets", "notes"]


def load() -> pd.DataFrame:
    if STORE is not None:
        return STORE.get("tracker_df", pd.DataFrame(columns=COLUMNS)).copy()
    if TRACKER_PATH.exists():
        return pd.read_csv(TRACKER_PATH, dtype=str).reindex(columns=COLUMNS).fillna("")
    return pd.DataFrame(columns=COLUMNS)


def save(df: pd.DataFrame) -> None:
    if STORE is not None:
        STORE["tracker_df"] = df.reindex(columns=COLUMNS).fillna("").reset_index(drop=True)
        return
    TRACKER_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.reindex(columns=COLUMNS).to_csv(TRACKER_PATH, index=False)


def add(company: str, title: str, url: str, fit_score: int, selected: list[dict]) -> None:
    row = {
        "date_added": date.today().isoformat(), "date_applied": "",
        "company": company, "title": title, "url": url, "fit_score": str(fit_score),
        "status": "Ready To Apply",
        "projects_shown": "; ".join(s["item"]["title"] for s in selected),
        "story_angles": "\n".join(f"{s['item']['title']}: {s['angle']}" for s in selected),
        "approved_bullets": "\n".join(b for s in selected for b in s["approved_bullets"]),
        "notes": "",
    }
    save(pd.concat([load(), pd.DataFrame([row])], ignore_index=True))


def set_status(index: int, status: str) -> None:
    df = load()
    df.loc[index, "status"] = status
    if status == "Applied" and not df.loc[index, "date_applied"]:
        df.loc[index, "date_applied"] = date.today().isoformat()
    save(df)


def funnel(df: pd.DataFrame) -> dict:
    """Counts at each stage and the rates between them."""
    applied = df["status"].isin(["Applied", "Interview", "Offer", "Rejected"]).sum()
    interviews = df["status"].isin(["Interview", "Offer"]).sum()
    offers = (df["status"] == "Offer").sum()
    counts = df["status"].value_counts()
    return {
        "tracked": len(df),
        "applied": int(applied),
        "interviews": int(interviews),
        "offers": int(offers),
        "interview_rate": round(100 * interviews / applied) if applied else None,
        "counts": {s: int(counts.get(s, 0)) for s in STATUSES},
    }
