# PRD-lite — Portfolio Intelligence Brief (v1)

**Author:** Parker Caldwell · **Status:** Draft for AIVC technical challenge

## Problem
AIVC's investment team tracks ~50 portfolio companies and ~200 pipeline companies, with context scattered across CRM, internal meeting notes, public filings, news, and Slack. Producing a current view on one company takes ~90 minutes of manual research. The team needs a structured, trustworthy briefing in seconds.

## Users & job-to-be-done
Primary: the principal (RC) and investment team prepping for a meeting, a diligence pass, or a "where do I spend time today" decision. The job isn't "summarize a company" — it's "give me something I can act on without re-doing the research myself."

## Goal & north-star metric
Speed is the visible ask; **trust is the real one.** RC does 90 minutes manually because he won't walk into a partner meeting on a summary he doesn't trust. So the north-star metric is **% of briefings used as-is, without falling back to manual research** — not latency. Latency (target: <30s) is a guardrail metric, not the goal.

## Classification spine: relationship type in the CRM
The CRM is the source of truth. Every company in it carries a **relationship type** that determines which briefing lens applies and what data the system may surface:
- **Portfolio (Buy)** — we hold equity. Lens: performance, risk, ownership, board asks.
- **Studio (Build)** — we created it. Lens: build milestones, distribution, staffing.
- **Consulting client (Transform)** — engagement, not equity. Lens: engagement status, health, expansion. *Stricter data-access scoping.*
- **Pipeline / prospect** — under consideration. Lens: thesis-fit, diligence gaps, recent signals.
- **Watchlist / none** — minimal public-only brief.

The CRM also anchors identity (aliases, domains, entities) so incoming source data maps to the right company. This is what makes "a briefing on *any* company" coherent rather than a generic web summary.

## Sources (v1)
Real connectors where they exist; seeded data where the source is inherently internal:
- **Public filings** — real (EDGAR / equivalent).
- **News** — real (news API).
- **CRM** — real connector; source of truth for relationship type and company identity.
- **Meeting notes & Slack** — internal to AIVC; seeded realistically for the prototype, real ingestion in production.

## Core user stories
1. As RC, I request a brief on a company and get a structured, cited briefing in <30s.
2. As RC, I see **what changed since my last brief** so I'm not re-reading static facts.
3. As RC, I see **source and freshness on every claim** so I know what to trust.
4. As RC, I see an explicit **"low confidence / not covered"** section so I know where my own judgment is still required.
5. As an admin, briefs respect relationship-type access scoping (a consulting-client brief can't leak portfolio-only data, and vice versa).

## Briefing schema
Snapshot (relationship type, stage, sector, last touch) · What changed since last brief · Flags & risks · Open questions · Recommended next action · Sources (with timestamps).

## "Good enough to ship" — acceptance criteria
- Every factual claim carries a citation to a source; no uncited assertions.
- Brief generated in <30s for an in-scope company.
- Relationship type correctly applied and access-scoped.
- Freshness shown per source; a "not covered / low confidence" section is always present (even if empty).
- On a held-out review set, RC rates ≥80% of briefs "usable as-is."

## KPIs
North-star: % briefs used without manual fallback. Supporting: median time-to-brief, citation coverage rate, % briefs requiring correction, weekly active briefs generated (adoption).

## Eval & governance
**Eval:** no ground truth exists, so quality is human-judged against a rubric (accuracy, completeness, "would RC re-do this?"), with an expert-in-the-loop review set that grows over time. Mandatory citations are the primary hallucination control — a claim with no source is a bug.
**Governance:** access scoping by relationship type; PII and confidential-engagement data gated; sources the model may read are explicit per company.

## Out of scope (v1)
Auto-refresh / push alerts, multi-company comparisons, write-back to CRM, predictive scoring. Noted as fast-follows.

## Open questions / risks
- Biggest risk is trust, not plumbing — validate brief quality with RC before scaling ingestion.
- Internal sources (notes, Slack) are noisy and unstructured; retrieval quality there is the hardest technical problem.
- Identity resolution across sources is a known failure mode; anchoring on the CRM mitigates but doesn't eliminate it.
