"""Allow `python -m core` as a no-PATH fallback for `qcheck`."""
import sys

from .cli import main

sys.exit(main())
