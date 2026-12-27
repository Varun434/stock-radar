import subprocess
import sys
from pathlib import Path


def test_dummy_trades_in_the_browser():
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("browser_checks.py"))], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "all good" in r.stdout, r.stderr
