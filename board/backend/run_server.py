from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from board.backend.app import app, main
except ModuleNotFoundError:
    from app import app, main

__all__ = ["app", "main"]


if __name__ == "__main__":
    main()
