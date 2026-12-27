import os
import sys
import tempfile
from pathlib import Path

os.environ["RADAR_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
