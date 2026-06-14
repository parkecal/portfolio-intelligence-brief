# Portfolio Intelligence Brief — prototype

A working slice of the retrieval/generation layer for AIVC's "30-second briefing"
problem: type a company name, get a structured, **cited** briefing built from the
firm's CRM, meeting notes, and Slack — fast enough to replace a 90-minute manual pass.

This repo is the **prototype deliverable**. The supporting write-ups live alongside it:
- [PRD-lite.md](PRD-lite.md) — users, KPIs, "good enough to ship".
- [build-plan.md](build-plan.md) — how a two-person team sequences 6–8 weeks.
- [data/README.md](data/README.md) — the synthetic data + disclaimer.

> The five companies are real by name only. All people, figures, dates, and quotes in
> `data/` are **synthetic** (see the disclaimer in `data/README.md`).

## Quickstart

```bash
cd "AIVC code"
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env      # then add your ANTHROPIC_API_KEY
# (or: export ANTHROPIC_API_KEY=sk-ant-...)

python brief.py n8n                 # generate a brief
python brief.py "space exploration" # identity resolution: alias → SpaceX
python brief.py --list              # list in-scope companies
python brief.py textql --show-evidence   # inspect retrieval, no API call
python brief.py openai --json       # also dump the structured brief as JSON
```

Briefs are printed and written to `out/<company>-brief-<timestamp>.md`.

### Browser UI

`ui.html` is a front-end over the same pipeline — pick the `data` folder (a folder input you control),
choose a model, pick a company, and get a brief with clickable citation chips, a verification banner, and
Markdown export. It re-implements the loader/resolve/retrieve/verify logic client-side; generation goes
through a tiny local server (`serve.py`) that injects your Claude key from `.env`, so **the key never
reaches the browser**.

```bash
cd "AIVC code"
python3 serve.py           # reads ANTHROPIC_API_KEY from .env; serves on 127.0.0.1:8000
# then open http://127.0.0.1:8000/ui.html   (use Chrome/Edge for the folder picker)
```

> `serve.py` binds to localhost only and refuses to serve dotfiles (so `.env` isn't exposed). Opening the
> file directly (`file://`) or via a plain static server won't generate — the page detects this and tells
> you, because generation needs the proxy that holds the key.

## What it does (the pipeline)

```
"n8n"
  │  resolve     CRM is the spine: match name / alias / domain → company_id      (pib/retrieval.py)
  ▼
 company_id  ──► retrieve   all evidence tagged to the company, ranked by recency (pib/retrieval.py)
  │
  ▼
 evidence  ────► generate   closed-world prompt + Claude → structured Brief       (pib/briefing.py)
  │                          (every factual claim must carry citation ids)
  ▼
 Brief  ───────► verify     every cited id exists; no factual claim is uncited    (pib/briefing.py)
  │
  ▼
 Markdown  ────► render     deterministic; resolves each citation to its source   (pib/render.py)
```

The briefing schema (snapshot · what changed since last brief · flags & risks ·
recommended action · open questions · not covered · bottom line) comes straight from
[PRD-lite.md](PRD-lite.md). The relationship type in the CRM (`Portfolio` vs `Pipeline`)
selects the **lens** the model applies.

## Why it's built this way (the parts worth grading)

- **Trust over speed.** The visible ask is latency; the real one is whether RC stops
  re-doing the work. So the prototype leads with the trust mechanics — mandatory
  citations, code-side citation verification, a closed-world prompt, and an always-on
  "not covered" section — not just a fast summary. Latency is reported as a guardrail.
- **CRM as the classification spine.** Identity resolution and the relationship-type
  lens are anchored on the CRM. That's what makes "a brief on *any* company" coherent
  instead of a generic web summary.
- **Structured generation, deterministic rendering.** The model returns JSON matching
  the schema with citations per claim; the code renders the Markdown and audits the
  citations. Generation is judgment; presentation and verification are code.
- **Three source shapes on purpose.** JSON (CRM), markdown docs (notes), JSONL stream
  (Slack) are normalised into one citable `Evidence` unit — the honest version of the
  "structured + unstructured storage" problem the real system has to solve.

## Trade-offs (prototype → hardened product)

| Area | Prototype (today) | Hardened product |
|------|-------------------|------------------|
| **Retrieval** | Filter by resolved `company_id`, rank by recency, pass it all to the model. At 5 companies / ~40 docs, precision beats lossy top-k. | Hybrid retrieval (BM25 + embeddings + rerank) once it's 50 portfolio + 200 pipeline and notes/Slack volume explodes. `pib/retrieval.py` is the seam. |
| **Sources** | CRM + notes + Slack, all seeded. Public events live inside notes/Slack as "what the team heard." | Add live **EDGAR + news** connectors (real per the PRD); ingestion + identity resolution against the CRM. |
| **Identity resolution** | Deterministic match on name/alias/domain. | Entity resolution service; the known failure mode is cross-source mismatch — anchoring on the CRM mitigates, doesn't eliminate. |
| **Hallucination control** | Mandatory citations + code-side verification (ids must exist; factual claims must be cited). | Same, plus an expert-in-the-loop eval set scored against a rubric (the PRD's north-star: % briefs used without manual fallback). |
| **Access scoping** | `access_scope` tag carried in the CRM, not enforced. | Relationship-type access scoping enforced (a consulting-client brief can't leak portfolio-only data). |
| **Generation** | One `claude-opus-4-8` call, structured output, no thinking, `max_tokens=4096` — tuned for the <30s guardrail. | Tune model/effort/caching per the trust-vs-latency curve; cache the stable system prompt; "what changed" diffing against the last stored brief. |
| **Freshness / change tracking** | `last_brief_date` per company in the CRM drives "what changed". | Persist generated briefs; real per-source freshness + push alerts (a PRD fast-follow). |

## Layout

```
data/                CRM (json) · meeting_notes (md) · slack (jsonl) + data dictionary
pib/
  loader.py          load all three sources into a uniform Evidence stream
  retrieval.py       identity resolution + evidence retrieval
  briefing.py        schema, prompt, Claude call, citation verification
  render.py          Brief → Markdown
  cli.py             orchestration + timing
brief.py             entry point (python brief.py <company>)
ui.html              browser UI over the same pipeline
serve.py             local server: serves ui.html + proxies the Claude call (key from .env)
PRD-lite.md  build-plan.md  ARCHITECTURE-prototype.md   supporting write-ups
```
