"""Use only the action's own Python modules, independent of the working tree."""
from pathlib import Path
import sys

if sys.version_info < (3, 11):
    sys.exit("Agent File Check requires Python 3.11+. Add actions/setup-python before this action.")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_file_check.cli import main

raise SystemExit(main())
