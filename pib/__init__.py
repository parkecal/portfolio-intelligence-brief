"""Portfolio Intelligence Brief — prototype.

A working slice of the retrieval/generation layer: take a company name, resolve it
against the CRM (the source of truth), retrieve the relevant evidence from CRM /
meeting notes / Slack, and generate a structured, cited briefing with Claude.

See README.md for the design and trade-offs.
"""

__version__ = "0.1.0"
