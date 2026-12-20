import os

# MAVLink 2, as the package selects it. pymavlink picks its dialect on first import, and test modules import it
# in any order, so select it for the whole run here.
os.environ.setdefault("MAVLINK20", "1")

import sys
from pathlib import Path

# The simulator's modules (board, reference, scenario, ...) import each other by name.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
