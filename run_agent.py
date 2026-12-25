"""Entry point used by PyInstaller."""
import sys

from agent.cli import main

if __name__ == "__main__":
    sys.exit(main())
