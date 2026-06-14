"""Command-line entry point: `python brief.py <company>`.

Orchestrates the slice end to end: load → resolve → retrieve → generate → verify →
render, printing the brief and timing it against the <30s product guardrail.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time

from . import briefing, loader, render, retrieval

DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
DEFAULT_OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "out")


def _load_env() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass  # dotenv is optional; ANTHROPIC_API_KEY can be exported directly


def _as_date(value) -> datetime.date:
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value))


def main(argv: list[str] | None = None) -> int:
    _load_env()
    p = argparse.ArgumentParser(
        prog="brief",
        description="Generate a cited Portfolio Intelligence Brief for a company.",
    )
    p.add_argument("company", nargs="?", help="Company name / alias / domain (e.g. n8n, 'space exploration').")
    p.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    p.add_argument("--out", default=DEFAULT_OUT_DIR, help="Directory to write the brief to.")
    p.add_argument("--model", default=briefing.MODEL)
    p.add_argument("--list", action="store_true", help="List in-scope companies and exit.")
    p.add_argument(
        "--show-evidence",
        action="store_true",
        help="Print the retrieved evidence (no API call) — useful for inspecting retrieval.",
    )
    p.add_argument("--json", action="store_true", help="Also write the raw structured brief as JSON.")
    args = p.parse_args(argv)

    corpus = loader.load_corpus(args.data_dir)
    as_of = _as_date(corpus.crm_meta.get("as_of") or datetime.date.today())

    if args.list:
        print("In-scope companies:")
        for cid, rec in corpus.companies.items():
            print(f"  {cid:10s} {rec['name']:12s} {rec['relationship_type']:10s} — {rec['one_line']}")
        return 0

    if not args.company:
        p.error("a company is required (or use --list)")

    res = retrieval.resolve(args.company, corpus.companies)
    if res.record is None:
        if res.suggestions:
            print(f"Could not uniquely resolve '{args.company}'. Did you mean:", file=sys.stderr)
            for s in res.suggestions:
                print(f"  - {corpus.companies[s]['name']} ({s})", file=sys.stderr)
        else:
            print(f"No company matched '{args.company}'. Try --list.", file=sys.stderr)
        return 2

    record = res.record
    last_brief_date = _as_date(record["last_brief_date"])
    evidence = retrieval.retrieve(record["company_id"], corpus.evidence)

    print(
        f"→ {record['name']} ({record['relationship_type']}) · resolved from '{args.company}' · "
        f"{len(evidence)} evidence items",
        file=sys.stderr,
    )

    if args.show_evidence:
        after, before = retrieval.split_since(evidence, last_brief_date)
        print(f"\nSince last brief ({last_brief_date}):", file=sys.stderr)
        for e in after:
            print(f"  [{e.id}] {e.locator}", file=sys.stderr)
        print("Earlier:", file=sys.stderr)
        for e in before:
            print(f"  [{e.id}] {e.locator}", file=sys.stderr)
        return 0

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "ANTHROPIC_API_KEY is not set. Export it or put it in a .env file "
            "(see .env.example), then re-run. Use --show-evidence to inspect retrieval offline.",
            file=sys.stderr,
        )
        return 1

    start = time.time()
    gen = briefing.generate_brief(record, evidence, as_of, last_brief_date, model=args.model)
    elapsed = time.time() - start

    report = briefing.verify_citations(gen.brief, gen.valid_ids)
    md = render.render_markdown(
        gen.brief,
        evidence,
        report,
        as_of=as_of,
        last_brief_date=last_brief_date,
        deal_lead=record.get("deal_lead", "—"),
        elapsed_s=elapsed,
        model=gen.model,
        usage=gen.usage,
    )

    os.makedirs(args.out, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = os.path.join(args.out, f"{record['company_id']}-brief-{stamp}.md")
    with open(out_path, "w") as f:
        f.write(md + "\n")

    if args.json:
        json_path = os.path.join(args.out, f"{record['company_id']}-brief-{stamp}.json")
        with open(json_path, "w") as f:
            f.write(gen.brief.model_dump_json(indent=2))

    print(md)
    print(f"\n[written to {out_path}]", file=sys.stderr)
    if not report.clean:
        print("[citation check found issues — see brief footer]", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
