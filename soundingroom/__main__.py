"""Run the CLI from a source checkout or installed package."""

from __future__ import annotations

import sys

if __name__ == "__main__":
    if sys.version_info < (3, 11):
        raise SystemExit("SoundingRoom requires Python 3.11 or newer.")

    from soundingroom.cli import main

    raise SystemExit(main())
