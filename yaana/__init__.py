import sys
from pathlib import Path

# how another program starts Yaana
ME = [sys.executable, str(Path(__file__).resolve().parents[1] / "yaana.py")]
