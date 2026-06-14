"""Load the three sources into a single, uniform Evidence stream.

Each source has a different shape on disk — structured JSON (CRM), unstructured
markdown documents (meeting notes), and a semi-structured message stream (Slack).
That heterogeneity is the real problem; this module is the seam that normalises
all three into one citable unit (`Evidence`) so retrieval and generation don't
have to care where a fact came from.
"""

from __future__ import annotations

import datetime
import glob
import json
import os
from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass
class Evidence:
    """One citable unit of context, regardless of source."""

    source: str  # "CRM" | "Meeting Notes" | "Slack"
    id: str  # citation handle, e.g. "mn-textql-2026-05-28", "slk-0031", "crm-textql"
    company_ids: list[str]  # which companies this touches (Slack can touch several)
    date: datetime.date  # for freshness + "what changed" cutoff
    title: str
    text: str
    locator: str  # human-readable provenance, e.g. "Slack · #portfolio · Tom Becker · 2026-06-04"
    meta: dict = field(default_factory=dict)


@dataclass
class Corpus:
    """Everything loaded from disk."""

    crm_meta: dict
    companies: dict[str, dict]  # company_id -> CRM record
    evidence: list[Evidence]  # CRM anchors + meeting notes + Slack


def _as_date(value: Any) -> datetime.date:
    """YAML may hand us a date already; JSONL hands us an ISO string."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    # ISO 8601, possibly with a timezone offset (Slack timestamps).
    return datetime.datetime.fromisoformat(str(value)).date()


# --- CRM ---------------------------------------------------------------------


def _crm_anchor_text(rec: dict) -> str:
    """Flatten the structured CRM record into a readable block the model can ground on."""
    lines = [
        f"Relationship: {rec.get('relationship_type')} ({rec.get('pillar')})",
        f"Stage: {rec.get('stage')}",
        f"Sector: {rec.get('sector')}",
        f"One-liner: {rec.get('one_line')}",
        f"Deal lead: {rec.get('deal_lead')}",
        f"Last touch: {rec.get('last_touch_date')}  ·  Last brief: {rec.get('last_brief_date')}",
    ]
    inv = rec.get("investment")
    if inv:
        lines.append(
            "Investment: "
            f"{inv.get('amount_usd')} in {inv.get('round')} ({inv.get('date')}) "
            f"at {inv.get('post_money_valuation_usd')} post → {inv.get('ownership_pct')}% "
            f"(pro-rata rights: {inv.get('pro_rata_rights')}, board: {inv.get('board_seat')})"
        )
    pipe = rec.get("pipeline")
    if pipe:
        lines.append(
            "Pipeline: "
            f"{pipe.get('opportunity_type')} via {pipe.get('source')}; "
            f"stage {pipe.get('stage_in_funnel')}; target check {pipe.get('target_check_usd')}; "
            f"offered {pipe.get('offered_allocation_usd')}; thesis fit: {pipe.get('thesis_fit')}; "
            f"valuation: {pipe.get('valuation_context')}"
        )
    if rec.get("key_contacts"):
        contacts = "; ".join(
            f"{c.get('name')} ({c.get('role')})" for c in rec["key_contacts"]
        )
        lines.append(f"Key contacts: {contacts}")
    if rec.get("thesis_notes"):
        lines.append(f"Thesis notes: {rec['thesis_notes']}")
    if rec.get("watch_items"):
        lines.append("Watch items: " + "; ".join(rec["watch_items"]))
    if rec.get("next_steps"):
        lines.append(f"Next steps on file: {rec['next_steps']}")
    return "\n".join(lines)


def load_crm(path: str) -> tuple[dict, dict[str, dict], list[Evidence]]:
    with open(path) as f:
        data = json.load(f)
    meta = data.get("_meta", {})
    companies: dict[str, dict] = {}
    anchors: list[Evidence] = []
    for rec in data["companies"]:
        cid = rec["company_id"]
        companies[cid] = rec
        anchors.append(
            Evidence(
                source="CRM",
                id=f"crm-{cid}",
                company_ids=[cid],
                date=_as_date(rec.get("last_touch_date") or meta.get("as_of")),
                title=f"CRM record — {rec['name']}",
                text=_crm_anchor_text(rec),
                locator=f"CRM · source-of-truth record · last touch {rec.get('last_touch_date')}",
                meta={"relationship_type": rec.get("relationship_type")},
            )
        )
    return meta, companies, anchors


# --- Meeting notes -----------------------------------------------------------


def load_meeting_notes(directory: str) -> list[Evidence]:
    out: list[Evidence] = []
    for path in sorted(glob.glob(os.path.join(directory, "*.md"))):
        raw = open(path).read()
        if not raw.startswith("---"):
            continue
        _, frontmatter, body = raw.split("---", 2)
        fm = yaml.safe_load(frontmatter) or {}
        attendees = fm.get("attendees") or []
        out.append(
            Evidence(
                source="Meeting Notes",
                id=fm["id"],
                company_ids=[fm["company_id"]],
                date=_as_date(fm["date"]),
                title=f"{fm.get('type', 'Note')} — {fm.get('company')}",
                text=body.strip(),
                locator=f"Meeting Notes · {fm.get('type')} · {fm.get('date')} · author {fm.get('author')}",
                meta={"attendees": attendees, "author": fm.get("author")},
            )
        )
    return out


# --- Slack -------------------------------------------------------------------


def load_slack(path: str) -> list[Evidence]:
    out: list[Evidence] = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            m = json.loads(line)
            cids = m.get("company_ids") or []
            if not cids:
                continue  # untagged chatter (lunch/holiday) — not company evidence
            out.append(
                Evidence(
                    source="Slack",
                    id=m["id"],
                    company_ids=cids,
                    date=_as_date(m["ts"]),
                    title=f"{m['channel']} — {m.get('user_name')}",
                    text=m["text"],
                    locator=f"Slack · {m['channel']} · {m.get('user_name')} · {m['ts'][:10]}",
                    meta={"channel": m["channel"], "thread_ts": m.get("thread_ts")},
                )
            )
    return out


# --- Top-level ---------------------------------------------------------------


def load_corpus(data_dir: str) -> Corpus:
    crm_meta, companies, crm_anchors = load_crm(os.path.join(data_dir, "crm.json"))
    notes = load_meeting_notes(os.path.join(data_dir, "meeting_notes"))
    slack = load_slack(os.path.join(data_dir, "slack.jsonl"))
    return Corpus(
        crm_meta=crm_meta,
        companies=companies,
        evidence=crm_anchors + notes + slack,
    )
