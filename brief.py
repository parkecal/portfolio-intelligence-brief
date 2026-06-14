#!/usr/bin/env python3
"""Convenience entry point so you can run `python brief.py <company>`.

Equivalent to `python -m pib <company>`.
"""

from pib.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
