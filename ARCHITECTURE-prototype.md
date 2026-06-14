# Prototype Architecture — Portfolio Intelligence Brief

**Author:** Parker Caldwell · **Status:** As-built, current state · **Scope:** the working prototype in this repo

This document describes the prototype **as it actually exists today** — the working slice
of the retrieval/generation layer that turns AIVC's scattered records into a structured,
cited briefing. The *target* hardened architecture (data connectors, vector retrieval,
eval harness, access enforcement, UI) is a separate document; where the two diverge, this
doc points forward but does not describe the future state as if it were built.

> All data in `data/` is synthetic — the five companies are real by name only; people,
> figures, and quotes are fabricated (see [data/README.md](data/README.md)).

---

## 1. What it is

A command-line tool, `python brief.py <company>`, that produces a one-screen briefing on
any in-scope company in ~15–30 seconds, replacing a ~90-minute manual research pass. It is
a single-process Python application with one external dependency at runtime: the Claude API.

- **Input:** a free-text company reference (`n8n`, `"space exploration"`, a domain).
- **Output:** a structured Markdown brief (printed and written to `out/`), every factual
  claim carrying a citation that resolves to a real source, plus a pass/fail citation check.

The design leads with **trust mechanics**, not speed: mandatory citations, code-side
citation verification, a closed-world prompt, and an always-present "not covered" section.
That ordering is deliberate — per the PRD, the real bar is whether RC stops re-doing the
research, and that is a trust problem before it is a latency problem.

---

## 2. Architecture at a glance

```mermaid
flowchart TB
    Q(["user query<br/>e.g. 'n8n'"])

    subgraph Sources["Sources — data/ (synthetic)"]
        CRM["crm.json<br/>structured · source of truth"]
        NOTES["meeting_notes/*.md<br/>unstructured docs"]
        SLACK["slack.jsonl<br/>message stream"]
    end

    subgraph Ingest["Ingestion — pib/loader.py"]
        LOAD["load_corpus()<br/>normalize all 3 → Evidence[]"]
    end

    subgraph Retrieval["Retrieval — pib/retrieval.py"]
        RESOLVE["resolve()<br/>query → company_id<br/>name / alias / domain"]
        RETR["retrieve()<br/>filter by company_id<br/>rank by recency"]
    end

    subgraph Generation["Generation — pib/briefing.py"]
        PROMPT["build_user_prompt()<br/>closed-world + lens"]
        CLAUDE["Claude claude-opus-4-8<br/>messages.parse → Brief (JSON)"]
        VERIFY["verify_citations()<br/>ids exist · no uncited claims"]
    end

    subgraph Output["Output — pib/render.py"]
        RENDER["render_markdown()"]
        FILE["out/&lt;company&gt;-brief-*.md<br/>+ stdout"]
    end

    Q --> RESOLVE
    CRM --> LOAD
    NOTES --> LOAD
    SLACK --> LOAD
    LOAD --> RESOLVE
    LOAD --> RETR
    RESOLVE --> RETR
    RETR --> PROMPT
    PROMPT --> CLAUDE
    CLAUDE --> VERIFY
    VERIFY --> RENDER
    RETR -. provenance .-> RENDER
    RENDER --> FILE
```

`pib/cli.py` is the orchestrator that wires these stages together and times the run.

<details>
<summary>ASCII fallback (same flow)</summary>

```
 query "n8n"
     │
     ▼
[resolve]  CRM is the spine: match name / alias / domain → company_id
     │
     ▼
[retrieve] all Evidence tagged to company_id, ranked by recency
     │            ▲
     │            └── load_corpus(): crm.json + notes/*.md + slack.jsonl → Evidence[]
     ▼
[generate] closed-world prompt + relationship lens → Claude (claude-opus-4-8)
     │            → structured Brief (JSON), every factual claim cites evidence ids
     ▼
[verify]   every cited id exists in the evidence set; no factual claim is uncited
     │
     ▼
[render]   deterministic Markdown; each citation resolved to its source
     │
     ▼
 out/<company>-brief-<timestamp>.md  +  stdout
```
</details>

---

## 3. Components

| Stage | File | Responsibility | Key decision |
|------|------|----------------|--------------|
| **Ingestion** | `pib/loader.py` | Read the three source formats and normalize each record into one `Evidence` unit | Heterogeneous-in, uniform-out: JSON, markdown docs, and a JSONL stream collapse to a single citable type so retrieval/generation don't care about source shape |
| **Resolution** | `pib/retrieval.py` → `resolve()` | Map a free-text query to a CRM company | CRM is the identity spine: exact match on id/name/alias/domain, then substring fallback; ambiguity returns suggestions instead of guessing |
| **Retrieval** | `pib/retrieval.py` → `retrieve()` | Gather the evidence for the resolved company | At this corpus size, return **all** company-tagged evidence ranked by recency — precision beats lossy top-k. This is the seam where hybrid retrieval slots in later |
| **Generation** | `pib/briefing.py` | Build the closed-world prompt, call Claude, get structured output | `messages.parse` with a Pydantic schema → the model returns JSON, not prose. Relationship type selects the lens (Portfolio vs Pipeline) |
| **Verification** | `pib/briefing.py` → `verify_citations()` | Audit the model's citations | Operationalizes "a claim with no source is a bug": every cited id must exist in the evidence; every factual-section claim must carry ≥1 citation |
| **Rendering** | `pib/render.py` | Turn the validated `Brief` into Markdown | Deterministic, in code (not the model): resolves each citation id to its provenance and prints the verification result inline |
| **Orchestration** | `pib/cli.py` | Wire the stages, time the run, handle errors, write output | `--list`, `--show-evidence` (offline retrieval inspection, no API call), `--json`, `--model` |

### Data model

Two types carry the whole system:

- **`Evidence`** (the uniform unit): `source`, `id` (the citation handle), `company_ids`
  (a list — a Slack message can touch several companies), `date` (freshness + the
  "what changed" cutoff), `title`, `text`, `locator` (human-readable provenance), `meta`.
  The CRM record for a company is itself an `Evidence` with id `crm-<company_id>`.
- **`Brief`** (the output schema, Pydantic): `snapshot`, `what_changed`, `flags_risks`,
  `recommended_action` (each a list of `Claim` = `{text, context, citations[]}`), plus
  `open_questions`, `not_covered` (prose), and a one-line `bottom_line`. The four
  `Claim`-bearing sections are the **factual sections** the verifier enforces citations on.

---

## 4. Request walkthrough (the `n8n` example)

1. **Resolve** — `"n8n"` matches the CRM record `n8n` (Portfolio). The relationship type
   selects the **Portfolio lens** (performance, ownership, pro-rata, board asks).
2. **Retrieve** — 9 evidence items tagged to `n8n` are returned, newest first: the CRM
   anchor, three meeting notes, and five Slack messages — including the 2026-06-12 message
   that the pro-rata may be trimmed to ~$1M.
3. **Generate** — the prompt carries today's date, the `last_brief_date` (2026-05-15) as
   the "what changed" cutoff, the lens, and the 9 evidence blocks (each prefixed with its
   citable id). Claude returns a `Brief` as JSON.
4. **Verify** — all 33 citations resolve to a real evidence id; no factual claim is
   uncited → check passes.
5. **Render** — Markdown with the brief, a Sources section mapping each cited id to its
   provenance, and the verification footer. The result correctly surfaces the **freshest**
   signal (the 6/12 trim) over the older 6/4 note.

---

## 5. Technology choices & rationale

| Choice | Why | Trade-off accepted |
|--------|-----|--------------------|
| **Python, single process, CLI** | Fastest path to a working, reviewable core; the CLI is the thinnest UI that still proves the slice | No UI/persistence; a real product needs a service + front-end |
| **`claude-opus-4-8`** | Trust is the metric; the most capable model gives the best judgment (e.g. the SpaceX "wrong fund" call) | Higher latency/cost than Sonnet — a deliberate guardrail-vs-goal call |
| **Structured output (`messages.parse` + Pydantic)** | The model returns JSON matching the schema with citations per claim → trivial, reliable verification and deterministic rendering | Slightly more rigid than free-form; worth it for auditability |
| **Closed-world prompt** | The companies are real; instructing the model to use *only* supplied evidence keeps a brief grounded in AIVC's records, not the model's training data | Misses anything not in the evidence — surfaced honestly in "not covered" |
| **Deterministic retrieval (filter + recency)** | At 5 companies / ~40 docs, returning everything for the company beats lossy top-k; keeps the prototype honest and debuggable | Won't scale to 50 + 200 companies — `retrieve()` is the documented seam for hybrid retrieval |
| **Three source formats kept distinct** | Honest version of the structured + unstructured storage problem the real system faces | More loader code than one normalized blob |
| **Markdown output to file + stdout** | Reads naturally, diffs cleanly, demoable anywhere | Not a product UI |

Dependencies: `anthropic`, `pydantic`, `PyYAML` (note frontmatter), `python-dotenv` (key loading).

---

## 6. Trust & safety mechanics

These are the parts that make a generated brief trustworthy enough to act on:

1. **Mandatory citations.** Every claim in the four factual sections must cite ≥1 evidence id.
2. **Code-side verification** (`verify_citations`). After generation, the code checks that
   every cited id exists in the retrieved set (no hallucinated sources) and that no factual
   claim is uncited. The result is printed in the brief footer (`✓` / `⚠️`), so a failure is
   visible, not silent.
3. **Closed-world prompt.** "Use only the evidence; if it's not supported, put it in
   `not_covered`." This is the guard against the model filling gaps with training-data
   knowledge about these (real) companies.
4. **Always-on "not covered."** The brief always states where the team's own judgment is
   still required — making the limits of the brief explicit rather than implied.
5. **Provenance on every claim.** Rendering resolves each citation id to its source +
   date, so any individual claim is auditable in one hop.

---

## 7. Observed behavior (live runs, all 5 in-scope companies)

| Company | Relationship | Citations | Latency | Tokens (in/out) | Evidence |
|---------|--------------|-----------|---------|-----------------|----------|
| n8n | Portfolio | 33/33 ✓ | 27.0s | 3,926 / 2,008 | 9 |
| TextQL | Portfolio | 36/36 ✓ | 25.5s | 4,590 / 2,127 | 12 |
| Anthropic | Pipeline | 34/34 ✓ | 20.8s | 3,566 / 1,711 | 8 |
| OpenAI | Pipeline | 33/33 ✓ | 32.3s | 3,125 / 1,627 | 6 |
| SpaceX | Pipeline | 28/28 ✓ | 14.5s | 3,216 / 1,214 | 6 |

Every citation check passed. Notable behaviors the architecture produced: the Portfolio/
Pipeline lens applied correctly; "what changed" pulled the freshest Slack over older notes;
OpenAI cited a message tagged to *both* OpenAI and Anthropic to flag frontier-lab
correlation (cross-company signal resolution); SpaceX returned the off-thesis
"strong company, wrong fund" call.

---

## 8. Known limitations & non-goals (of the prototype)

Stated plainly, because each is a deliberate scope cut, not an oversight:

- **Latency is not yet inside the 30s guardrail every time** (OpenAI hit 32.3s). It's a
  single un-cached Opus call. Fixes: prompt-cache the stable system prompt, tune effort, or
  stream. Treated as a guardrail, not the goal.
- **No live connectors.** Public events (filings, news) live *inside* the seeded notes/Slack
  as "what the team heard." Real EDGAR/news ingestion is target-state.
- **Retrieval is deterministic, not semantic.** Correct at this corpus size; will not scale.
- **Access scoping is carried, not enforced.** Each CRM record has an `access_scope` tag; the
  prototype does not gate on it.
- **No persistence / eval harness.** `last_brief_date` is a static field, not a stored prior
  brief; there is no automated quality eval yet (the PRD's north-star metric).
- **Single-tenant, single-process, no auth/observability.** It's a prototype, not a service.

A component-by-component map from each of these to its hardened-product target is in
[README.md](README.md#trade-offs-prototype--hardened-product); the full target architecture
is the separate solution-architecture deliverable.

---

## 9. Running it

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...        # or put it in .env
python brief.py n8n                 # generate a brief for company n8n
python brief.py textql --show-evidence   # inspect retrieval, no API call
python brief.py --list
```

See [README.md](README.md) for the full quickstart and layout.
```
data/                CRM (json) · meeting_notes (md) · slack (jsonl) + data dictionary
pib/loader.py        sources → uniform Evidence[]
pib/retrieval.py     identity resolution + evidence retrieval
pib/briefing.py      schema, prompt, Claude call, citation verification
pib/render.py        Brief → Markdown
pib/cli.py           orchestration + timing
brief.py             entry point
```
