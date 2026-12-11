"""Command-line entry point for the analysis layer.

    python -m rightmove.analyse --help
    python -m rightmove.analyse area --area Morden --db data/demo.sqlite3

The functions live in :mod:`rightmove.analysis`; this module only makes the
requested ``analyse`` command work.
"""

from .analysis import main

if __name__ == "__main__":
    raise SystemExit(main())
