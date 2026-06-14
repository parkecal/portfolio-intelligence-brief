# Sample data — Portfolio Intelligence Brief

Synthetic source data for the prototype. Three sources, mirroring the three internal/CRM
inputs the PRD calls out: **CRM records, meeting notes, and Slack**. Public filings and a
news feed are *real* connectors in production but are out of scope for this prototype
(the team's market intel about public events lives inside the notes/Slack here instead).

> ⚠️ **Synthetic-data disclaimer.** The five companies are real **by name only**. Every
> person, dollar figure, valuation, deal term, date, quote, metric, and event below is
> **fabricated** for a prototype demo. Founder/contact names are fictional on purpose — so
> the demo never puts invented words in a real person's mouth. Nothing here should be read
> as a factual claim about any real company or individual.

## Files

| File | Source type | Format | Unit of retrieval |
|------|-------------|--------|-------------------|
| `crm.json` | CRM records | Structured JSON | One record per company (the spine) |
| `meeting_notes/*.md` | Meeting notes | Markdown + YAML frontmatter | One document per meeting (13 docs) |
| `slack.jsonl` | Slack threads | JSON Lines | One message per line (grouped by `thread_ts`) |

The three formats are deliberately different. It's the cheapest honest way to show the real
problem: **structured** truth (CRM), **unstructured** documents (notes), and a **semi-structured
message stream** (Slack) each need a different ingestion/retrieval path. See
[../PRD-lite.md](../PRD-lite.md) and [../build-plan.md](../build-plan.md) for the design.

## Companies in scope

| Company | Relationship | Stage | Deal lead | The live question |
|---------|--------------|-------|-----------|-------------------|
| **TextQL** | Portfolio | Series A → B prep | Tom Becker | Anchor the bridge? Marquee logo vs. churn + concentration. |
| **n8n** | Portfolio | Growth (new round) | Tom Becker | Pro-rata vs. secondary on a ~5x markup, by 6/27. |
| **Anthropic** | Pipeline | Secondary / SPV diligence | Maya Chen | Worth a tiny premium allocation, or pass? |
| **OpenAI** | Pipeline | Secondary, early eval | Maya Chen | Structure is unclear — advance or pass? |
| **SpaceX** | Pipeline | Thesis-fit review | Priya Nair | Off-thesis — the brief should say so instantly. |

The two relationship types drive different briefing **lenses**: Portfolio → performance / risk
/ ownership / board asks; Pipeline → thesis-fit / diligence gaps / recent signals.

## AIVC cast (consistent across all sources)

- **RC** — Principal, the primary user of the briefing system.
- **Maya Chen** — Partner; frontier-lab secondaries (Anthropic, OpenAI).
- **Tom Becker** — Principal; board observer for portfolio (TextQL, n8n).
- **Priya Nair** — Associate; diligence + sourcing (SpaceX).
- **Sarah Liu** — Platform / Data; building this system.

## Schema notes

### `crm.json`
Top-level `_meta` (as-of date, team, relationship-type definitions) plus a `companies` array.
Each company carries the fields a briefing depends on:
- **Identity / resolution:** `name`, `aliases`, `domains` — so incoming notes/Slack that say
  "n8n.io" or "Space Exploration Technologies" map to the right record.
- **Classification:** `relationship_type`, `pillar`, `stage`, `sector` — selects the lens and
  the access scope.
- **Substance:** `investment` (portfolio) or `pipeline` (prospect), `key_contacts`,
  `thesis_notes`, `watch_items`, `next_steps`.
- **Freshness / change tracking:** `last_touch_date` and **`last_brief_date`** (2026-05-15 for
  all five) — the cutoff that powers the "what changed since last brief" section.

### `meeting_notes/*.md`
YAML frontmatter (`id`, `company_id`, `company`, `date`, `type`, `author`, `attendees`,
`source`) + a markdown body. `id` is the citation handle; `date` drives freshness;
`company_id` joins back to the CRM. Filenames follow `mn-<company>-<YYYY-MM-DD>.md`.

### `slack.jsonl`
One message per line: `id`, `channel`, `thread_ts` (root message = thread key), `ts`,
`user`, `user_name`, `company_ids` (tags for filtering; may be empty for noise), `text`.
Channels: `#portfolio`, `#deal-flow`, `#ic`, `#research`, `#general`.

## How the data is built to exercise the briefing

The data is seeded so a generated brief can fill every part of the
[briefing schema](../PRD-lite.md#briefing-schema) and be visibly *grounded*:

- **What changed since last brief (after 2026-05-15).** Every company has material activity
  dated after the cutoff: TextQL's retailer close + May churn; n8n's term sheet + oversubscription
  trim; Anthropic's capped allocation; OpenAI's structure docs; SpaceX's pass decision.
- **Citations.** Every claim traces to a `crm.json` field, a note `id`, or a Slack message `id`.
- **Freshness per source.** Dates/timestamps on every record let the brief show how stale each
  claim is.
- **Conflicting / corroborating signals.** Slack often corroborates the notes (TextQL churn in
  both), and sometimes adds *fresher* signal than the latest note (n8n pro-rata trimmed to ~$1M
  on 6/12; Anthropic news on 6/11). A good brief reconciles these and cites the most recent.
- **Noise to filter.** `#general` messages (holiday/lunch) and empty-`company_id` lines exist so
  retrieval has to separate signal from chatter.
- **A judgment call, not just a summary.** SpaceX is intentionally off-thesis. The win condition
  isn't a tidy summary — it's the brief stating "strong company, wrong fund" with sources, which
  is the 90-minute confirmation we want to make instant.

## Access scoping (forward-looking)

Each CRM record has an `access_scope` tag (`portfolio-standard`, `pipeline-standard`). The
prototype doesn't enforce it, but it's the hook for the PRD's relationship-type access scoping —
e.g., a future consulting-client lens must not leak portfolio-only data.
