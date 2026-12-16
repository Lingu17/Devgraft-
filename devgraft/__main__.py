"""Allows `python3 -m devgraft`, which is how the installed wrapper invokes the CLI."""
import sys

from devgraft.cli import main

if __name__ == "__main__":
    sys.exit(main())
