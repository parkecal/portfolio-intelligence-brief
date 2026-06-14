"""Render a Brief to Markdown.

Presentation is deterministic and lives in code (not the model): the model returns
structured judgment, and we control exactly how it's shown — including resolving
every citation id to its source so the reader can audit any claim, and surfacing
the citation-verification result inline.
"""

from __future__ import annotations

import datetime

from .briefing import Brief, CitationReport, FACTUAL_SECTIONS
from .loader import Evidence


def _claims(claims, evidence_by_id) -> list[str]:
    if not claims:
        return ["- _None noted._"]
    lines = []
    for c in claims:
        cites = " ".join(f"`{cid}`" for cid in c.citations) if c.citations else "⚠️ _uncited_"
        ctx = f" — {c.context}" if getattr(c, "context", "") else ""
        lines.append(f"- {c.text}{ctx}  {cites}")
    return lines


def _prose_list(items: list[str]) -> list[str]:
    return [f"- {x}" for x in items] if items else ["- _None noted._"]


def render_markdown(
    brief: Brief,
    evidence: list[Evidence],
    report: CitationReport,
    *,
    as_of: datetime.date,
    last_brief_date: datetime.date,
    deal_lead: str,
    elapsed_s: float,
    model: str,
    usage,
) -> str:
    by_id = {e.id: e for e in evidence}

    # Which evidence ids were actually cited (for the Sources section).
    cited_ids: list[str] = []
    for section in FACTUAL_SECTIONS:
        for claim in getattr(brief, section):
            for cid in claim.citations:
                if cid not in cited_ids:
                    cited_ids.append(cid)

    L: list[str] = []
    L.append(f"# Portfolio Intelligence Brief — {brief.company}")
    L.append(
        f"**{brief.relationship_type}**  ·  deal lead: {deal_lead}  ·  "
        f"as of {as_of.isoformat()}  ·  changes since {last_brief_date.isoformat()}"
    )
    L.append(f"\n> **Bottom line.** {brief.bottom_line}")

    L.append("\n## Snapshot")
    L += _claims(brief.snapshot, by_id)

    L.append("\n## What changed since last brief")
    L += _claims(brief.what_changed, by_id)

    L.append("\n## Flags & risks")
    L += _claims(brief.flags_risks, by_id)

    L.append("\n## Recommended next action")
    L += _claims(brief.recommended_action, by_id)

    L.append("\n## Open questions")
    L += _prose_list(brief.open_questions)

    L.append("\n## Not covered / low confidence")
    L += _prose_list(brief.not_covered)

    # Sources — resolve every cited id so any claim is auditable.
    L.append("\n## Sources")
    if cited_ids:
        for cid in cited_ids:
            e = by_id.get(cid)
            if e:
                L.append(f"- `{cid}` — {e.locator}")
            else:
                L.append(f"- `{cid}` — ⚠️ **not found in evidence set**")
    else:
        L.append("- _No citations produced._")

    # Verification footer — the trust signal.
    L.append("\n---")
    if report.clean:
        L.append(
            f"✓ Citation check passed — {report.total_citations} citations, all resolved to a source; "
            "no uncited factual claims."
        )
    else:
        L.append("⚠️ **Citation check found issues:**")
        for section, bad in report.unknown:
            L.append(f"  - hallucinated id `{bad}` in *{section}* (not in evidence)")
        for section, text in report.uncited:
            L.append(f"  - uncited claim in *{section}*: \"{text}\"")

    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    L.append(
        f"\n_Generated in {elapsed_s:.1f}s with {model} · "
        f"{usage.input_tokens} in / {usage.output_tokens} out tokens"
        + (f" · {cache_read} cached" if cache_read else "")
        + f" · {len(evidence)} evidence items retrieved._"
    )
    return "\n".join(L)
