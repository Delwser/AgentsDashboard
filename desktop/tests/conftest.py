"""Same isolation as backend/tests, plus the desktop folder on the path."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for folder in (ROOT / "backend", ROOT / "desktop"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
_spec = importlib.util.spec_from_file_location("backend_conftest", ROOT / "backend" / "tests" / "conftest.py")
_backend = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_backend)
globals().update({k: v for k, v in vars(_backend).items() if not k.startswith("__")})
