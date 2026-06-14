"""Identity resolution + evidence retrieval.

Two steps the PRD calls out explicitly:

1. **Resolve** a free-text query ("n8n", "space exploration") to a CRM company.
   The CRM is the spine: we match on id / name / aliases / domains. This is the
   thing that makes "a brief on *any* company" coherent instead of a web search.

2. **Retrieve** the evidence for that company. At this corpus size (5 companies,
   ~40 docs) the right call is to take *everything* tagged to the company and rank
   by recency — precision is better served by giving the model the full picture
   than by lossy top-k. The seam is built to swap in hybrid retrieval (BM25 +
   embeddings + rerank) once the corpus is 50 portfolio + 200 pipeline companies
   and the notes/Slack volume explodes; see README "Trade-offs".
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from .loader import Evidence


@dataclass
class Resolution:
    company_id: str | None
    record: dict | None
    suggestions: list[str]  # offered when resolution is ambiguous or fails


def resolve(query: str, companies: dict[str, dict]) -> Resolution:
    q = query.strip().lower()
    if not q:
        return Resolution(None, None, sorted(companies))

    # 1) exact match on id / name / alias / domain
    for cid, rec in companies.items():
        if q == cid.lower() or q == rec["name"].lower():
            return Resolution(cid, rec, [])
        if any(q == a.lower() for a in rec.get("aliases", [])):
            return Resolution(cid, rec, [])
        if any(q == d.lower() or q == d.lower().split(".")[0] for d in rec.get("domains", [])):
            return Resolution(cid, rec, [])

    # 2) substring match (e.g. "space exploration" -> SpaceX alias)
    hits = []
    for cid, rec in companies.items():
        haystay = [rec["name"].lower(), cid.lower(), *[a.lower() for a in rec.get("aliases", [])]]
        if any(q in h or h in q for h in haystay):
            hits.append(cid)
    if len(hits) == 1:
        return Resolution(hits[0], companies[hits[0]], [])
    if len(hits) > 1:
        return Resolution(None, None, hits)  # ambiguous

    # 3) no match
    return Resolution(None, None, sorted(companies))


def retrieve(
    company_id: str,
    evidence: list[Evidence],
    limit: int = 50,
) -> list[Evidence]:
    """Everything tagged to the company, newest first (CRM anchor floats to top by recency)."""
    hits = [e for e in evidence if company_id in e.company_ids]
    hits.sort(key=lambda e: e.date, reverse=True)
    return hits[:limit]


def split_since(
    evidence: list[Evidence], cutoff: datetime.date
) -> tuple[list[Evidence], list[Evidence]]:
    """Convenience: (after cutoff, on-or-before cutoff). Drives the 'what changed' framing."""
    after = [e for e in evidence if e.date > cutoff]
    before = [e for e in evidence if e.date <= cutoff]
    return after, before
