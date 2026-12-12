"""Weekly Stuck Candidates Reporter: turns a Discovered applicant export into per-manager emails."""
import sys

if sys.version_info < (3, 11):
    raise SystemExit("This tool needs Python 3.11 or newer (found %d.%d). "
                     "Install it from https://www.python.org/downloads/" % sys.version_info[:2])

__version__ = "1.0.0"
