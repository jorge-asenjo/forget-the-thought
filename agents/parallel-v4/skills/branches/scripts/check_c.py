"""Check candidate c (no arguments)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check import run_check  # noqa: E402

run_check("c")
