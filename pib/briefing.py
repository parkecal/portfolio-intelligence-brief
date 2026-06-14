"""The generation layer: evidence in, structured + cited briefing out.

Design choices worth defending in review:

- **Structured output, not free-form prose.** The model returns JSON matching the
  briefing schema (every factual claim carries a list of citation ids). The code
  renders the Markdown. This cleanly separates generation (model judgment) from
  presentation (deterministic), and makes citation verification trivial.

- **Mandatory citations are the primary hallucination control.** The PRD's stance
  is "a claim with no source is a bug." We instruct the model to cite every factual
  claim with evidence ids, then *verify* in code that every cited id actually
  exists and that no factual claim is uncited. The brief surfaces any failures.

- **Closed-world prompt.** The model is told to use ONLY the supplied evidence and
  to put gaps in "not_covered" rather than reaching for outside knowledge about the
  (real) company. That's what keeps a brief about a real company grounded in AIVC's
  actual records rather than the model's training data.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

import anthropic
from pydantic import BaseModel, Field

from .loader import Evidence

MODEL = "claude-opus-4-8"

# Sections whose every claim must be cited (open_questions / not_covered are prose).
FACTUAL_SECTIONS = ("snapshot", "what_changed", "flags_risks", "recommended_action")

LENSES = {
    "Portfolio": (
        "PORTFOLIO lens (we hold equity). Emphasise performance trajectory (ARR, NRR, "
        "runway, burn), concentration and other risks, our ownership/pro-rata position, and "
        "the concrete asks/decisions for AIVC as an investor (capital, intros, board asks)."
    ),
    "Pipeline": (
        "PIPELINE lens (under consideration, not yet invested). Emphasise thesis-fit against "
        "AIVC's AI mandate, diligence gaps, entry valuation / allocation, recent signals, and "
        "a clear recommendation: advance, go deeper, or pass — with the reason."
    ),
}

SYSTEM_PROMPT = """You are the portfolio intelligence analyst for AIVC, an AI-focused venture firm.
You produce a structured briefing on one company for RC (the principal) and the investment team,
within ~30 seconds. Trust is the product: RC will only rely on this brief if every factual claim is
traceable to a source. For each claim, also provide very brief context.

Rules:
- Use ONLY the evidence provided below. Do NOT use any outside knowledge about the real company.
  If the evidence does not support something, put it in "not_covered" rather than guessing.
- Every claim in snapshot, what_changed, flags_risks, and recommended_action MUST cite at least one
  evidence id — the bracketed handles such as "mn-textql-2026-05-28", "slk-0031", or "crm-textql".
  Only cite ids that appear in the evidence. Never invent an id.
- "what_changed" = material developments dated AFTER the last-brief date given below. If two sources
  conflict, prefer the most recent and note the discrepancy.
- Apply the briefing lens for the company's relationship type (given below).
- Be concise and decision-oriented: what changed, what's at risk, what to do. Do not pad with static
  facts RC already knows.
- "open_questions" and "not_covered" are prose (no citations). "not_covered" must always be present —
  state where the team's own judgment is still required, and note any thin or missing coverage.
- "bottom_line" is ONE sentence: the single most decision-relevant takeaway."""


class Claim(BaseModel):
    text: str = Field(description="A single, crisp, decision-relevant statement.")
    context: str = Field(
        description="Very brief context for the claim — why it matters or the surrounding detail. Keep it short."
    )
    citations: list[str] = Field(
        description="Evidence ids supporting this claim (e.g. ['mn-n8n-2026-06-04','slk-0031'])."
    )


class Brief(BaseModel):
    company: str
    relationship_type: str
    snapshot: list[Claim] = Field(description="Current state: stage, sector, ownership/terms, last touch.")
    what_changed: list[Claim] = Field(description="Material developments since the last brief date.")
    flags_risks: list[Claim] = Field(description="Risks, concentration, watch items.")
    open_questions: list[str] = Field(description="Unresolved questions for the team (prose).")
    recommended_action: list[Claim] = Field(description="Concrete next steps / decisions for AIVC.")
    not_covered: list[str] = Field(description="Gaps and where human judgment is still required (prose).")
    bottom_line: str = Field(description="One-sentence, most decision-relevant takeaway.")


@dataclass
class GenerationResult:
    brief: Brief
    usage: anthropic.types.Usage
    model: str
    valid_ids: set[str]


def _format_evidence(evidence: list[Evidence]) -> str:
    blocks = []
    for e in evidence:
        blocks.append(f"[{e.id}]  ({e.source} · {e.date.isoformat()})  {e.title}\n{e.text}")
    return "\n\n".join(blocks)


def build_user_prompt(
    record: dict,
    evidence: list[Evidence],
    as_of: datetime.date,
    last_brief_date: datetime.date,
) -> str:
    lens = LENSES.get(record["relationship_type"], "")
    return (
        f"TODAY: {as_of.isoformat()}\n"
        f"LAST BRIEF: {last_brief_date.isoformat()}  (treat anything dated after this as 'what changed')\n"
        f"COMPANY: {record['name']}   ·   RELATIONSHIP: {record['relationship_type']}\n"
        f"LENS: {lens}\n\n"
        f"EVIDENCE (cite by the bracketed id):\n\n{_format_evidence(evidence)}"
    )


def generate_brief(
    record: dict,
    evidence: list[Evidence],
    as_of: datetime.date,
    last_brief_date: datetime.date,
    model: str = MODEL,
) -> GenerationResult:
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    user = build_user_prompt(record, evidence, as_of, last_brief_date)
    resp = client.messages.parse(
        model=model,
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user}],
        output_format=Brief,
    )
    if resp.parsed_output is None:
        raise RuntimeError(
            f"Model did not return a parseable brief (stop_reason={resp.stop_reason}). "
            "If this is a refusal, check the inputs."
        )
    return GenerationResult(
        brief=resp.parsed_output,
        usage=resp.usage,
        model=resp.model,
        valid_ids={e.id for e in evidence},
    )


@dataclass
class CitationReport:
    unknown: list[tuple[str, str]]  # (section, bad_id) — cited an id not in the evidence
    uncited: list[tuple[str, str]]  # (section, claim_text) — factual claim with no citation
    total_citations: int

    @property
    def clean(self) -> bool:
        return not self.unknown and not self.uncited


def verify_citations(brief: Brief, valid_ids: set[str]) -> CitationReport:
    """Operationalises 'a claim with no source is a bug.'"""
    unknown: list[tuple[str, str]] = []
    uncited: list[tuple[str, str]] = []
    total = 0
    for section in FACTUAL_SECTIONS:
        for claim in getattr(brief, section):
            if not claim.citations:
                uncited.append((section, claim.text))
            for cid in claim.citations:
                total += 1
                if cid not in valid_ids:
                    unknown.append((section, cid))
    return CitationReport(unknown=unknown, uncited=uncited, total_citations=total)
